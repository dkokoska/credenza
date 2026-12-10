import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookmarkPlus,
  Check,
  ChevronRight,
  Clock,
  Coins,
  Compass,
  Filter,
  Hammer,
  HardDrive,
  Heart,
  Layers,
  Lock,
  MapPin,
  Package,
  Plus,
  RotateCcw,
  Search,
  Shield,
  Store,
  Swords,
  Trash2,
  Weight,
  X,
} from "lucide-react";
import { sidequestApi } from "../api";
import type {
  SidequestCompendiumResponse,
  SidequestCraftCalcResponse,
  SidequestRecipeItem,
  SidequestShoppingBomResponse,
  SidequestShoppingItem,
  SidequestTechItem,
} from "../types";

interface Props {
  gameId: string;
  recipes: SidequestRecipeItem[];
  shoppingList: SidequestShoppingItem[];
  techNodes?: SidequestTechItem[];
  compendium?: SidequestCompendiumResponse | null;
  savedInventoryCount?: number;
  initialRecipeId?: string | null;
  initialIngredientFilter?: string | null;
  onRecipesChanged: (r: SidequestRecipeItem) => void;
  onShoppingChanged: () => void;
  onFindOnMap?: (categories: string[], onlyUnfound?: boolean) => void;
  onFocusPin?: (pinId: string) => void;
  onJumpToTech?: (techId: string) => void;
  onJumpToHabitat?: (palId: string) => void;
  onOpenSaveSync?: () => void;
}

function fmtDuration(sec: number): string {
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return s > 0 ? `${m}m ${s}s` : `${m}m`;
}

export const SidequestCraftingView: React.FC<Props> = ({
  gameId,
  recipes,
  shoppingList,
  techNodes = [],
  compendium,
  savedInventoryCount = 0,
  initialRecipeId,
  initialIngredientFilter,
  onRecipesChanged,
  onShoppingChanged,
  onFindOnMap,
  onFocusPin,
  onJumpToTech,
  onJumpToHabitat,
  onOpenSaveSync,
}) => {
  // Explorer Filters
  const [search, setSearch] = useState("");
  const [catFilter, setCatFilter] = useState("All");
  const [stationFilter, setStationFilter] = useState("All");
  const [unlockedOnly, setUnlockedOnly] = useState(false);
  const [usesIngredient, setUsesIngredient] = useState<string>(initialIngredientFilter ?? "");

  // Selected Recipe & Trail
  const [selectedId, setSelectedId] = useState<string>(initialRecipeId ?? recipes[0]?.id ?? "");
  const [breadcrumbs, setBreadcrumbs] = useState<SidequestRecipeItem[]>([]);
  const [quantity, setQuantity] = useState<number>(1);
  const [ownedRaw, setOwnedRaw] = useState<Record<string, number>>({});
  const [ownedInter, setOwnedInter] = useState<Record<string, number>>({});
  const [stockNotice, setStockNotice] = useState<string | null>(null);
  const [loadingStock, setLoadingStock] = useState(false);

  const [calc, setCalc] = useState<SidequestCraftCalcResponse | null>(null);
  const [calcLoading, setCalcLoading] = useState(false);
  const [shoppingBom, setShoppingBom] = useState<SidequestShoppingBomResponse | null>(null);
  const [showStations, setShowStations] = useState(false);

  // Add Recipe Modal
  const [showAddModal, setShowAddModal] = useState(false);
  const [newName, setNewName] = useState("");
  const [newCat, setNewCat] = useState("Gear");
  const [newStation, setNewStation] = useState("Workbench");
  const [newTime, setNewTime] = useState("15");
  const [newIngs, setNewIngs] = useState("Iron Ore:4, Coal:2");
  const [savingRec, setSavingRec] = useState(false);

  useEffect(() => {
    if (initialIngredientFilter) {
      setUsesIngredient(initialIngredientFilter);
      setCatFilter("All");
      setStationFilter("All");
    }
  }, [initialIngredientFilter]);

  useEffect(() => {
    if (initialRecipeId && recipes.some((r) => r.id === initialRecipeId)) {
      setSelectedId(initialRecipeId);
      setBreadcrumbs([]);
    } else if (!selectedId && recipes.length > 0) {
      setSelectedId(recipes[0].id);
    }
  }, [initialRecipeId, recipes]);

  const recipeByNameLower = useMemo(() => {
    const map = new Map<string, SidequestRecipeItem>();
    for (const r of recipes) {
      map.set(r.name.toLowerCase(), r);
    }
    return map;
  }, [recipes]);

  const recipeById = useMemo(() => {
    const map = new Map<string, SidequestRecipeItem>();
    for (const r of recipes) map.set(r.id, r);
    return map;
  }, [recipes]);

  // Pre-index tech matches cleanly
  const techMatchByRecipeId = useMemo(() => {
    const byName = new Map<string, SidequestTechItem>();
    for (const t of techNodes) {
      byName.set(t.name.trim().toLowerCase(), t);
    }
    const out = new Map<string, SidequestTechItem>();
    for (const r of recipes) {
      const nl = r.name.trim().toLowerCase();
      let m = byName.get(nl) ?? byName.get(nl.replace(/\s*\([^)]*\)$/, "").trim());
      if (!m && techNodes.length > 0) {
        m = techNodes.find((t) => {
          const desc = (t.description || "").toLowerCase();
          return desc.includes(`unlocks:`) && desc.includes(nl);
        });
      }
      if (m) out.set(r.id, m);
    }
    return out;
  }, [recipes, techNodes]);

  // Clean ordered categories (items first, Base: ... sorted below/after)
  const categoryChips = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of recipes) {
      const c = r.category || "Materials";
      counts.set(c, (counts.get(c) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => {
      const aBase = a[0].startsWith("Base:");
      const bBase = b[0].startsWith("Base:");
      if (aBase !== bBase) return aBase ? 1 : -1;
      return a[0].localeCompare(b[0]);
    });
  }, [recipes]);

  const stationOptions = useMemo(() => {
    const set = new Set<string>();
    for (const r of recipes) {
      if (catFilter !== "All" && (r.category || "Materials") !== catFilter) continue;
      set.add(r.station || "Workbench");
    }
    return ["All", ...Array.from(set).sort((a, b) => a.localeCompare(b))];
  }, [recipes, catFilter]);

  const filteredRecipes = useMemo(() => {
    const q = search.trim().toLowerCase();
    const ingQ = usesIngredient.trim().toLowerCase();
    return recipes.filter((r) => {
      if (catFilter !== "All" && (r.category || "Materials") !== catFilter) return false;
      if (stationFilter !== "All" && (r.station || "Workbench") !== stationFilter) return false;
      if (ingQ && !r.ingredients.some((i) => i.item_name.toLowerCase() === ingQ)) return false;
      if (unlockedOnly) {
        const tm = techMatchByRecipeId.get(r.id);
        if (tm && !tm.unlocked) return false;
      }
      if (q) {
        const hit =
          r.name.toLowerCase().includes(q) ||
          r.category.toLowerCase().includes(q) ||
          r.station.toLowerCase().includes(q) ||
          r.ingredients.some((i) => i.item_name.toLowerCase().includes(q));
        if (!hit) return false;
      }
      return true;
    });
  }, [recipes, catFilter, stationFilter, usesIngredient, unlockedOnly, search, techMatchByRecipeId]);

  const stationDirectory = useMemo(() => {
    const map = new Map<string, SidequestRecipeItem[]>();
    for (const r of recipes) {
      const list = map.get(r.station) ?? [];
      list.push(r);
      map.set(r.station, list);
    }
    return Array.from(map.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [recipes]);

  useEffect(() => {
    if (!selectedId) {
      setCalc(null);
      return;
    }
    let cancelled = false;
    setCalcLoading(true);
    const t = setTimeout(async () => {
      try {
        const res = await sidequestApi.calcCraft(gameId, {
          recipe_id: selectedId,
          quantity: Math.max(1, quantity),
          owned_raw: ownedRaw,
          owned_intermediate: ownedInter,
        });
        if (!cancelled) setCalc(res);
      } catch {
        if (!cancelled) setCalc(null);
      } finally {
        if (!cancelled) setCalcLoading(false);
      }
    }, 90);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [gameId, selectedId, quantity, ownedRaw, ownedInter]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const bom = await sidequestApi.getShoppingBom(gameId);
        if (!cancelled) setShoppingBom(bom);
      } catch {
        if (!cancelled) setShoppingBom(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [gameId, shoppingList]);

  const missingMapCategories = useMemo(() => {
    if (!calc) return [];
    const set = new Set<string>();
    for (const rm of calc.raw_materials) {
      if (rm.remaining > 0) {
        for (const src of rm.gather_sources) set.add(src);
      }
    }
    return Array.from(set);
  }, [calc]);

  const matchedTech = useMemo(() => {
    if (!calc) return null;
    return techMatchByRecipeId.get(calc.recipe.id) ?? null;
  }, [calc, techMatchByRecipeId]);

  // Downstream "Used In / Builds Into" connections for selected recipe
  const usedInRecipes = useMemo(() => {
    if (!calc) return [];
    const targetLower = calc.recipe.name.trim().toLowerCase();
    const out: { recipe: SidequestRecipeItem; qty: number }[] = [];
    for (const r of recipes) {
      if (r.id === calc.recipe.id) continue;
      const ing = r.ingredients.find((i) => i.item_name.trim().toLowerCase() === targetLower);
      if (ing) out.push({ recipe: r, qty: ing.qty });
    }
    return out.sort((a, b) => a.recipe.name.localeCompare(b.recipe.name));
  }, [calc, recipes]);

  const jumpToConnectedRecipe = (nextRecipe: SidequestRecipeItem) => {
    if (calc?.recipe && nextRecipe.id !== calc.recipe.id) {
      setBreadcrumbs((prev) => {
        const cleaned = prev.filter((p) => p.id !== calc.recipe.id && p.id !== nextRecipe.id);
        return [...cleaned.slice(-5), calc.recipe];
      });
    }
    setSelectedId(nextRecipe.id);
  };

  const handleLoadSaveStock = async () => {
    setLoadingStock(true);
    setStockNotice(null);
    try {
      const res = await sidequestApi.getInventory(gameId);
      const byName = res.by_name || {};
      const byLower = new Map<string, number>();
      for (const [k, v] of Object.entries(byName)) {
        byLower.set(k.trim().toLowerCase(), Number(v) || 0);
      }
      if (byLower.size === 0) {
        setStockNotice("No saved inventory yet — run Save Sync first.");
        return;
      }

      const nextRaw: Record<string, number> = {};
      const nextInter: Record<string, number> = {};
      let matched = 0;

      if (calc) {
        for (const rm of calc.raw_materials) {
          const qty = byLower.get(rm.item_name.trim().toLowerCase());
          if (qty && qty > 0) {
            nextRaw[rm.item_name] = qty;
            matched += 1;
          }
        }
        for (const st of calc.steps) {
          if (st.depth > 0) {
            const qty = byLower.get(st.item_name.trim().toLowerCase());
            if (qty && qty > 0) {
              nextInter[st.item_name] = qty;
              matched += 1;
            }
          }
        }
      }
      setOwnedRaw((prev) => ({ ...prev, ...nextRaw }));
      setOwnedInter((prev) => ({ ...prev, ...nextInter }));
      setStockNotice(
        matched > 0
          ? `Loaded save stock for ${matched} material${matched === 1 ? "" : "s"}.`
          : `Checked ${byLower.size} stored items (0 matching this recipe).`
      );
    } catch {
      setStockNotice("Failed to load save inventory.");
    } finally {
      setLoadingStock(false);
    }
  };

  const handleAddToShopping = async () => {
    if (!calc) return;
    await sidequestApi.addShoppingItem(gameId, {
      recipe_id: calc.recipe.id,
      item_name: calc.recipe.name,
      quantity: Math.max(1, quantity),
    });
    onShoppingChanged();
  };

  const handleCreateRecipe = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setSavingRec(true);
    try {
      const ings = newIngs
        .split(",")
        .map((p) => p.trim())
        .filter(Boolean)
        .map((p) => {
          const [nm, q] = p.split(":");
          return { item_name: nm.trim(), qty: Number(q) || 1 };
        });
      const created = await sidequestApi.createRecipe(gameId, {
        name: newName.trim(),
        category: newCat.trim() || "Gear",
        station: newStation.trim() || "Workbench",
        craft_time_sec: Number(newTime) || 15,
        ingredients: ings,
      });
      onRecipesChanged(created);
      setSelectedId(created.id);
      setShowAddModal(false);
      setNewName("");
    } finally {
      setSavingRec(false);
    }
  };

  const itemSources = compendium?.item_sources ?? {};
  const stats = (calc?.recipe.stats ?? {}) as Record<string, unknown>;

  return (
    <div className="space-y-4">
      {/* Split Workbench Explorer + Connection Studio */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* LEFT PANE: Recipe Explorer */}
        <aside className="lg:col-span-5 xl:col-span-4 bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="text-xs font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
              <Hammer className="w-3.5 h-3.5" /> Recipe Explorer ({filteredRecipes.length})
            </div>
            <button
              type="button"
              onClick={() => setShowAddModal(true)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-[11px] font-semibold"
            >
              <Plus className="w-3 h-3" /> Add Recipe
            </button>
          </div>

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search item, station, or ingredient..."
              className="w-full pl-8 pr-7 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-amber-500"
            />
            {search && (
              <button
                type="button"
                onClick={() => setSearch("")}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          {/* Station Dropdown + Unlocked Only */}
          <div className="flex items-center gap-2 text-xs">
            <select
              value={stationFilter}
              onChange={(e) => setStationFilter(e.target.value)}
              className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 focus:outline-none focus:border-amber-500"
            >
              {stationOptions.map((st) => (
                <option key={st} value={st}>
                  {st === "All" ? "All Craft Stations" : st}
                </option>
              ))}
            </select>
            {techNodes.length > 0 && (
              <button
                type="button"
                onClick={() => setUnlockedOnly((v) => !v)}
                className={`px-2.5 py-1.5 rounded-lg border text-[11px] font-semibold shrink-0 ${
                  unlockedOnly
                    ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                    : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
                title="Show recipes whose matching tech node is unlocked (or base/starter)"
              >
                Unlocked Only
              </button>
            )}
          </div>

          {usesIngredient && (
            <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-cyan-500/15 border border-cyan-500/40 text-[11px] text-cyan-200">
              <span className="inline-flex items-center gap-1.5 truncate">
                <Filter className="w-3 h-3 shrink-0" /> Uses Ingredient:{" "}
                <strong className="truncate">{usesIngredient}</strong>
              </span>
              <button
                type="button"
                onClick={() => setUsesIngredient("")}
                className="text-cyan-300 hover:text-white shrink-0"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {/* Clean Category Chips */}
          <div className="flex flex-wrap gap-1 max-h-28 overflow-y-auto pr-0.5 text-[10px]">
            <button
              type="button"
              onClick={() => {
                setCatFilter("All");
                setStationFilter("All");
              }}
              className={`px-2 py-0.5 rounded-full border font-semibold ${
                catFilter === "All"
                  ? "bg-amber-500/25 border-amber-400/50 text-amber-100"
                  : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              All ({recipes.length})
            </button>
            {categoryChips.map(([cat, cnt]) => (
              <button
                key={cat}
                type="button"
                onClick={() => {
                  setCatFilter(cat);
                  setStationFilter("All");
                }}
                className={`px-2 py-0.5 rounded-full border font-semibold ${
                  catFilter === cat
                    ? "bg-amber-500/25 border-amber-400/50 text-amber-100"
                    : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {cat} ({cnt})
              </button>
            ))}
          </div>

          {/* Scrollable Recipe Rows */}
          <div className="space-y-1 max-h-[500px] overflow-y-auto pr-1">
            {filteredRecipes.slice(0, 200).map((r) => {
              const active = r.id === selectedId;
              return (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => {
                    setSelectedId(r.id);
                    setBreadcrumbs([]);
                  }}
                  className={`w-full text-left px-2.5 py-2 rounded-lg border flex items-center gap-2.5 transition ${
                    active
                      ? "bg-amber-500/15 border-amber-400/55 text-slate-100"
                      : "bg-slate-950/60 border-slate-800/80 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  <div className="w-8 h-8 rounded-md bg-slate-900 border border-slate-700/80 shrink-0 overflow-hidden flex items-center justify-center">
                    {r.icon_url ? (
                      <img src={r.icon_url} alt="" loading="lazy" className="w-full h-full object-contain p-0.5" />
                    ) : (
                      <Hammer className="w-3.5 h-3.5 text-slate-600" />
                    )}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold truncate">{r.name}</div>
                    <div className="text-[10px] text-slate-400 truncate">
                      {r.station} · {r.ingredients.length} mat{r.ingredients.length === 1 ? "" : "s"}
                    </div>
                  </div>
                </button>
              );
            })}
            {filteredRecipes.length > 200 && (
              <div className="text-center text-[10px] text-slate-500 py-1.5">
                Showing top 200 matches — narrow with search or category chips.
              </div>
            )}
            {filteredRecipes.length === 0 && (
              <div className="p-6 text-center text-xs text-slate-500">
                No recipes match your current filters.
              </div>
            )}
          </div>
        </aside>

        {/* RIGHT PANE: Bi-Directional Item Connection Studio */}
        <section className="lg:col-span-7 xl:col-span-8 space-y-4">
          {!calc ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-500">
              Select an item on the left to inspect its upstream materials, drops, stats, and downstream recipes.
            </div>
          ) : (
            <>
              {/* Clickable Breadcrumb Trail */}
              {breadcrumbs.length > 0 && (
                <div className="bg-[#0d1424] border border-slate-800 rounded-lg px-3 py-2 flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span className="text-slate-500 font-semibold mr-1">Trail:</span>
                  {breadcrumbs.map((b, idx) => (
                    <React.Fragment key={b.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedId(b.id);
                          setBreadcrumbs((prev) => prev.slice(0, idx));
                        }}
                        className="text-amber-300 hover:underline font-medium"
                      >
                        {b.name}
                      </button>
                      <ChevronRight className="w-3 h-3 text-slate-600" />
                    </React.Fragment>
                  ))}
                  <span className="text-slate-100 font-bold">{calc.recipe.name}</span>
                </div>
              )}

              {/* Header + Stats + Quantity + Shopping Action */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="flex items-start gap-3.5 min-w-0">
                    <div className="w-14 h-14 rounded-xl bg-slate-950 border border-slate-700 shrink-0 overflow-hidden flex items-center justify-center">
                      {calc.recipe.icon_url ? (
                        <img
                          src={calc.recipe.icon_url}
                          alt={calc.recipe.name}
                          className="w-full h-full object-contain p-1"
                        />
                      ) : (
                        <Package className="w-6 h-6 text-slate-600" />
                      )}
                    </div>
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-lg font-extrabold text-slate-100">{calc.recipe.name}</h2>
                        <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-amber-300">
                          {calc.recipe.station}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-400">
                          {calc.recipe.category}
                        </span>
                        {matchedTech && (
                          <button
                            type="button"
                            onClick={() => onJumpToTech?.(matchedTech.id)}
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[10px] font-semibold ${
                              matchedTech.unlocked
                                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                : "bg-amber-500/15 border-amber-500/40 text-amber-200"
                            }`}
                          >
                            {matchedTech.unlocked ? (
                              <>
                                <Layers className="w-2.5 h-2.5" /> Tech Unlocked
                              </>
                            ) : (
                              <>
                                <Lock className="w-2.5 h-2.5" /> Tech: {matchedTech.name}
                              </>
                            )}
                          </button>
                        )}
                      </div>
                      {calc.recipe.notes && (
                        <p className="text-xs text-slate-400 leading-relaxed">{calc.recipe.notes}</p>
                      )}

                      {/* Item Stats Bar */}
                      <div className="flex flex-wrap items-center gap-2 pt-1 text-[11px] tabular-nums">
                        {Number(stats.attack) > 0 && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/30 text-rose-200">
                            <Swords className="w-3 h-3" /> ATK {String(stats.attack)}
                          </span>
                        )}
                        {Number(stats.shield) > 0 && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-500/15 border border-sky-500/30 text-sky-200">
                            <Shield className="w-3 h-3" /> Shield {String(stats.shield)}
                          </span>
                        )}
                        {Number(stats.hp) > 0 && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-emerald-200">
                            <Heart className="w-3 h-3" /> HP +{String(stats.hp)}
                          </span>
                        )}
                        {Number(stats.durability) > 0 && (
                          <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                            Durability {String(stats.durability)}
                          </span>
                        )}
                        {Number(stats.weight) > 0 && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                            <Weight className="w-3 h-3" /> {String(stats.weight)}
                          </span>
                        )}
                        {Number(stats.price) > 0 && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200">
                            <Coins className="w-3 h-3" /> {Number(stats.price).toLocaleString()}g
                          </span>
                        )}
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-300">
                          <Clock className="w-3 h-3" /> {fmtDuration(calc.total_time_sec)} total
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Quantity + Add to Shopping */}
                  <div className="flex flex-wrap items-center gap-2 shrink-0 text-xs">
                    <div className="flex items-center gap-1 bg-slate-950 border border-slate-700 rounded-lg px-2 py-1">
                      <span className="text-[10px] text-slate-400">Qty</span>
                      <input
                        type="number"
                        min={1}
                        max={9999}
                        value={quantity}
                        onChange={(e) => setQuantity(Math.max(1, Number(e.target.value) || 1))}
                        className="w-14 bg-transparent text-slate-100 font-bold text-right focus:outline-none tabular-nums"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleAddToShopping()}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-emerald-200 font-semibold"
                    >
                      <BookmarkPlus className="w-3.5 h-3.5" /> Add to Queue
                    </button>
                  </div>
                </div>

                {/* Stock Control Bar */}
                <div className="pt-2.5 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={loadingStock}
                      onClick={() => void handleLoadSaveStock()}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/40 text-sky-200 font-semibold"
                    >
                      <HardDrive className="w-3.5 h-3.5" />
                      {loadingStock
                        ? "Loading Stock..."
                        : `Load Save Stock${savedInventoryCount > 0 ? ` (${savedInventoryCount})` : ""}`}
                    </button>
                    {(Object.keys(ownedRaw).length > 0 || Object.keys(ownedInter).length > 0) && (
                      <button
                        type="button"
                        onClick={() => {
                          setOwnedRaw({});
                          setOwnedInter({});
                          setStockNotice(null);
                        }}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-400"
                      >
                        <RotateCcw className="w-3 h-3" /> Clear Stock
                      </button>
                    )}
                    {savedInventoryCount === 0 && onOpenSaveSync && (
                      <button
                        type="button"
                        onClick={onOpenSaveSync}
                        className="text-[11px] text-sky-300 hover:underline"
                      >
                        Sync Save to pull chest &amp; bag counts &rarr;
                      </button>
                    )}
                  </div>
                  {stockNotice && <span className="text-[11px] text-emerald-300">{stockNotice}</span>}
                </div>
              </div>

              {/* Upstream Raw Materials & Craft Steps */}
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                {/* Raw Materials + Map + Drop + Vendor Links */}
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                  <div className="px-4 py-2.5 border-b border-slate-800 bg-slate-900/50 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-emerald-300">
                      Raw Materials ({calc.raw_materials.length})
                    </span>
                    {onFindOnMap && missingMapCategories.length > 0 && (
                      <button
                        type="button"
                        onClick={() => onFindOnMap(missingMapCategories, true)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-[10px] font-semibold text-emerald-200"
                      >
                        <Compass className="w-3 h-3" /> Plot Deposits ({missingMapCategories.length})
                      </button>
                    )}
                  </div>
                  <div className="divide-y divide-slate-800/70">
                    {calc.raw_materials.map((rm) => {
                      const src = itemSources[rm.item_name];
                      const matRecipe = recipeByNameLower.get(rm.item_name.trim().toLowerCase());
                      return (
                        <div key={rm.item_name} className="px-4 py-2.5 space-y-1.5 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              {src?.icon_url && (
                                <img
                                  src={src.icon_url}
                                  alt=""
                                  className="w-6 h-6 rounded bg-slate-950 border border-slate-800 object-contain shrink-0"
                                />
                              )}
                              {matRecipe ? (
                                <button
                                  type="button"
                                  onClick={() => jumpToConnectedRecipe(matRecipe)}
                                  className="font-semibold text-amber-200 hover:underline text-left truncate"
                                >
                                  {rm.item_name}
                                </button>
                              ) : (
                                <span className="font-semibold text-slate-100 truncate">{rm.item_name}</span>
                              )}
                              <button
                                type="button"
                                onClick={() => setUsesIngredient(rm.item_name)}
                                title={`Filter Explorer by recipes using ${rm.item_name}`}
                                className="p-0.5 rounded text-slate-500 hover:text-cyan-300"
                              >
                                <Filter className="w-3 h-3" />
                              </button>
                            </div>

                            <div className="flex items-center gap-2.5 shrink-0 tabular-nums">
                              <input
                                type="number"
                                min={0}
                                value={ownedRaw[rm.item_name] ?? ""}
                                placeholder="Have"
                                onChange={(e) =>
                                  setOwnedRaw((prev) => ({
                                    ...prev,
                                    [rm.item_name]: Math.max(0, Number(e.target.value) || 0),
                                  }))
                                }
                                className="w-16 px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-right text-slate-200 focus:outline-none focus:border-emerald-500"
                              />
                              <div className="w-20 text-right">
                                <span
                                  className={`font-bold ${
                                    rm.remaining === 0 ? "text-emerald-400 line-through" : "text-slate-100"
                                  }`}
                                >
                                  {rm.remaining}
                                </span>
                                <span className="text-[10px] text-slate-500 ml-1">/ {rm.total_needed}</span>
                              </div>
                            </div>
                          </div>

                          {/* Map + Pal Drops + Vendor Pills */}
                          {(rm.gather_sources.length > 0 ||
                            (src?.dropped_by?.length ?? 0) > 0 ||
                            (src?.sold_by?.length ?? 0) > 0) && (
                            <div className="flex flex-wrap items-center gap-1 pl-0.5 text-[10px]">
                              {rm.gather_sources.length > 0 && onFindOnMap && (
                                <button
                                  type="button"
                                  onClick={() => onFindOnMap(rm.gather_sources, true)}
                                  className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-200 font-semibold"
                                >
                                  <MapPin className="w-2.5 h-2.5" /> {rm.gather_sources[0]}
                                </button>
                              )}
                              {src?.dropped_by?.slice(0, 3).map((d) => (
                                <button
                                  key={d.pal_id}
                                  type="button"
                                  onClick={() => onJumpToHabitat?.(d.pal_id)}
                                  title="Show Wild Pal Habitat on Map"
                                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/30 text-emerald-200"
                                >
                                  {d.icon_url && <img src={d.icon_url} alt="" className="w-3.5 h-3.5 rounded-full" />}
                                  {d.pal_name} ({d.rate}%)
                                </button>
                              ))}
                              {src?.sold_by?.slice(0, 2).map((s) => (
                                <span
                                  key={s.shop_name}
                                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/30 text-indigo-200"
                                >
                                  <Store className="w-2.5 h-2.5" /> {s.shop_name} ({s.price}g)
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                    {calc.raw_materials.length === 0 && (
                      <div className="p-6 text-center text-xs text-slate-500">
                        All raw materials covered by current stock!
                      </div>
                    )}
                  </div>
                </div>

                {/* Clickable Upstream Crafting Steps */}
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                  <div className="px-4 py-2.5 border-b border-slate-800 bg-slate-900/50 flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-amber-300">
                      Upstream Craft Steps ({calc.steps.length})
                    </span>
                    <span className="text-[11px] text-slate-400">
                      {calcLoading ? "Recalculating..." : "Click step to inspect"}
                    </span>
                  </div>
                  <div className="divide-y divide-slate-800/70">
                    {calc.steps.map((st) => {
                      const stepRec = recipeById.get(st.recipe_id);
                      const isSelf = st.recipe_id === calc.recipe.id;
                      return (
                        <div key={st.recipe_id} className="px-4 py-2.5 flex items-center justify-between gap-2 text-xs">
                          <div className="flex items-center gap-2.5 min-w-0">
                            {stepRec?.icon_url && (
                              <img
                                src={stepRec.icon_url}
                                alt=""
                                className="w-7 h-7 rounded bg-slate-950 border border-slate-800 object-contain shrink-0"
                              />
                            )}
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-slate-300">
                                  {st.station}
                                </span>
                                {stepRec && !isSelf ? (
                                  <button
                                    type="button"
                                    onClick={() => jumpToConnectedRecipe(stepRec)}
                                    className="font-semibold text-amber-200 hover:underline truncate"
                                  >
                                    {st.item_name}
                                  </button>
                                ) : (
                                  <span className="font-semibold text-slate-100 truncate">{st.item_name}</span>
                                )}
                              </div>
                              <div className="text-[10px] text-slate-400 mt-0.5 tabular-nums">
                                Need {st.net_needed} · {st.batches} batch{st.batches === 1 ? "" : "es"} ({fmtDuration(st.step_time_sec)})
                                {st.leftover_qty > 0 && (
                                  <span className="text-cyan-300 ml-1">· {st.leftover_qty} leftover</span>
                                )}
                              </div>
                            </div>
                          </div>

                          {st.depth > 0 && (
                            <input
                              type="number"
                              min={0}
                              value={ownedInter[st.item_name] ?? ""}
                              placeholder="Hold"
                              onChange={(e) =>
                                setOwnedInter((prev) => ({
                                  ...prev,
                                  [st.item_name]: Math.max(0, Number(e.target.value) || 0),
                                }))
                              }
                              className="w-16 px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-right text-slate-200 tabular-nums focus:outline-none focus:border-amber-500 shrink-0"
                            />
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* Blueprint / Schematic Tiers & Sources */}
              {(itemSources[calc.recipe.name]?.schematics?.length ?? 0) > 0 && (
                <div className="bg-[#0d1424] border border-amber-500/35 rounded-xl p-4 space-y-2.5">
                  <div className="text-xs font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
                    <Layers className="w-3.5 h-3.5" />
                    Blueprint &amp; Schematic Drop Sources ({itemSources[calc.recipe.name]!.schematics!.length} tiers)
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                    {itemSources[calc.recipe.name]!.schematics!.map((sc) => {
                      const tierCls =
                        sc.rarity >= 4
                          ? "border-amber-400/50 bg-amber-500/10 text-amber-200"
                          : sc.rarity === 3
                          ? "border-purple-400/45 bg-purple-500/10 text-purple-200"
                          : sc.rarity === 2
                          ? "border-sky-400/45 bg-sky-500/10 text-sky-200"
                          : "border-emerald-400/40 bg-emerald-500/10 text-emerald-200";
                      return (
                        <div key={sc.static_id} className={`rounded-lg border p-2.5 space-y-1.5 text-xs ${tierCls}`}>
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-bold truncate">{sc.name}</span>
                            <span className="px-1.5 py-0.5 rounded bg-slate-950/70 text-[10px] font-extrabold uppercase shrink-0">
                              {sc.tier_label}
                            </span>
                          </div>
                          <div className="flex flex-wrap gap-1 text-[10px] text-slate-200">
                            {sc.sources.map((srcName) => (
                              <span
                                key={srcName}
                                className="px-1.5 py-0.5 rounded bg-slate-950/75 border border-slate-800/80"
                              >
                                {srcName}
                              </span>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Downstream "Used In / Builds Into" Panel */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                    <ArrowRight className="w-3.5 h-3.5" />
                    Used In / Builds Into ({usedInRecipes.length})
                  </div>
                  {usedInRecipes.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setUsesIngredient(calc.recipe.name)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-[11px] font-semibold text-cyan-200"
                    >
                      <Filter className="w-3 h-3" /> Filter Explorer to These
                    </button>
                  )}
                </div>
                {usedInRecipes.length === 0 ? (
                  <div className="text-xs text-slate-500">
                    End-product item — no other recipes in this atlas require {calc.recipe.name} as an ingredient.
                  </div>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-2 max-h-60 overflow-y-auto pr-0.5">
                    {usedInRecipes.map(({ recipe, qty }) => (
                      <button
                        key={recipe.id}
                        type="button"
                        onClick={() => jumpToConnectedRecipe(recipe)}
                        className="text-left p-2 rounded-lg bg-slate-950/75 hover:bg-slate-900 border border-slate-800 hover:border-cyan-500/45 flex items-center gap-2.5 transition"
                      >
                        <div className="w-8 h-8 rounded bg-slate-900 border border-slate-800 shrink-0 overflow-hidden flex items-center justify-center">
                          {recipe.icon_url ? (
                            <img src={recipe.icon_url} alt="" className="w-full h-full object-contain p-0.5" />
                          ) : (
                            <Hammer className="w-3.5 h-3.5 text-slate-600" />
                          )}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="text-xs font-semibold text-slate-100 truncate">{recipe.name}</div>
                          <div className="text-[10px] text-slate-400 truncate">
                            Needs <strong className="text-cyan-300">x{qty}</strong> · {recipe.station}
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </section>
      </div>

      {/* Shopping List + Station Directory */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
          <div className="text-xs font-bold uppercase tracking-wider text-slate-200">
            Active Crafting Queue / Shopping List ({shoppingList.filter((s) => !s.completed).length} open)
          </div>
          {shoppingList.length === 0 ? (
            <div className="text-xs text-slate-500 py-3">
              Use &ldquo;Add to Queue&rdquo; above to pin gear &amp; build goals.
            </div>
          ) : (
            <div className="space-y-1.5">
              {shoppingList.map((item) => (
                <div
                  key={item.id}
                  className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-900/70 border border-slate-800 text-xs"
                >
                  <button
                    type="button"
                    onClick={async () => {
                      await sidequestApi.updateShoppingItem(item.id, { completed: !item.completed });
                      onShoppingChanged();
                    }}
                    className="flex items-center gap-2 text-left min-w-0"
                  >
                    <span
                      className={`w-4 h-4 rounded border flex items-center justify-center ${
                        item.completed
                          ? "bg-emerald-500 border-emerald-400 text-slate-950"
                          : "border-slate-600"
                      }`}
                    >
                      {item.completed && <Check className="w-3 h-3" />}
                    </span>
                    <span className={item.completed ? "line-through text-slate-500" : "text-slate-100 font-medium"}>
                      {item.item_name} x{item.quantity}
                    </span>
                  </button>
                  <div className="flex items-center gap-2">
                    {item.recipe_id && (
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedId(item.recipe_id);
                          setQuantity(item.quantity);
                          setBreadcrumbs([]);
                        }}
                        className="text-[11px] text-amber-300 hover:underline"
                      >
                        Load
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={async () => {
                        await sidequestApi.deleteShoppingItem(item.id);
                        onShoppingChanged();
                      }}
                      className="text-slate-500 hover:text-rose-400"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {shoppingBom && shoppingBom.raw_materials.length > 0 && (
            <div className="mt-3 pt-3 border-t border-slate-800 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-300">
                  Combined Gather List ({shoppingBom.raw_materials.length} raw mats · {fmtDuration(shoppingBom.total_time_sec)})
                </div>
                {onFindOnMap && shoppingBom.map_categories.length > 0 && (
                  <button
                    type="button"
                    onClick={() => onFindOnMap(shoppingBom.map_categories, true)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-[11px] font-semibold text-emerald-200"
                  >
                    <Compass className="w-3 h-3" /> Plot Gather Run on Map
                  </button>
                )}
              </div>
              <div className="space-y-1 max-h-48 overflow-y-auto">
                {shoppingBom.raw_materials.map((rm) => (
                  <div
                    key={rm.item_name}
                    className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-slate-950/75 border border-slate-800/80 text-[11px]"
                  >
                    <span className="text-slate-200 font-semibold tabular-nums">
                      {rm.item_name} <span className="text-amber-300">x{rm.total_needed}</span>
                    </span>
                    {rm.nearest_pin ? (
                      <button
                        type="button"
                        onClick={() => onFocusPin?.(rm.nearest_pin!.pin_id)}
                        className="inline-flex items-center gap-1 text-[10px] text-cyan-300 hover:underline tabular-nums"
                      >
                        <MapPin className="w-2.5 h-2.5" />
                        {Math.round(rm.nearest_pin.distance)}u {rm.nearest_pin.direction} · {rm.nearest_pin.title}
                      </button>
                    ) : rm.gather_sources.length > 0 && onFindOnMap ? (
                      <button
                        type="button"
                        onClick={() => onFindOnMap(rm.gather_sources, true)}
                        className="text-[10px] text-amber-300 hover:underline"
                      >
                        Find {rm.gather_sources[0]}
                      </button>
                    ) : (
                      <span className="text-[10px] text-slate-500">Gathered / Vendor</span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Station Directory (&ldquo;Which building makes it?&rdquo;)
            </span>
            <button
              type="button"
              onClick={() => setShowStations((s) => !s)}
              className="text-xs text-amber-300 hover:underline"
            >
              {showStations ? "Collapse" : `Show ${stationDirectory.length} Stations`}
            </button>
          </div>
          {showStations && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-60 overflow-y-auto pt-1">
              {stationDirectory.map(([station, list]) => (
                <div key={station} className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5">
                  <div className="text-[11px] font-bold text-amber-300 mb-1">
                    {station} ({list.length})
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {list.slice(0, 24).map((r) => (
                      <button
                        key={r.id}
                        type="button"
                        onClick={() => {
                          setSelectedId(r.id);
                          setBreadcrumbs([]);
                        }}
                        className="px-2 py-0.5 rounded bg-slate-950 hover:bg-slate-800 border border-slate-800 text-[10px] text-slate-300"
                      >
                        {r.name}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {showAddModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/75 flex items-center justify-center p-4">
          <form
            onSubmit={handleCreateRecipe}
            className="w-full max-w-md bg-[#0d1424] border border-slate-700 rounded-2xl p-5 space-y-3 text-xs"
          >
            <div className="text-sm font-bold text-slate-100">Add Custom Recipe</div>
            <div className="grid grid-cols-2 gap-2">
              <div className="col-span-2 space-y-1">
                <label className="text-[10px] text-slate-400">Item Name</label>
                <input
                  required
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Station</label>
                <input
                  value={newStation}
                  onChange={(e) => setNewStation(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Craft Time (sec)</label>
                <input
                  type="number"
                  value={newTime}
                  onChange={(e) => setNewTime(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>
              <div className="col-span-2 space-y-1">
                <label className="text-[10px] text-slate-400">Category</label>
                <input
                  value={newCat}
                  onChange={(e) => setNewCat(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>
              <div className="col-span-2 space-y-1">
                <label className="text-[10px] text-slate-400">Ingredients (Name:Qty, comma separated)</label>
                <input
                  value={newIngs}
                  onChange={(e) => setNewIngs(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingRec}
                className="px-3 py-1.5 rounded-lg bg-amber-500 text-slate-950 font-bold"
              >
                {savingRec ? "Saving..." : "Save Recipe"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
