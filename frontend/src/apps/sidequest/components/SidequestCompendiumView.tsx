import React, { useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  Check,
  ChevronDown,
  ChevronUp,
  Dna,
  Flame,
  FlaskConical,
  Hammer,
  HardDrive,
  Heart,
  MapPin,
  Moon,
  Search,
  Shield,
  Sparkles,
  Swords,
  Zap,
} from "lucide-react";
import { sidequestApi } from "../api";
import type {
  SidequestCompendiumResponse,
  SidequestGameSummary,
  SidequestPalEntry,
  SidequestRecipeItem,
} from "../types";

interface Props {
  gameId?: string;
  gameName?: string;
  games?: SidequestGameSummary[];
  capabilities?: Record<string, boolean>;
  compendium: SidequestCompendiumResponse | null;
  loading: boolean;
  recipes?: SidequestRecipeItem[];
  onJumpToHabitat: (palId: string) => void;
  onJumpToRecipeByName: (itemName: string, filterAsIngredient?: boolean) => void;
  onFocusPin?: (pinId: string) => void;
  onOpenSaveSync?: () => void;
  onSelectGame?: (gameId: string) => void;
  onLabResearchToggled?: (doneIds: string[]) => void;
}

const ELEMENT_COLORS: Record<string, string> = {
  Fire: "bg-orange-500/20 border-orange-500/40 text-orange-200",
  Water: "bg-sky-500/20 border-sky-500/40 text-sky-200",
  Leaf: "bg-emerald-500/20 border-emerald-500/40 text-emerald-200",
  Electricity: "bg-yellow-500/20 border-yellow-500/40 text-yellow-200",
  Ice: "bg-cyan-500/20 border-cyan-500/40 text-cyan-200",
  Earth: "bg-amber-600/25 border-amber-500/45 text-amber-200",
  Dark: "bg-purple-500/20 border-purple-500/40 text-purple-200",
  Dragon: "bg-indigo-500/25 border-indigo-400/45 text-indigo-200",
  Normal: "bg-slate-700/40 border-slate-600/50 text-slate-200",
};

const PASSIVE_TIER_COLORS: Record<string, string> = {
  Rainbow: "bg-cyan-500/20 border-cyan-400/60 text-cyan-200",
  Gold: "bg-amber-500/20 border-amber-400/55 text-amber-200",
  Silver: "bg-slate-700/50 border-slate-500/50 text-slate-200",
  Negative: "bg-rose-500/20 border-rose-500/45 text-rose-200",
  Neutral: "bg-slate-800 border-slate-700 text-slate-300",
};

const WORK_TYPES = [
  "Kindling",
  "Watering",
  "Planting",
  "Electricity",
  "Handiwork",
  "Gathering",
  "Lumbering",
  "Mining",
  "Oil Extraction",
  "Medicine",
  "Cooling",
  "Transporting",
  "Farming",
];

function computeBreedingChild(
  pa: SidequestPalEntry | undefined,
  pb: SidequestPalEntry | undefined,
  specialMap: Map<string, SidequestPalEntry>,
  breedPool: SidequestPalEntry[]
): { child: SidequestPalEntry; method: "same" | "special" | "formula" } | null {
  if (!pa || !pb) return null;
  if (pa.id === pb.id) return { child: pa, method: "same" };
  const key = [pa.id, pb.id].sort().join("|");
  const special = specialMap.get(key);
  if (special) return { child: special, method: "special" };
  if (breedPool.length === 0 || pa.combi_rank <= 0 || pb.combi_rank <= 0) return null;

  const target = Math.floor((pa.combi_rank + pb.combi_rank + 1) / 2);
  let best = breedPool[0];
  let bestDiff = Math.abs(best.combi_rank - target);
  for (let i = 1; i < breedPool.length; i += 1) {
    const cand = breedPool[i];
    const diff = Math.abs(cand.combi_rank - target);
    if (
      diff < bestDiff ||
      (diff === bestDiff && cand.combi_dup_priority < best.combi_dup_priority)
    ) {
      best = cand;
      bestDiff = diff;
    }
  }
  return { child: best, method: "formula" };
}

export const SidequestCompendiumView: React.FC<Props> = ({
  gameId = "palworld",
  gameName,
  games = [],
  capabilities,
  compendium,
  loading,
  recipes = [],
  onJumpToHabitat,
  onJumpToRecipeByName,
  onFocusPin,
  onOpenSaveSync,
  onSelectGame,
  onLabResearchToggled,
}) => {
  const hasCreatures = Boolean((compendium?.pals?.length ?? 0) > 0 && capabilities?.creatures !== false);
  const [subTab, setSubTab] = useState<"paldex" | "breeding" | "passives" | "lab" | "encyclopedia">(
    hasCreatures ? "paldex" : "encyclopedia"
  );
  const [encCategory, setEncCategory] = useState("All");
  const [encSearch, setEncSearch] = useState("");
  const [expandedEntryIds, setExpandedEntryIds] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setEncCategory("All");
    setEncSearch("");
    if (!hasCreatures) {
      setSubTab("encyclopedia");
    } else if (subTab === "encyclopedia" && (compendium?.pals?.length ?? 0) > 0) {
      setSubTab("paldex");
    }
  }, [gameId, hasCreatures]);

  // Paldex filters
  const [search, setSearch] = useState("");
  const [elementFilter, setElementFilter] = useState("All");
  const [workFilter, setWorkFilter] = useState("All");
  const [minWorkLv, setMinWorkLv] = useState(1);
  const [captureFilter, setCaptureFilter] = useState<"all" | "captured" | "missing">("all");
  const [sortBy, setSortBy] = useState<"zukan" | "attack" | "hp" | "work">("zukan");
  const [expandedRosterId, setExpandedRosterId] = useState<string | null>(null);
  const [expandedSkillsId, setExpandedSkillsId] = useState<string | null>(null);

  // Breeding state
  const [breedMode, setBreedMode] = useState<"combine" | "target">("combine");
  const [parentAId, setParentAId] = useState("");
  const [parentBId, setParentBId] = useState("");
  const [targetChildId, setTargetChildId] = useState("");
  const [targetSearch, setTargetSearch] = useState("");
  const [requiredTraitId, setRequiredTraitId] = useState("");

  // Passive & Lab filters
  const [passiveSearch, setPassiveSearch] = useState("");
  const [passiveTier, setPassiveTier] = useState("All");
  const [labCat, setLabCat] = useState("All");
  const [labSearch, setLabSearch] = useState("");

  const pals = compendium?.pals ?? [];
  const palCaptures = compendium?.pal_captures ?? {};
  const passivesMap = compendium?.passives ?? {};
  const labResearch = compendium?.lab_research ?? [];
  const ownedPals = compendium?.owned_pals ?? [];
  const labDoneSet = useMemo(() => new Set(compendium?.lab_research_done ?? []), [compendium]);

  const recipeNamesSet = useMemo(
    () => new Set(recipes.map((r) => r.name.toLowerCase())),
    [recipes]
  );

  const palById = useMemo(() => {
    const map = new Map<string, SidequestPalEntry>();
    for (const p of pals) map.set(p.id, p);
    return map;
  }, [pals]);

  const ownedByPalId = useMemo(() => {
    const map = new Map<string, typeof ownedPals>();
    for (const op of ownedPals) {
      const lst = map.get(op.pal_id) ?? [];
      lst.push(op);
      map.set(op.pal_id, lst);
    }
    return map;
  }, [ownedPals]);

  const ownedTraitsByPalId = useMemo(() => {
    const map = new Map<string, Set<string>>();
    for (const op of ownedPals) {
      let s = map.get(op.pal_id);
      if (!s) {
        s = new Set<string>();
        map.set(op.pal_id, s);
      }
      for (const t of op.passives) s.add(t);
    }
    return map;
  }, [ownedPals]);

  const ownedTraitOptions = useMemo(() => {
    const counts = new Map<string, number>();
    for (const op of ownedPals) {
      for (const pid of op.passives) {
        counts.set(pid, (counts.get(pid) ?? 0) + 1);
      }
    }
    return Array.from(counts.entries())
      .map(([id, count]) => ({
        id,
        count,
        name: passivesMap[id]?.name || id,
        rank: passivesMap[id]?.rank ?? 0,
      }))
      .sort((a, b) => b.rank - a.rank || b.count - a.count || a.name.localeCompare(b.name));
  }, [ownedPals, passivesMap]);

  const specialMap = useMemo(() => {
    const map = new Map<string, SidequestPalEntry>();
    for (const sp of compendium?.breeding_specials ?? []) {
      const child = palById.get(sp.child);
      if (child) {
        map.set([sp.parent_a, sp.parent_b].sort().join("|"), child);
      }
    }
    return map;
  }, [compendium, palById]);

  const breedPool = useMemo(
    () => pals.filter((p) => !p.ignore_combi && p.combi_rank > 0),
    [pals]
  );

  const elements = useMemo(() => {
    const s = new Set<string>();
    for (const p of pals) {
      for (const e of p.elements) s.add(e);
    }
    return ["All", ...Array.from(s).sort()];
  }, [pals]);

  const capturedTotal = useMemo(
    () => pals.filter((p) => (palCaptures[p.id] ?? 0) > 0).length,
    [pals, palCaptures]
  );

  const filteredPals = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = pals.filter((p) => {
      if (elementFilter !== "All" && !p.elements.includes(elementFilter)) return false;
      if (workFilter !== "All" && (p.work_suitability[workFilter] ?? 0) < minWorkLv) return false;
      const cap = palCaptures[p.id] ?? 0;
      if (captureFilter === "captured" && cap <= 0) return false;
      if (captureFilter === "missing" && cap > 0) return false;
      if (q) {
        const hit =
          p.name.toLowerCase().includes(q) ||
          p.zukan_label.toLowerCase().includes(q) ||
          (p.partner_skill?.name || "").toLowerCase().includes(q) ||
          (p.partner_skill?.description || "").toLowerCase().includes(q) ||
          p.drops.some((d) => d.toLowerCase().includes(q));
        if (!hit) return false;
      }
      return true;
    });

    if (sortBy === "attack") {
      return [...list].sort((a, b) => b.attack - a.attack || a.zukan_index - b.zukan_index);
    }
    if (sortBy === "hp") {
      return [...list].sort((a, b) => b.hp - a.hp || a.zukan_index - b.zukan_index);
    }
    if (sortBy === "work") {
      return [...list].sort((a, b) => {
        const aw = workFilter !== "All" ? a.work_suitability[workFilter] ?? 0 : Math.max(0, ...Object.values(a.work_suitability));
        const bw = workFilter !== "All" ? b.work_suitability[workFilter] ?? 0 : Math.max(0, ...Object.values(b.work_suitability));
        return bw - aw || a.zukan_index - b.zukan_index;
      });
    }
    return list;
  }, [pals, search, elementFilter, workFilter, minWorkLv, captureFilter, sortBy, palCaptures]);

  const effectiveParentA = parentAId && palById.has(parentAId) ? parentAId : pals[0]?.id ?? "";
  const effectiveParentB = parentBId && palById.has(parentBId) ? parentBId : pals[1]?.id ?? pals[0]?.id ?? "";
  const effectiveTarget =
    targetChildId && palById.has(targetChildId)
      ? targetChildId
      : (pals.find((p) => p.id === "Anubis")?.id ?? pals[0]?.id ?? "");

  const combinedResult = useMemo(
    () =>
      computeBreedingChild(
        palById.get(effectiveParentA),
        palById.get(effectiveParentB),
        specialMap,
        breedPool
      ),
    [effectiveParentA, effectiveParentB, palById, specialMap, breedPool]
  );

  const reverseBreedPairs = useMemo(() => {
    if (breedMode !== "target" || !effectiveTarget) return [];
    const results: {
      pa: SidequestPalEntry;
      pb: SidequestPalEntry;
      method: "special" | "formula";
      ownedBoth: boolean;
      ownedCount: number;
      hasTrait: boolean;
    }[] = [];

    for (let i = 0; i < pals.length; i += 1) {
      const pa = pals[i];
      for (let j = i + 1; j < pals.length; j += 1) {
        const pb = pals[j];
        const res = computeBreedingChild(pa, pb, specialMap, breedPool);
        if (res && res.child.id === effectiveTarget && res.method !== "same") {
          const ownA = (palCaptures[pa.id] ?? 0) > 0 || (ownedByPalId.get(pa.id)?.length ?? 0) > 0;
          const ownB = (palCaptures[pb.id] ?? 0) > 0 || (ownedByPalId.get(pb.id)?.length ?? 0) > 0;
          const hasTrait = Boolean(
            requiredTraitId &&
              ((ownedTraitsByPalId.get(pa.id)?.has(requiredTraitId) ?? false) ||
                (ownedTraitsByPalId.get(pb.id)?.has(requiredTraitId) ?? false))
          );
          if (requiredTraitId && !hasTrait) continue;
          results.push({
            pa,
            pb,
            method: res.method,
            ownedBoth: ownA && ownB,
            ownedCount: (ownA ? 1 : 0) + (ownB ? 1 : 0),
            hasTrait,
          });
        }
      }
    }

    results.sort((a, b) => {
      if (a.hasTrait !== b.hasTrait) return a.hasTrait ? -1 : 1;
      if (a.ownedBoth !== b.ownedBoth) return a.ownedBoth ? -1 : 1;
      if (a.ownedCount !== b.ownedCount) return b.ownedCount - a.ownedCount;
      if (a.method !== b.method) return a.method === "special" ? -1 : 1;
      return a.pa.zukan_index + a.pb.zukan_index - (b.pa.zukan_index + b.pb.zukan_index);
    });
    return results.slice(0, 90);
  }, [breedMode, effectiveTarget, pals, specialMap, breedPool, palCaptures, ownedByPalId, ownedTraitsByPalId, requiredTraitId]);

  const passiveList = useMemo(() => {
    const q = passiveSearch.trim().toLowerCase();
    return Object.values(passivesMap)
      .filter((ps) => {
        if (passiveTier !== "All" && ps.tier !== passiveTier) return false;
        if (q && !ps.name.toLowerCase().includes(q) && !ps.description.toLowerCase().includes(q)) {
          return false;
        }
        return true;
      })
      .sort((a, b) => b.rank - a.rank || a.name.localeCompare(b.name));
  }, [passivesMap, passiveSearch, passiveTier]);

  const labCategories = useMemo(
    () => ["All", ...Array.from(new Set(labResearch.map((l) => l.category))).sort()],
    [labResearch]
  );

  const filteredLab = useMemo(() => {
    const q = labSearch.trim().toLowerCase();
    return labResearch.filter((l) => {
      if (labCat !== "All" && l.category !== labCat) return false;
      if (
        q &&
        !l.name.toLowerCase().includes(q) &&
        !l.effect.toLowerCase().includes(q) &&
        !l.materials.some((m) => m.item_name.toLowerCase().includes(q))
      ) {
        return false;
      }
      return true;
    });
  }, [labResearch, labCat, labSearch]);

  const entries = compendium?.entries ?? [];
  const { entryCategories, categoryCounts } = useMemo(() => {
    const counts: Record<string, number> = { All: entries.length };
    const order: string[] = ["All"];
    for (const e of entries) {
      if (e.category) {
        if (!(e.category in counts)) order.push(e.category);
        counts[e.category] = (counts[e.category] ?? 0) + 1;
      }
    }
    return { entryCategories: order, categoryCounts: counts };
  }, [entries]);

  const filteredEntries = useMemo(() => {
    const q = encSearch.trim().toLowerCase();
    return entries.filter((e) => {
      if (encCategory !== "All" && e.category !== encCategory) return false;
      if (
        q &&
        !e.name.toLowerCase().includes(q) &&
        !(e.sub_category || "").toLowerCase().includes(q) &&
        !(e.description || "").toLowerCase().includes(q) &&
        !(e.region || "").toLowerCase().includes(q) &&
        !(e.station || "").toLowerCase().includes(q) &&
        !(e.gather_sources || []).some((gs) => gs.toLowerCase().includes(q))
      ) {
        return false;
      }
      return true;
    });
  }, [entries, encCategory, encSearch]);

  if (loading) {
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-400">
        Loading Compendium &amp; Encyclopedia...
      </div>
    );
  }

  if (!compendium || (!hasCreatures && entries.length === 0)) {
    const compendiumGames = games.filter(
      (g) => g.has_compendium || g.capabilities?.compendium !== false
    );
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center space-y-3">
        <Sparkles className="w-7 h-7 text-amber-400 mx-auto" />
        <div className="text-sm font-bold text-slate-200">
          No Compendium Data for {gameName || "This Game"}
        </div>
        <p className="text-xs text-slate-400 max-w-md mx-auto">
          The Compendium populates automatically from your recipes, tech tree, notable map POIs, and any imported creature or encyclopedia packs.
        </p>
        {onSelectGame && compendiumGames.length > 0 && (
          <div className="flex flex-wrap justify-center gap-2 pt-1">
            {compendiumGames.map((cg) => (
              <button
                key={cg.id}
                type="button"
                onClick={() => onSelectGame(cg.id)}
                className="px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/45 text-amber-200 text-xs font-semibold"
              >
                Open {cg.name} Compendium &rarr;
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Top Compendium Bar */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="inline-flex flex-wrap rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-xs">
            {hasCreatures && (
              <>
                <button
                  type="button"
                  onClick={() => setSubTab("paldex")}
                  className={`px-3 py-1.5 rounded-md font-semibold flex items-center gap-1.5 ${
                    subTab === "paldex"
                      ? "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Flame className="w-3.5 h-3.5" /> Dex &amp; Work Finder ({pals.length})
                </button>
                {capabilities?.breeding !== false && (
                  <button
                    type="button"
                    onClick={() => setSubTab("breeding")}
                    className={`px-3 py-1.5 rounded-md font-semibold flex items-center gap-1.5 ${
                      subTab === "breeding"
                        ? "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    <Dna className="w-3.5 h-3.5" /> Breeding
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setSubTab("passives")}
                  className={`px-3 py-1.5 rounded-md font-semibold flex items-center gap-1.5 ${
                    subTab === "passives"
                      ? "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Zap className="w-3.5 h-3.5" /> Passive Traits ({Object.keys(passivesMap).length})
                </button>
                {labResearch.length > 0 && capabilities?.lab_research !== false && (
                  <button
                    type="button"
                    onClick={() => setSubTab("lab")}
                    className={`px-3 py-1.5 rounded-md font-semibold flex items-center gap-1.5 ${
                      subTab === "lab"
                        ? "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    <FlaskConical className="w-3.5 h-3.5" /> Lab Research ({labDoneSet.size}/{labResearch.length})
                  </button>
                )}
              </>
            )}
            <button
              type="button"
              onClick={() => setSubTab("encyclopedia")}
              className={`px-3 py-1.5 rounded-md font-semibold flex items-center gap-1.5 ${
                subTab === "encyclopedia"
                  ? "bg-amber-500/20 text-amber-200 border border-amber-500/40"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <BookOpen className="w-3.5 h-3.5" /> Encyclopedia ({entries.length})
            </button>
          </div>

          {hasCreatures ? (
            <div className="text-xs text-slate-400 tabular-nums">
              Captured:{" "}
              <strong className="text-emerald-300">
                {capturedTotal}/{pals.length}
              </strong>
              {ownedPals.length > 0 && (
                <span className="ml-2 text-sky-300">· {ownedPals.length} in Roster</span>
              )}
            </div>
          ) : (
            <div className="text-xs text-slate-400">
              {gameName || "Game"} Encyclopedia ·{" "}
              <strong className="text-amber-300">{entries.length}</strong> searchable entries
            </div>
          )}
        </div>

        {onOpenSaveSync && (
          <button
            type="button"
            onClick={onOpenSaveSync}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/40 text-sky-200 text-xs font-semibold"
          >
            <HardDrive className="w-3.5 h-3.5" /> Sync Save Progress
          </button>
        )}
      </div>

      {subTab === "paldex" ? (
        <div className="space-y-4">
          {/* Search & Filters */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 text-xs">
              <div className="md:col-span-4 relative">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search name, #No, partner skill, or drop..."
                  className="w-full pl-8 pr-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-500"
                />
              </div>

              <div className="md:col-span-3 flex items-center gap-1.5">
                <select
                  value={workFilter}
                  onChange={(e) => setWorkFilter(e.target.value)}
                  className="flex-1 px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-500"
                >
                  <option value="All">All Work Suitabilities</option>
                  {WORK_TYPES.map((w) => (
                    <option key={w} value={w}>
                      Work: {w}
                    </option>
                  ))}
                </select>
                {workFilter !== "All" && (
                  <select
                    value={minWorkLv}
                    onChange={(e) => setMinWorkLv(Number(e.target.value))}
                    className="w-20 px-2 py-2 rounded-lg bg-slate-950 border border-slate-700 text-amber-300 font-semibold"
                  >
                    {[1, 2, 3, 4, 5].map((lv) => (
                      <option key={lv} value={lv}>
                        Lv {lv}+
                      </option>
                    ))}
                  </select>
                )}
              </div>

              <div className="md:col-span-3 flex items-center gap-1">
                {(["all", "captured", "missing"] as const).map((cf) => (
                  <button
                    key={cf}
                    type="button"
                    onClick={() => setCaptureFilter(cf)}
                    className={`flex-1 px-2 py-2 rounded-lg border font-semibold capitalize ${
                      captureFilter === cf
                        ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                        : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {cf}
                  </button>
                ))}
              </div>

              <div className="md:col-span-2">
                <select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
                  className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
                >
                  <option value="zukan">Sort: Dex #</option>
                  <option value="work">Sort: Work Lv</option>
                  <option value="attack">Sort: Attack</option>
                  <option value="hp">Sort: HP</option>
                </select>
              </div>
            </div>

            <div className="flex flex-wrap gap-1.5 text-[11px]">
              {elements.map((el) => (
                <button
                  key={el}
                  type="button"
                  onClick={() => setElementFilter(el)}
                  className={`px-2.5 py-1 rounded-full border font-semibold ${
                    elementFilter === el
                      ? "bg-amber-500/25 border-amber-400/50 text-amber-100"
                      : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {el}
                </button>
              ))}
              <span className="ml-auto text-slate-400 self-center tabular-nums">
                Showing {filteredPals.length} of {pals.length}
              </span>
            </div>
          </div>

          {/* Pal Cards Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {filteredPals.map((p) => {
              const cap = palCaptures[p.id] ?? 0;
              const roster = ownedByPalId.get(p.id) ?? [];
              const rosterOpen = expandedRosterId === p.id;
              const skillsOpen = expandedSkillsId === p.id;
              return (
                <div
                  key={p.id}
                  className={`rounded-xl p-3.5 border flex flex-col justify-between gap-2.5 ${
                    cap > 0 || roster.length > 0
                      ? "bg-[#0d1424] border-emerald-500/35"
                      : "bg-[#0d1424] border-slate-800"
                  }`}
                >
                  <div className="space-y-2">
                    <div className="flex items-start gap-3">
                      <div className="w-14 h-14 rounded-xl bg-slate-950 border border-slate-700 shrink-0 overflow-hidden flex items-center justify-center">
                        {p.icon_url ? (
                          <img
                            src={p.icon_url}
                            alt={p.name}
                            loading="lazy"
                            className="w-full h-full object-cover"
                          />
                        ) : (
                          <Sparkles className="w-5 h-5 text-slate-600" />
                        )}
                      </div>

                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-400">
                              #{p.zukan_label}
                            </span>
                            <span className="text-sm font-bold text-slate-100 truncate">{p.name}</span>
                            {p.nocturnal && (
                              <span title="Nocturnal (works through the night)">
                                <Moon className="w-3 h-3 text-indigo-300" />
                              </span>
                            )}
                          </div>
                          {cap > 0 && (
                            <span
                              className={`px-1.5 py-0.5 rounded text-[10px] font-bold tabular-nums shrink-0 ${
                                cap >= 12
                                  ? "bg-emerald-500/20 border border-emerald-500/40 text-emerald-300"
                                  : "bg-sky-500/15 border border-sky-500/35 text-sky-300"
                              }`}
                            >
                              {cap >= 12 ? `x${cap} MAX` : `x${cap}/12`}
                            </span>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-1">
                          {p.elements.map((el) => (
                            <span
                              key={el}
                              className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${
                                ELEMENT_COLORS[el] ?? ELEMENT_COLORS.Normal
                              }`}
                            >
                              {el}
                            </span>
                          ))}
                          <span className="ml-auto inline-flex items-center gap-2 text-[10px] text-slate-400 tabular-nums">
                            <span className="inline-flex items-center gap-0.5">
                              <Heart className="w-2.5 h-2.5 text-rose-400" /> {p.hp}
                            </span>
                            <span className="inline-flex items-center gap-0.5">
                              <Swords className="w-2.5 h-2.5 text-amber-400" /> {p.attack}
                            </span>
                            <span className="inline-flex items-center gap-0.5">
                              <Shield className="w-2.5 h-2.5 text-cyan-400" /> {p.defense}
                            </span>
                          </span>
                        </div>

                        {Object.keys(p.work_suitability).length > 0 && (
                          <div className="flex flex-wrap gap-1 pt-0.5">
                            {Object.entries(p.work_suitability).map(([wname, lv]) => (
                              <span
                                key={wname}
                                className={`px-1.5 py-0.5 rounded text-[10px] border tabular-nums ${
                                  workFilter === wname
                                    ? "bg-amber-500/25 border-amber-400/50 text-amber-100 font-bold"
                                    : "bg-slate-900/90 border-slate-700/80 text-slate-300"
                                }`}
                              >
                                {wname} <strong>Lv{lv}</strong>
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Partner Skill */}
                    {p.partner_skill && (
                      <div className="bg-slate-950/65 border border-slate-800/90 rounded-lg p-2 text-[11px] space-y-0.5">
                        <div className="font-bold text-amber-300 flex items-center justify-between gap-2">
                          <span>Partner: {p.partner_skill.name}</span>
                          <div className="flex items-center gap-1.5">
                            {(p.active_skills?.length ?? 0) > 0 && (
                              <button
                                type="button"
                                onClick={() => setExpandedSkillsId(skillsOpen ? null : p.id)}
                                className="text-[10px] text-cyan-300 hover:underline inline-flex items-center gap-0.5"
                              >
                                Skills ({p.active_skills!.length})
                                {skillsOpen ? <ChevronUp className="w-2.5 h-2.5" /> : <ChevronDown className="w-2.5 h-2.5" />}
                              </button>
                            )}
                            {roster.length > 0 && (
                              <button
                                type="button"
                                onClick={() => setExpandedRosterId(rosterOpen ? null : p.id)}
                                className="text-[10px] text-sky-300 hover:underline inline-flex items-center gap-0.5"
                              >
                                Roster ({roster.length})
                                {rosterOpen ? <ChevronUp className="w-2.5 h-2.5" /> : <ChevronDown className="w-2.5 h-2.5" />}
                              </button>
                            )}
                          </div>
                        </div>
                        {p.partner_skill.description && (
                          <p className="text-[10px] text-slate-400 leading-snug line-clamp-2">
                            {p.partner_skill.description}
                          </p>
                        )}
                      </div>
                    )}

                    {/* Active Skills Expandable */}
                    {skillsOpen && (p.active_skills?.length ?? 0) > 0 && (
                      <div className="bg-slate-950 border border-cyan-500/30 rounded-lg p-2 space-y-1 max-h-36 overflow-y-auto text-[10px]">
                        {p.active_skills!.map((sk) => (
                          <div key={`${sk.level}-${sk.id}`} className="flex items-center justify-between gap-2">
                            <span className="text-slate-200 truncate">
                              <strong className="text-cyan-300">Lv{sk.level}</strong> {sk.name}
                            </span>
                            <span className="text-slate-400 shrink-0 tabular-nums">
                              {sk.element} · Pwr {sk.power}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Owned Roster Expandable */}
                    {rosterOpen && roster.length > 0 && (
                      <div className="bg-slate-950 border border-sky-500/35 rounded-lg p-2 space-y-1.5 max-h-40 overflow-y-auto text-[10px]">
                        {roster.slice(0, 12).map((op, idx) => (
                          <div key={idx} className="border-b border-slate-800/70 pb-1 last:border-0 last:pb-0">
                            <div className="flex items-center justify-between text-slate-200 tabular-nums">
                              <span>
                                <strong>Lv {op.level}</strong>
                                {op.rank > 1 ? ` · ★${op.rank - 1}` : ""}
                                {op.is_alpha ? " · Alpha" : ""}
                              </span>
                              {(op.hp_iv != null || op.atk_iv != null) && (
                                <span className="text-slate-400">
                                  IVs {op.hp_iv ?? "-"}/{op.atk_iv ?? "-"}/{op.def_iv ?? "-"}
                                </span>
                              )}
                            </div>
                            {op.passives.length > 0 && (
                              <div className="flex flex-wrap gap-1 mt-0.5">
                                {op.passives.map((psId) => {
                                  const psMeta = passivesMap[psId];
                                  return (
                                    <span
                                      key={psId}
                                      className={`px-1 py-0.2 rounded border text-[9px] ${
                                        PASSIVE_TIER_COLORS[psMeta?.tier ?? "Silver"]
                                      }`}
                                    >
                                      {psMeta?.name ?? psId}
                                    </span>
                                  );
                                })}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Drops + Habitat Map Jump */}
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/70 text-[10px]">
                    <div className="flex flex-wrap items-center gap-1 min-w-0">
                      <span className="text-slate-500">Drops:</span>
                      {p.drops.length === 0 ? (
                        <span className="text-slate-600">—</span>
                      ) : (
                        p.drops.slice(0, 4).map((drop) => (
                          <button
                            key={drop}
                            type="button"
                            onClick={() =>
                              onJumpToRecipeByName(drop, !recipeNamesSet.has(drop.toLowerCase()))
                            }
                            className="px-1.5 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-amber-200"
                            title="Open in Crafting / Filter recipes using this drop"
                          >
                            {drop}
                          </button>
                        ))
                      )}
                    </div>

                    <button
                      type="button"
                      disabled={p.habitat_count === 0}
                      onClick={() => onJumpToHabitat(p.id)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold disabled:opacity-35 shrink-0"
                    >
                      <MapPin className="w-3 h-3" />
                      {p.habitat_count > 0 ? `Habitat (${p.habitat_count})` : "Egg / Special Only"}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : subTab === "breeding" ? (
        /* Breeding Calculator */
        <div className="space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
              <button
                type="button"
                onClick={() => setBreedMode("combine")}
                className={`px-3 py-1.5 rounded-md font-semibold ${
                  breedMode === "combine" ? "bg-sky-500/20 text-sky-200" : "text-slate-400"
                }`}
              >
                Combine Two Parents
              </button>
              <button
                type="button"
                onClick={() => setBreedMode("target")}
                className={`px-3 py-1.5 rounded-md font-semibold ${
                  breedMode === "target" ? "bg-sky-500/20 text-sky-200" : "text-slate-400"
                }`}
              >
                How to Breed Target
              </button>
            </div>
            <div className="text-slate-400 text-[11px]">
              Uses exact <code>DT_PalCombiUnique</code> special pairs &amp; <code>CombiRank</code> midpoint math
            </div>
          </div>

          {breedMode === "combine" ? (
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-center">
              <div className="lg:col-span-4 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2 text-xs">
                <label className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Parent A
                </label>
                <select
                  value={effectiveParentA}
                  onChange={(e) => setParentAId(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  {pals.map((p) => (
                    <option key={p.id} value={p.id}>
                      #{p.zukan_label} {p.name} ({(palCaptures[p.id] ?? 0) > 0 ? "Owned" : "Unowned"})
                    </option>
                  ))}
                </select>
                {palById.get(effectiveParentA) && (
                  <div className="flex items-center gap-3 pt-2">
                    <img
                      src={palById.get(effectiveParentA)!.icon_url}
                      alt=""
                      className="w-12 h-12 rounded-lg bg-slate-950 border border-slate-700 object-cover"
                    />
                    <div>
                      <div className="font-bold text-slate-100">{palById.get(effectiveParentA)!.name}</div>
                      <div className="text-[10px] text-slate-400">
                        Breed Power: {palById.get(effectiveParentA)!.combi_rank}
                      </div>
                    </div>
                  </div>
                )}
              </div>

              <div className="lg:col-span-4 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2 text-xs">
                <label className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Parent B
                </label>
                <select
                  value={effectiveParentB}
                  onChange={(e) => setParentBId(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  {pals.map((p) => (
                    <option key={p.id} value={p.id}>
                      #{p.zukan_label} {p.name} ({(palCaptures[p.id] ?? 0) > 0 ? "Owned" : "Unowned"})
                    </option>
                  ))}
                </select>
                {palById.get(effectiveParentB) && (
                  <div className="flex items-center gap-3 pt-2">
                    <img
                      src={palById.get(effectiveParentB)!.icon_url}
                      alt=""
                      className="w-12 h-12 rounded-lg bg-slate-950 border border-slate-700 object-cover"
                    />
                    <div>
                      <div className="font-bold text-slate-100">{palById.get(effectiveParentB)!.name}</div>
                      <div className="text-[10px] text-slate-400">
                        Breed Power: {palById.get(effectiveParentB)!.combi_rank}
                      </div>
                    </div>
                  </div>
                )}
              </div>

              <div className="lg:col-span-4 bg-[#0d1424] border border-amber-500/40 rounded-xl p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-amber-300">
                    Egg Offspring
                  </span>
                  {combinedResult && (
                    <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] text-amber-200 font-semibold">
                      {combinedResult.method === "special"
                        ? "Unique Combination"
                        : combinedResult.method === "same"
                        ? "Purebred"
                        : "Standard CombiRank"}
                    </span>
                  )}
                </div>
                {combinedResult ? (
                  <div className="flex items-center gap-3 pt-1">
                    {combinedResult.child.icon_url && (
                      <img
                        src={combinedResult.child.icon_url}
                        alt={combinedResult.child.name}
                        className="w-14 h-14 rounded-xl bg-slate-950 border border-amber-400/50 object-cover"
                      />
                    )}
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="text-sm font-extrabold text-slate-100">
                        #{combinedResult.child.zukan_label} {combinedResult.child.name}
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {Object.entries(combinedResult.child.work_suitability).map(([wk, lv]) => (
                          <span
                            key={wk}
                            className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-300"
                          >
                            {wk} Lv{lv}
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="text-slate-500 py-3">Select two valid parents.</div>
                )}
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center gap-3 text-xs">
                <span className="font-bold text-amber-300">Target:</span>
                <select
                  value={effectiveTarget}
                  onChange={(e) => setTargetChildId(e.target.value)}
                  className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 min-w-[210px]"
                >
                  {pals.map((p) => (
                    <option key={p.id} value={p.id}>
                      #{p.zukan_label} {p.name}
                    </option>
                  ))}
                </select>
                {ownedTraitOptions.length > 0 && (
                  <select
                    value={requiredTraitId}
                    onChange={(e) => setRequiredTraitId(e.target.value)}
                    className="px-3 py-2 rounded-lg bg-slate-950 border border-sky-500/40 text-sky-200 max-w-[230px]"
                  >
                    <option value="">Any Owned Parent Traits</option>
                    {ownedTraitOptions.map((tr) => (
                      <option key={tr.id} value={tr.id}>
                        Owned Trait: {tr.name} ({tr.count})
                      </option>
                    ))}
                  </select>
                )}
                <input
                  value={targetSearch}
                  onChange={(e) => setTargetSearch(e.target.value)}
                  placeholder="Filter parent name..."
                  className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <span className="ml-auto text-slate-400">
                  {reverseBreedPairs.length} parent pairs (owned pairs pinned first)
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {reverseBreedPairs
                  .filter(
                    (row) =>
                      !targetSearch.trim() ||
                      row.pa.name.toLowerCase().includes(targetSearch.trim().toLowerCase()) ||
                      row.pb.name.toLowerCase().includes(targetSearch.trim().toLowerCase())
                  )
                  .map((row) => (
                    <div
                      key={`${row.pa.id}-${row.pb.id}`}
                      className={`p-3 rounded-xl border flex items-center justify-between gap-2 text-xs ${
                        row.hasTrait
                          ? "bg-sky-500/10 border-sky-400/50"
                          : row.ownedBoth
                          ? "bg-emerald-500/10 border-emerald-500/40"
                          : "bg-[#0d1424] border-slate-800"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <img
                          src={row.pa.icon_url}
                          alt={row.pa.name}
                          className="w-9 h-9 rounded-lg bg-slate-950 border border-slate-700 object-cover shrink-0"
                        />
                        <div className="min-w-0">
                          <div className="font-semibold text-slate-100 truncate">
                            {row.pa.name} + {row.pb.name}
                          </div>
                          <div className="text-[10px] text-slate-400">
                            {row.method === "special" ? "Unique Pairing" : "CombiRank"}
                            {row.hasTrait && requiredTraitId ? ` · Has ${passivesMap[requiredTraitId]?.name || requiredTraitId}` : ""}
                          </div>
                        </div>
                        <img
                          src={row.pb.icon_url}
                          alt={row.pb.name}
                          className="w-9 h-9 rounded-lg bg-slate-950 border border-slate-700 object-cover shrink-0"
                        />
                      </div>

                      {row.ownedBoth ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 text-[10px] font-bold shrink-0">
                          <Check className="w-3 h-3" /> Owned
                        </span>
                      ) : row.ownedCount === 1 ? (
                        <span className="px-2 py-0.5 rounded bg-sky-500/15 border border-sky-500/35 text-sky-300 text-[10px] font-semibold shrink-0">
                          1/2 Owned
                        </span>
                      ) : null}
                    </div>
                  ))}
              </div>
            </div>
          )}
        </div>
      ) : subTab === "passives" ? (
        /* Passive Skill Reference */
        <div className="space-y-3">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center gap-2.5 text-xs">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                value={passiveSearch}
                onChange={(e) => setPassiveSearch(e.target.value)}
                placeholder="Search passive trait name or stat effect (e.g. Work Speed, Movement)..."
                className="w-full pl-8 pr-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </div>
            {(["All", "Rainbow", "Gold", "Silver", "Negative"] as const).map((tier) => (
              <button
                key={tier}
                type="button"
                onClick={() => setPassiveTier(tier)}
                className={`px-3 py-1.5 rounded-lg border font-semibold ${
                  passiveTier === tier
                    ? "bg-amber-500/20 border-amber-400/50 text-amber-200"
                    : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {tier}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {passiveList.slice(0, 150).map((ps) => (
              <div
                key={ps.id}
                className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-1 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-slate-100">{ps.name}</span>
                  <span
                    className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                      PASSIVE_TIER_COLORS[ps.tier] ?? PASSIVE_TIER_COLORS.Silver
                    }`}
                  >
                    {ps.tier}
                  </span>
                </div>
                <p className="text-[11px] text-slate-400 leading-snug">{ps.description || ps.id}</p>
              </div>
            ))}
          </div>
        </div>
      ) : (
        /* Lab Research Tree */
        <div className="space-y-3">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center gap-2.5 text-xs">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                value={labSearch}
                onChange={(e) => setLabSearch(e.target.value)}
                placeholder="Search research project, buff, or material..."
                className="w-full pl-8 pr-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </div>
            <div className="flex flex-wrap gap-1">
              {labCategories.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setLabCat(cat)}
                  className={`px-2.5 py-1 rounded-full border text-[11px] font-semibold ${
                    labCat === cat
                      ? "bg-amber-500/20 border-amber-400/50 text-amber-200"
                      : "bg-slate-950 border-slate-800 text-slate-400"
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {filteredLab.map((lab) => {
              const done = labDoneSet.has(lab.id);
              return (
                <div
                  key={lab.id}
                  className={`rounded-xl p-3.5 border flex flex-col justify-between gap-2.5 text-xs ${
                    done ? "bg-emerald-500/10 border-emerald-500/40" : "bg-[#0d1424] border-slate-800"
                  }`}
                >
                  <div className="space-y-1">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-bold text-slate-100">{lab.name}</div>
                        <div className="text-[10px] text-amber-300/85">
                          {lab.category} · {lab.work_amount.toLocaleString()} work
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={async () => {
                          const res = await sidequestApi.toggleLabResearch(gameId, lab.id, !done);
                          onLabResearchToggled?.(res.lab_research_done);
                        }}
                        className={`w-5 h-5 rounded-md border flex items-center justify-center shrink-0 ${
                          done
                            ? "bg-emerald-500 border-emerald-400 text-slate-950"
                            : "bg-slate-950 border-slate-600 text-transparent hover:border-amber-400"
                        }`}
                        title={done ? "Mark incomplete" : "Mark researched"}
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                    </div>
                    <p className="text-[11px] text-slate-300">{lab.effect}</p>
                  </div>

                  {lab.materials.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-2 border-t border-slate-800/70 text-[10px]">
                      {lab.materials.map((m) => (
                        <button
                          key={m.item_name}
                          type="button"
                          onClick={() =>
                            onJumpToRecipeByName(m.item_name, !recipeNamesSet.has(m.item_name.toLowerCase()))
                          }
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-950 hover:bg-slate-800 border border-slate-700 text-slate-200"
                        >
                          {m.icon_url && <img src={m.icon_url} alt="" className="w-3.5 h-3.5" />}
                          {m.item_name} <strong className="text-amber-300">x{m.qty}</strong>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {subTab === "encyclopedia" && (
        <div className="space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex flex-wrap gap-1.5">
              {entryCategories.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setEncCategory(cat)}
                  className={`px-3 py-1 rounded-lg border font-semibold transition ${
                    encCategory === cat
                      ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                      : "bg-slate-900 border-slate-800 text-slate-300 hover:text-white"
                  }`}
                >
                  {cat} ({categoryCounts[cat] ?? 0})
                </button>
              ))}
            </div>
            <div className="relative w-full sm:w-72">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                value={encSearch}
                onChange={(e) => setEncSearch(e.target.value)}
                placeholder="Search gear, manuals, quests, lore..."
                className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {filteredEntries.slice(0, 120).map((entry) => {
              const isExpanded = Boolean(expandedEntryIds[entry.id]);
              const isLongDesc = (entry.description || "").length > 180;
              return (
              <div
                key={entry.id}
                className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-col justify-between gap-2.5 text-xs"
              >
                <div className="space-y-1.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      {entry.icon_url && (
                        <img src={entry.icon_url} alt="" className="w-7 h-7 rounded bg-slate-950 object-contain shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="font-bold text-slate-100 truncate">{entry.name}</div>
                        <div className="text-[10px] text-amber-300/85">
                          {entry.category}
                          {entry.sub_category ? ` · ${entry.sub_category}` : ""}
                          {entry.tier ? ` · ${entry.tier}` : ""}
                        </div>
                      </div>
                    </div>
                    {entry.region && (
                      <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-300 shrink-0">
                        {entry.region}
                      </span>
                    )}
                  </div>

                  {entry.station && (
                    <div className="text-[11px] text-cyan-300/90">
                      Station / Req: <span className="font-semibold">{entry.station}</span>
                    </div>
                  )}

                  {entry.description && (
                    <div className="space-y-1">
                      <p
                        className={`text-[11px] text-slate-300 leading-relaxed whitespace-pre-line ${
                          isExpanded ? "" : "line-clamp-4"
                        }`}
                      >
                        {entry.description}
                      </p>
                      {isLongDesc && (
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedEntryIds((prev) => ({
                              ...prev,
                              [entry.id]: !prev[entry.id],
                            }))
                          }
                          className="text-[10px] font-semibold text-amber-300 hover:text-amber-200"
                        >
                          {isExpanded ? "Show less" : "Show more"}
                        </button>
                      )}
                    </div>
                  )}

                  {entry.gather_sources && entry.gather_sources.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-0.5 text-[10px]">
                      {entry.gather_sources.map((src, i) => (
                        <span
                          key={`${entry.id}-src-${i}`}
                          className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-cyan-200/90"
                        >
                          {src}
                        </span>
                      ))}
                    </div>
                  )}

                  {entry.ingredients && entry.ingredients.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-1 text-[10px]">
                      {entry.ingredients.map((ing, i) => (
                        <span
                          key={`${entry.id}-ing-${i}`}
                          className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300"
                        >
                          {ing.name} {ing.qty ? `×${ing.qty}` : ""}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {(entry.pin_id || entry.recipe_id) && (
                  <div className="flex items-center gap-2 pt-2 border-t border-slate-800/80 text-[11px]">
                    {entry.pin_id && onFocusPin && (
                      <button
                        type="button"
                        onClick={() => onFocusPin(entry.pin_id!)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 font-semibold"
                      >
                        <MapPin className="w-3 h-3" /> View on Map
                      </button>
                    )}
                    {entry.recipe_id && (
                      <button
                        type="button"
                        onClick={() => onJumpToRecipeByName(entry.name, false)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold"
                      >
                        <Hammer className="w-3 h-3" /> Open Recipe
                      </button>
                    )}
                  </div>
                )}
              </div>
              );
            })}
          </div>
          {filteredEntries.length > 120 && (
            <div className="text-center text-[11px] text-slate-400">
              Showing first 120 of {filteredEntries.length} matching entries — refine search to narrow results.
            </div>
          )}
        </div>
      )}
    </div>
  );
};
