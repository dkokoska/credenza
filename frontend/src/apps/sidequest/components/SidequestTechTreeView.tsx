import React, { useEffect, useMemo, useRef, useState } from "react";
import { BookmarkPlus, Check, Hammer, Lock, Plus, Search, Sparkles } from "lucide-react";
import { sidequestApi } from "../api";
import type { SidequestRecipeItem, SidequestTechItem } from "../types";

interface Props {
  gameId: string;
  techNodes: SidequestTechItem[];
  recipes?: SidequestRecipeItem[];
  focusTechId?: string | null;
  onTechUpdated: (node: SidequestTechItem) => void;
  onTechCreated: (node: SidequestTechItem) => void;
  onJumpToRecipe?: (recipeId: string) => void;
  onShoppingChanged?: () => void;
}

function parseMaterialSummary(summary: string): { item_name: string; qty: number }[] {
  if (!summary) return [];
  const out: { item_name: string; qty: number }[] = [];
  for (const part of summary.split(",")) {
    const p = part.trim();
    if (!p) continue;
    const m = p.match(/^(.+?)\s*[xX×]?\s*(\d+)$/);
    if (m) {
      const nm = m[1].trim();
      const qty = Math.max(1, Number(m[2]) || 1);
      if (nm && nm.toLowerCase() !== "gold") {
        out.push({ item_name: nm, qty });
      }
    }
  }
  return out;
}

export const SidequestTechTreeView: React.FC<Props> = ({
  gameId,
  techNodes,
  recipes = [],
  focusTechId,
  onTechUpdated,
  onTechCreated,
  onJumpToRecipe,
  onShoppingChanged,
}) => {
  const [tierFilter, setTierFilter] = useState("All");
  const [catFilter, setCatFilter] = useState("All");
  const [matOnly, setMatOnly] = useState(false);
  const [readyOnly, setReadyOnly] = useState(false);
  const [search, setSearch] = useState("");
  const [highlightedId, setHighlightedId] = useState<string | null>(focusTechId ?? null);
  const [queuedTechId, setQueuedTechId] = useState<string | null>(null);
  const cardRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const [showAdd, setShowAdd] = useState(false);
  const [newName, setNewName] = useState("");
  const [newTier, setNewTier] = useState("Age 1");
  const [newCat, setNewCat] = useState("Buildings");
  const [newMats, setNewMats] = useState("");
  const [newPrereq, setNewPrereq] = useState("");

  const tiers = useMemo(
    () => ["All", ...Array.from(new Set(techNodes.map((t) => t.tier))).sort()],
    [techNodes]
  );
  const defaultTier = tiers.find((t) => t !== "All") ?? "Tier 1";
  useEffect(() => {
    setNewTier(defaultTier);
  }, [gameId, defaultTier]);
  const categories = useMemo(() => {
    const counts = new Map<string, number>();
    for (const t of techNodes) {
      counts.set(t.category, (counts.get(t.category) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [techNodes]);

  const unlockedSet = useMemo(
    () => new Set(techNodes.filter((t) => t.unlocked).map((t) => t.name.trim().toLowerCase())),
    [techNodes]
  );

  const nodeByName = useMemo(() => {
    const map = new Map<string, SidequestTechItem>();
    for (const t of techNodes) {
      map.set(t.name.trim().toLowerCase(), t);
    }
    return map;
  }, [techNodes]);

  const recipeByName = useMemo(() => {
    const map = new Map<string, SidequestRecipeItem>();
    for (const r of recipes) {
      const clean = r.name.toLowerCase().replace(/\s*\([^)]*\)$/, "").trim();
      if (!map.has(clean)) map.set(clean, r);
      if (!map.has(r.name.toLowerCase())) map.set(r.name.toLowerCase(), r);
    }
    return map;
  }, [recipes]);

  const isNodeReady = (t: SidequestTechItem): boolean => {
    if (t.unlocked) return false;
    if (!t.prereq.trim()) return true;
    const reqs = t.prereq.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
    return reqs.every((req) => unlockedSet.has(req));
  };

  const readyCount = useMemo(
    () => techNodes.filter((t) => isNodeReady(t)).length,
    [techNodes, unlockedSet]
  );

  useEffect(() => {
    if (!focusTechId) return;
    setTierFilter("All");
    setCatFilter("All");
    setReadyOnly(false);
    setMatOnly(false);
    setSearch("");
    setHighlightedId(focusTechId);
    setTimeout(() => {
      cardRefs.current[focusTechId]?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 60);
  }, [focusTechId]);

  const focusNodeById = (id: string) => {
    setTierFilter("All");
    setCatFilter("All");
    setReadyOnly(false);
    setMatOnly(false);
    setSearch("");
    setHighlightedId(id);
    setTimeout(() => {
      cardRefs.current[id]?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 60);
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return techNodes.filter((t) => {
      if (tierFilter !== "All" && t.tier !== tierFilter) return false;
      if (catFilter !== "All" && t.category !== catFilter) return false;
      if (matOnly && !t.materials_required) return false;
      if (readyOnly && !isNodeReady(t)) return false;
      if (q && !t.name.toLowerCase().includes(q) && !t.description.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [techNodes, tierFilter, catFilter, matOnly, readyOnly, search, unlockedSet]);

  const groupedByTier = useMemo(() => {
    const map = new Map<string, SidequestTechItem[]>();
    for (const node of filtered) {
      const arr = map.get(node.tier) ?? [];
      arr.push(node);
      map.set(node.tier, arr);
    }
    return Array.from(map.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [filtered]);

  const unlockedCnt = techNodes.filter((t) => t.unlocked).length;
  const pct = techNodes.length > 0 ? Math.round((unlockedCnt / techNodes.length) * 100) : 0;

  const handleToggle = async (node: SidequestTechItem) => {
    const updated = await sidequestApi.toggleTech(node.id, !node.unlocked);
    onTechUpdated(updated);
  };

  const handleQueueMats = async (node: SidequestTechItem) => {
    const mats = parseMaterialSummary(node.material_summary);
    if (mats.length === 0) return;
    for (const m of mats) {
      await sidequestApi.addShoppingItem(gameId, {
        item_name: m.item_name,
        quantity: m.qty,
      });
    }
    setQueuedTechId(node.id);
    setTimeout(() => setQueuedTechId(null), 1500);
    onShoppingChanged?.();
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    const created = await sidequestApi.createTech(gameId, {
      name: newName.trim(),
      tier: newTier.trim() || defaultTier,
      category: newCat.trim() || "Buildings",
      prereq: newPrereq.trim(),
      materials_required: Boolean(newMats.trim()),
      material_summary: newMats.trim(),
    });
    onTechCreated(created);
    setShowAdd(false);
    setNewName("");
    setNewMats("");
    setNewPrereq("");
  };

  return (
    <div className="space-y-4">
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-amber-300">
              Tech Tree &amp; Unlock Checklist
            </div>
            <div className="text-[11px] text-slate-400 tabular-nums mt-0.5">
              {unlockedCnt} of {techNodes.length} unlocked ({pct}%)
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search tech..."
                className="w-44 pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 focus:outline-none focus:border-amber-500"
              />
            </div>

            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
              {tiers.map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setTierFilter(t)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-semibold ${
                    tierFilter === t ? "bg-amber-500/20 text-amber-300" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setReadyOnly((v) => !v)}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-[11px] font-semibold ${
                readyOnly
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                  : "bg-slate-900 border-slate-700 text-slate-300 hover:text-white"
              }`}
            >
              <Sparkles className="w-3 h-3 text-emerald-400" /> Ready ({readyCount})
            </button>

            <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={matOnly}
                onChange={(e) => setMatOnly(e.target.checked)}
                className="rounded border-slate-600 bg-slate-950 text-amber-400"
              />
              Asks for materials
            </label>

            <button
              type="button"
              onClick={() => setShowAdd(true)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 font-semibold"
            >
              <Plus className="w-3.5 h-3.5" /> Add Node
            </button>
          </div>
        </div>

        <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden">
          <div className="h-full bg-amber-400 transition-all" style={{ width: `${pct}%` }} />
        </div>

        <div className="flex flex-wrap gap-1.5 pt-1 text-[11px]">
          <button
            type="button"
            onClick={() => setCatFilter("All")}
            className={`px-2.5 py-1 rounded-full border ${
              catFilter === "All"
                ? "bg-amber-500/20 border-amber-500/45 text-amber-200 font-semibold"
                : "bg-slate-900/70 border-slate-800 text-slate-400"
            }`}
          >
            All ({techNodes.length})
          </button>
          {categories.map(([cat, cnt]) => (
            <button
              key={cat}
              type="button"
              onClick={() => setCatFilter(cat)}
              className={`px-2.5 py-1 rounded-full border ${
                catFilter === cat
                  ? "bg-amber-500/20 border-amber-500/45 text-amber-200 font-semibold"
                  : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {cat} ({cnt})
            </button>
          ))}
        </div>
      </div>

      {groupedByTier.map(([tier, nodes]) => (
        <section key={tier} className="space-y-2">
          <div className="text-xs font-bold uppercase tracking-wider text-slate-300 px-1">
            {tier} ({nodes.filter((n) => n.unlocked).length}/{nodes.length} unlocked)
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {nodes.map((node) => {
              const ready = isNodeReady(node);
              const matchedRecipe = recipeByName.get(node.name.trim().toLowerCase());
              const reqNames = node.prereq
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean);
              const parsedMats = parseMaterialSummary(node.material_summary);
              const isHighlighted = highlightedId === node.id;
              return (
                <div
                  key={node.id}
                  ref={(el) => {
                    cardRefs.current[node.id] = el;
                  }}
                  className={`text-left rounded-xl p-3 border transition flex flex-col justify-between gap-2 ${
                    node.unlocked
                      ? "bg-emerald-500/10 border-emerald-500/40"
                      : ready
                      ? "bg-[#0d1424] border-emerald-500/35 hover:border-emerald-400/60"
                      : "bg-[#0d1424] border-slate-800 hover:border-amber-500/40"
                  } ${isHighlighted ? "ring-2 ring-amber-400" : ""}`}
                >
                  <div className="space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => void handleToggle(node)}
                        className="text-left min-w-0 flex-1 flex items-start gap-2.5"
                      >
                        {node.icon_url && (
                          <img
                            src={node.icon_url}
                            alt=""
                            loading="lazy"
                            className="w-8 h-8 rounded-lg bg-slate-950 border border-slate-700/80 object-contain p-0.5 shrink-0"
                          />
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-xs font-bold text-slate-100">{node.name}</span>
                            {ready && (
                              <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[9px] font-bold uppercase">
                                Ready
                              </span>
                            )}
                          </div>
                          <div className="text-[10px] text-amber-300/80">{node.category}</div>
                        </div>
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleToggle(node)}
                        title={node.unlocked ? "Mark locked" : "Mark unlocked"}
                        className={`w-5 h-5 rounded-md flex items-center justify-center shrink-0 ${
                          node.unlocked
                            ? "bg-emerald-500 text-slate-950"
                            : "bg-slate-900 border border-slate-700 text-slate-500 hover:border-amber-400"
                        }`}
                      >
                        {node.unlocked ? <Check className="w-3.5 h-3.5" /> : <Lock className="w-3 h-3" />}
                      </button>
                    </div>
                    {node.description && (
                      <p className="text-[11px] text-slate-400 line-clamp-2">{node.description}</p>
                    )}
                    <div className="text-[10px] text-slate-500 space-y-1 pt-0.5">
                      {reqNames.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1">
                          <span>Requires:</span>
                          {reqNames.map((rn) => {
                            const reqNode = nodeByName.get(rn.toLowerCase());
                            const reqMet = unlockedSet.has(rn.toLowerCase());
                            return reqNode ? (
                              <button
                                key={rn}
                                type="button"
                                onClick={() => focusNodeById(reqNode.id)}
                                className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${
                                  reqMet
                                    ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                    : "bg-slate-900 border-slate-700 text-slate-300 hover:border-amber-400"
                                }`}
                              >
                                {rn}
                              </button>
                            ) : (
                              <span key={rn} className="text-slate-400">
                                {rn}
                              </span>
                            );
                          })}
                        </div>
                      )}
                      {node.material_summary && (
                        <div className="text-slate-300">{node.material_summary}</div>
                      )}
                    </div>
                  </div>

                  {(matchedRecipe || parsedMats.length > 0) && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-800/70 text-[10px]">
                      {matchedRecipe && onJumpToRecipe && (
                        <button
                          type="button"
                          onClick={() => onJumpToRecipe(matchedRecipe.id)}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 font-semibold"
                        >
                          <Hammer className="w-2.5 h-2.5" /> Recipe
                        </button>
                      )}
                      {parsedMats.length > 0 && (
                        <button
                          type="button"
                          onClick={() => void handleQueueMats(node)}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-200 font-semibold"
                        >
                          <BookmarkPlus className="w-2.5 h-2.5" />
                          {queuedTechId === node.id ? "Queued!" : "Queue Mats"}
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      ))}

      {showAdd && (
        <div className="fixed inset-0 z-50 bg-slate-950/75 flex items-center justify-center p-4">
          <form
            onSubmit={handleCreate}
            className="w-full max-w-md bg-[#0d1424] border border-slate-700 rounded-2xl p-5 space-y-3 text-xs"
          >
            <div className="text-sm font-bold text-slate-100">Add Tech Node</div>
            <div className="space-y-2">
              <input
                required
                placeholder="Tech / Unlock Name"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  placeholder="Tier (e.g. Age 2)"
                  value={newTier}
                  onChange={(e) => setNewTier(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <input
                  placeholder="Category (e.g. Buildings)"
                  value={newCat}
                  onChange={(e) => setNewCat(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>
              <input
                placeholder="Prerequisite (optional)"
                value={newPrereq}
                onChange={(e) => setNewPrereq(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
              <input
                placeholder="Materials needed (e.g. Iron Ingot 4, Plank 8)"
                value={newMats}
                onChange={(e) => setNewMats(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowAdd(false)}
                className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-3 py-1.5 rounded-lg bg-amber-500 text-slate-950 font-bold"
              >
                Save Node
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
