import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Calendar, ChevronDown, ChevronLeft, ChevronRight, Database, GitCompare, Globe, HelpCircle, Plus, RefreshCw, RotateCcw, Search, SlidersHorizontal, TrendingUp, X } from "lucide-react";
import { api } from "../api";
import type { AcademyMetricContext } from "../components/AcademyMetricDrawer";
import { AiRatingBadge } from "../components/AiRatingBadge";
import { daysUntil } from "../components/CatalystsPanel";
import { PreBuyPillButton } from "../components/PreBuyPillButton";
import type {
  HydrationStatus,
  PreBuyItem,
  PreBuyStage,
  StockSummary,
  UniversePackInfo,
  ValuationUpgradeStatus,
} from "../types";
import {
  canonicalSector,
  fmtCompact,
  fmtNum,
  fmtPct,
  fmtPrice,
  scoreTextColor,
  tierStyle,
} from "../utils/format";
import { computeStockBubbles, type StockBubble } from "../utils/signals";

interface Props {
  stocks: StockSummary[];
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSelectStock: (symbol: string) => void;
  onCompareSymbols?: (symbols: string[]) => void;
  onRefreshWatchlist: () => Promise<void> | void;
  onExplainMetric?: (ctx: AcademyMetricContext) => void;
}

type SortKey =
  | "symbol"
  | "composite_score"
  | "bargain_score"
  | "model_upside_pct"
  | "price"
  | "change_pct"
  | "pe_fwd"
  | "peg_fwd"
  | "eps_growth_fwd"
  | "rsi_14"
  | "yield_fwd"
  | "market_cap";

type RangeFilters = {
  mcapMin: string;
  mcapMax: string;
  pegMin: string;
  pegMax: string;
  peMin: string;
  peMax: string;
  scoreMin: string;
  scoreMax: string;
  modelUpsideMin: string;
  epsGrMin: string;
  rsiMin: string;
  rsiMax: string;
  yieldMin: string;
};

const EMPTY_RANGE_FILTERS: RangeFilters = {
  mcapMin: "",
  mcapMax: "",
  pegMin: "",
  pegMax: "",
  peMin: "",
  peMax: "",
  scoreMin: "",
  scoreMax: "",
  modelUpsideMin: "",
  epsGrMin: "",
  rsiMin: "",
  rsiMax: "",
  yieldMin: "",
};

type PresetExtra = {
  asymmetryMin?: number;
  scoreDeltaMin?: number;
  debtToFcfMax?: number;
  modelUpsideMax?: number;
  hasForm4Only?: boolean;
  elevatedCycleOnly?: boolean;
  stabilizedBargainOnly?: boolean;
  capitulationWashoutOnly?: boolean;
};

const STRATEGY_PRESETS: ({
  id: string;
  label: string;
  description: string;
  ranges: Partial<RangeFilters>;
  earnings14d?: boolean;
  excludeHighCycleRisk?: boolean;
  alphaFilter?: "rs_leader" | "vol_accum" | "bb_squeeze";
} & PresetExtra)[] = [
  {
    id: "value_quality",
    label: "Value + Quality",
    description: "Score ≥ 70, Model Upside ≥ +10%, Cycle Risk ≠ High",
    ranges: { scoreMin: "70", modelUpsideMin: "10" },
    excludeHighCycleRisk: true,
  },
  {
    id: "asymmetric_bargains",
    label: "Asymmetric Bargains",
    description: "Model Upside ≥ +15%, Asymmetry R:R ≥ 1.5x, Cycle Risk ≠ High",
    ranges: { modelUpsideMin: "15" },
    asymmetryMin: 1.5,
    excludeHighCycleRisk: true,
  },
  {
    id: "garp",
    label: "GARP Gems",
    description: "Score ≥ 75, PEG ≤ 1.2, EPS Growth ≥ 15%",
    ranges: { scoreMin: "75", pegMax: "1.2", epsGrMin: "15" },
  },
  {
    id: "fortress",
    label: "Fortress Compounders",
    description: "Debt/FCF ≤ 1.5x, EPS Growth ≥ 12%, Score ≥ 70",
    ranges: { scoreMin: "70", epsGrMin: "12" },
    debtToFcfMax: 1.5,
  },
  {
    id: "deep_pullback",
    label: "Deep Pullback Value",
    description: "RSI-14 ≤ 40 oversold with Model Upside ≥ +15%",
    ranges: { rsiMax: "40", modelUpsideMin: "15" },
  },
  {
    id: "score_risers",
    label: "Score Risers",
    description: "7D Buy Score inflecting higher (Δ ≥ +3.0)",
    ranges: {},
    scoreDeltaMin: 3.0,
  },
  {
    id: "insider_value",
    label: "Insider + Value",
    description: "Recent SEC Form 4 activity, Score ≥ 65, Model Upside ≥ 0%",
    ranges: { scoreMin: "65", modelUpsideMin: "0" },
    hasForm4Only: true,
  },
  {
    id: "oversold",
    label: "Oversold Quality",
    description: "Score ≥ 70 with RSI-14 ≤ 40 pullback",
    ranges: { scoreMin: "70", rsiMax: "40" },
  },
  {
    id: "dividend",
    label: "Dividend Compounders",
    description: "Score ≥ 65 with Forward Yield ≥ 2.5%",
    ranges: { scoreMin: "65", yieldMin: "2.5" },
  },
  {
    id: "midcap_val",
    label: "Mid-Cap Value",
    description: "Market Cap $1–20B and PEG ≤ 1.5",
    ranges: { mcapMin: "1", mcapMax: "20", pegMax: "1.5" },
  },
  {
    id: "midcap_growth",
    label: "Mid-Cap Growth",
    description: "Market Cap $1–20B and Forward EPS Growth ≥ 15%",
    ranges: { mcapMin: "1", mcapMax: "20", epsGrMin: "15" },
  },
  {
    id: "earnings",
    label: "Upcoming Earnings (14d)",
    description: "Reporting quarterly earnings within 14 days",
    ranges: {},
    earnings14d: true,
  },
  {
    id: "rs_leaders",
    label: "RS Leaders",
    description: "Outperforming SPY by ≥ +5% over 3 months",
    ranges: {},
    alphaFilter: "rs_leader",
  },
  {
    id: "vol_accum",
    label: "Vol Accumulation",
    description: "Unusual volume ≥ 1.5x 20D avg on an up day",
    ranges: {},
    alphaFilter: "vol_accum",
  },
  {
    id: "bb_squeeze",
    label: "BB Squeeze",
    description: "Tight Bollinger Band volatility coil (bottom 20th pct)",
    ranges: {},
    alphaFilter: "bb_squeeze",
  },
  {
    id: "trim_watch",
    label: "Trim Watch",
    description: "Model Upside ≤ -10% with Elevated or High Cycle Risk",
    ranges: {},
    modelUpsideMax: -10,
    elevatedCycleOnly: true,
  },
  {
    id: "stabilized_bargains",
    label: "Stabilized Bargains",
    description: "Bargain Score ≥ 45 and Reversal Stabilized (anti-knife cleared)",
    ranges: {},
    stabilizedBargainOnly: true,
  },
  {
    id: "capitulation_washouts",
    label: "Capitulation Washouts",
    description: "Bargain Score ≥ 35 with quality washout, 200-DMA / model bear floor, or volume reversal",
    ranges: {},
    capitulationWashoutOnly: true,
  },
];

function parseNum(s: string): number | null {
  const t = s.trim();
  if (!t) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
}

function shortTierLabel(tier?: string | null): string {
  if (!tier) return "—";
  if (tier === "Strong Buy") return "SB";
  if (tier === "Hold / Watch") return "Hold";
  if (tier === "Caution") return "Caut";
  return tier;
}

function shortCycleLabel(level?: string | null): string {
  if (!level) return "Est";
  if (level === "Moderate") return "Mod";
  if (level === "Elevated") return "Elev";
  return level;
}

export const DashboardPage: React.FC<Props> = ({
  stocks,
  ownedSymbols,
  prebuyMap,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
  onCompareSymbols,
  onRefreshWatchlist,
  onExplainMetric,
}) => {
  const [search, setSearch] = useState("");
  const [tierFilter, setTierFilter] = useState<string>("ALL");
  const [sectorFilter, setSectorFilter] = useState<string>("ALL");
  const [showFilters, setShowFilters] = useState<boolean>(false);
  const [rangeFilters, setRangeFilters] = useState<RangeFilters>(EMPTY_RANGE_FILTERS);
  const [earningsWithin14d, setEarningsWithin14d] = useState<boolean>(false);
  const [excludeHighCycleRisk, setExcludeHighCycleRisk] = useState<boolean>(false);
  const [hideFallingKnives, setHideFallingKnives] = useState<boolean>(false);
  const [hideOwned, setHideOwned] = useState<boolean>(false);
  const [prebuyOnly, setPrebuyOnly] = useState<boolean>(false);
  const [showDataTools, setShowDataTools] = useState<boolean>(false);
  const dataToolsRef = useRef<HTMLDivElement | null>(null);
  const [alphaFilter, setAlphaFilter] = useState<"rs_leader" | "vol_accum" | "bb_squeeze" | null>(null);
  const [bubbleFilter, setBubbleFilter] = useState<string | null>(null);
  const [aiMemoFilter, setAiMemoFilter] = useState<"all" | "has_memo" | "high_conviction">("all");
  const [activePreset, setActivePreset] = useState<string | null>(null);
  const [pageSize, setPageSize] = useState<number>(50);
  const [page, setPage] = useState<number>(1);
  const [sortKey, setSortKey] = useState<SortKey>("composite_score");
  const [sortAsc, setSortAsc] = useState(false);
  const [hydration, setHydration] = useState<HydrationStatus | null>(null);
  const [ptUpgrade, setPtUpgrade] = useState<ValuationUpgradeStatus | null>(null);
  const [ptBatchLimit, setPtBatchLimit] = useState<number>(50);
  const [packs, setPacks] = useState<UniversePackInfo[]>([]);
  const [universeFilter, setUniverseFilter] = useState<string>("all_equities");
  const [seedingPackId, setSeedingPackId] = useState<string | null>(null);
  const [presetExtra, setPresetExtra] = useState<PresetExtra | null>(null);
  const [selectedCompare, setSelectedCompare] = useState<string[]>([]);
  const [actionError, setActionError] = useState<string | null>(null);
  const pollCountRef = useRef(0);
  const ptPollCountRef = useRef(0);

  const toggleCompareSym = (sym: string) => {
    setSelectedCompare((prev) => {
      if (prev.includes(sym)) return prev.filter((x) => x !== sym);
      if (prev.length >= 4) return [...prev.slice(1), sym];
      return [...prev, sym];
    });
  };

  const { bubblesBySymbol, bubbleOptions } = useMemo(() => {
    const bySym = new Map<string, StockBubble[]>();
    const counts: Record<string, { id: string; label: string; count: number }> = {};
    for (const s of stocks) {
      const b = computeStockBubbles(s);
      bySym.set(s.symbol, b);
      for (const item of b) {
        if (!counts[item.id]) {
          counts[item.id] = { id: item.id, label: item.filterLabel, count: 0 };
        }
        counts[item.id].count += 1;
      }
    }
    const opts = Object.values(counts).sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
    return { bubblesBySymbol: bySym, bubbleOptions: opts };
  }, [stocks]);

  const activeExtraCount = useMemo(() => {
    if (!presetExtra) return 0;
    let c = 0;
    if (presetExtra.asymmetryMin !== undefined) c++;
    if (presetExtra.scoreDeltaMin !== undefined) c++;
    if (presetExtra.debtToFcfMax !== undefined) c++;
    if (presetExtra.modelUpsideMax !== undefined) c++;
    if (presetExtra.hasForm4Only) c++;
    if (presetExtra.elevatedCycleOnly) c++;
    if (presetExtra.stabilizedBargainOnly) c++;
    if (presetExtra.capitulationWashoutOnly) c++;
    return c;
  }, [presetExtra]);

  const activeFilterCount = useMemo(
    () =>
      Object.values(rangeFilters).filter((v) => v.trim() !== "").length +
      (earningsWithin14d ? 1 : 0) +
      (excludeHighCycleRisk ? 1 : 0) +
      (hideFallingKnives ? 1 : 0) +
      (hideOwned ? 1 : 0) +
      (prebuyOnly ? 1 : 0) +
      activeExtraCount +
      (alphaFilter ? 1 : 0) +
      (bubbleFilter ? 1 : 0) +
      (aiMemoFilter !== "all" ? 1 : 0),
    [rangeFilters, earningsWithin14d, excludeHighCycleRisk, hideFallingKnives, hideOwned, prebuyOnly, activeExtraCount, alphaFilter, bubbleFilter, aiMemoFilter]
  );

  const hasAnyResettableFilter =
    activeFilterCount > 0 ||
    tierFilter !== "ALL" ||
    sectorFilter !== "ALL" ||
    search.trim() !== "" ||
    universeFilter !== "all_equities";

  const updateRange = (patch: Partial<RangeFilters>) => {
    setActivePreset(null);
    setRangeFilters((f) => ({ ...f, ...patch }));
  };

  const clearPresetExtraKey = (key: keyof PresetExtra) => {
    setActivePreset(null);
    setPresetExtra((prev) => {
      if (!prev) return null;
      const next = { ...prev };
      delete next[key];
      const hasAny =
        next.asymmetryMin !== undefined ||
        next.scoreDeltaMin !== undefined ||
        next.debtToFcfMax !== undefined ||
        next.modelUpsideMax !== undefined ||
        Boolean(next.hasForm4Only) ||
        Boolean(next.elevatedCycleOnly) ||
        Boolean(next.stabilizedBargainOnly) ||
        Boolean(next.capitulationWashoutOnly);
      return hasAny ? next : null;
    });
  };

  const activeScreenRules = useMemo(() => {
    const rules: { id: string; label: string; onClear: () => void }[] = [];
    if (excludeHighCycleRisk) {
      rules.push({
        id: "excludeHighCycleRisk",
        label: "Cycle Risk ≠ High",
        onClear: () => {
          setActivePreset(null);
          setExcludeHighCycleRisk(false);
        },
      });
    }
    if (hideFallingKnives) {
      rules.push({
        id: "hideFallingKnives",
        label: "Hide Falling Knives",
        onClear: () => {
          setHideFallingKnives(false);
        },
      });
    }
    if (hideOwned) {
      rules.push({
        id: "hideOwned",
        label: "Hide Owned",
        onClear: () => {
          setHideOwned(false);
        },
      });
    }
    if (earningsWithin14d) {
      rules.push({
        id: "earningsWithin14d",
        label: "Earnings ≤ 14d",
        onClear: () => {
          setActivePreset(null);
          setEarningsWithin14d(false);
        },
      });
    }
    if (alphaFilter) {
      const alphaLabels: Record<"rs_leader" | "vol_accum" | "bb_squeeze", string> = {
        rs_leader: "RS vs SPY ≥ +5% (3M)",
        vol_accum: "Rel Vol ≥ 1.5x (Up Day)",
        bb_squeeze: "BB Squeeze Coil",
      };
      rules.push({
        id: `alpha_${alphaFilter}`,
        label: alphaLabels[alphaFilter],
        onClear: () => {
          setActivePreset(null);
          setAlphaFilter(null);
        },
      });
    }
    if (presetExtra?.asymmetryMin !== undefined) {
      rules.push({
        id: "asymmetryMin",
        label: `Asymmetry R:R ≥ ${presetExtra.asymmetryMin}x`,
        onClear: () => clearPresetExtraKey("asymmetryMin"),
      });
    }
    if (presetExtra?.scoreDeltaMin !== undefined) {
      rules.push({
        id: "scoreDeltaMin",
        label: `7D Score Δ ≥ +${presetExtra.scoreDeltaMin}`,
        onClear: () => clearPresetExtraKey("scoreDeltaMin"),
      });
    }
    if (presetExtra?.debtToFcfMax !== undefined) {
      rules.push({
        id: "debtToFcfMax",
        label: `Debt/FCF ≤ ${presetExtra.debtToFcfMax}x`,
        onClear: () => clearPresetExtraKey("debtToFcfMax"),
      });
    }
    if (presetExtra?.modelUpsideMax !== undefined) {
      rules.push({
        id: "modelUpsideMax",
        label: `Model Upside ≤ ${presetExtra.modelUpsideMax}%`,
        onClear: () => clearPresetExtraKey("modelUpsideMax"),
      });
    }
    if (presetExtra?.hasForm4Only) {
      rules.push({
        id: "hasForm4Only",
        label: "Recent Form 4 Activity",
        onClear: () => clearPresetExtraKey("hasForm4Only"),
      });
    }
    if (presetExtra?.elevatedCycleOnly) {
      rules.push({
        id: "elevatedCycleOnly",
        label: "Cycle Risk: Elevated / High",
        onClear: () => clearPresetExtraKey("elevatedCycleOnly"),
      });
    }
    if (presetExtra?.stabilizedBargainOnly) {
      rules.push({
        id: "stabilizedBargainOnly",
        label: "Stabilized Bargain ≥ 45",
        onClear: () => clearPresetExtraKey("stabilizedBargainOnly"),
      });
    }
    if (presetExtra?.capitulationWashoutOnly) {
      rules.push({
        id: "capitulationWashoutOnly",
        label: "Capitulation / Washout ≥ 35",
        onClear: () => clearPresetExtraKey("capitulationWashoutOnly"),
      });
    }
    return rules;
  }, [excludeHighCycleRisk, hideFallingKnives, hideOwned, earningsWithin14d, alphaFilter, presetExtra]);

  const applyStrategyPreset = (id: string) => {
    if (activePreset === id) {
      setActivePreset(null);
      setRangeFilters(EMPTY_RANGE_FILTERS);
      setEarningsWithin14d(false);
      setExcludeHighCycleRisk(false);
      setAlphaFilter(null);
      setPresetExtra(null);
      return;
    }
    const preset = STRATEGY_PRESETS.find((p) => p.id === id);
    if (!preset) return;
    setActivePreset(id);
    setRangeFilters({ ...EMPTY_RANGE_FILTERS, ...preset.ranges });
    setEarningsWithin14d(Boolean(preset.earnings14d));
    setExcludeHighCycleRisk(Boolean(preset.excludeHighCycleRisk));
    setAlphaFilter(preset.alphaFilter ?? null);
    const hasExtra =
      preset.asymmetryMin !== undefined ||
      preset.scoreDeltaMin !== undefined ||
      preset.debtToFcfMax !== undefined ||
      preset.modelUpsideMax !== undefined ||
      preset.hasForm4Only ||
      preset.elevatedCycleOnly ||
      preset.stabilizedBargainOnly ||
      preset.capitulationWashoutOnly;
    setPresetExtra(
      hasExtra
        ? {
            asymmetryMin: preset.asymmetryMin,
            scoreDeltaMin: preset.scoreDeltaMin,
            debtToFcfMax: preset.debtToFcfMax,
            modelUpsideMax: preset.modelUpsideMax,
            hasForm4Only: preset.hasForm4Only,
            elevatedCycleOnly: preset.elevatedCycleOnly,
            stabilizedBargainOnly: preset.stabilizedBargainOnly,
            capitulationWashoutOnly: preset.capitulationWashoutOnly,
          }
        : null
    );
  };

  useEffect(() => {
    api.getHydrateStatus().then(setHydration).catch(() => {});
    api.getCyclePtUpgradeStatus().then(setPtUpgrade).catch(() => {});
  }, []);

  useEffect(() => {
    if (!showDataTools) return;
    const onDown = (e: MouseEvent) => {
      if (dataToolsRef.current && !dataToolsRef.current.contains(e.target as Node)) {
        setShowDataTools(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowDataTools(false);
    };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [showDataTools]);

  useEffect(() => {
    api.getUniversePacks().then(setPacks).catch(() => {});
  }, [stocks.length]);

  const handleSelectOrSeedPack = async (pack: UniversePackInfo) => {
    if (seedingPackId) return;
    if (pack.seeded_count > 0 || pack.id === "sp500") {
      setUniverseFilter((prev) => (prev === pack.id ? "all_equities" : pack.id));
      return;
    }
    setSeedingPackId(pack.id);
    setActionError(null);
    try {
      const res = await api.seedUniversePack(pack.id);
      setPacks(res.packs);
      setUniverseFilter(pack.id);
      await onRefreshWatchlist();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : `Failed to load ${pack.label}`);
    } finally {
      setSeedingPackId(null);
    }
  };

  useEffect(() => {
    if (!hydration?.running) return;
    const timer = setInterval(async () => {
      try {
        const st = await api.getHydrateStatus();
        setHydration(st);
        pollCountRef.current += 1;
        if (!st.running || pollCountRef.current % 3 === 0) {
          await onRefreshWatchlist();
        }
      } catch {
        // ignore transient poll error
      }
    }, 2500);
    return () => clearInterval(timer);
  }, [hydration?.running, onRefreshWatchlist]);

  const handleHydrate = async () => {
    setActionError(null);
    try {
      const onlyMissing = (hydration?.missing_count ?? 1) > 0;
      const st = await api.startHydrateFundamentals(onlyMissing);
      setHydration(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to start fundamentals hydration");
    }
  };

  useEffect(() => {
    if (!ptUpgrade?.running) return;
    const timer = setInterval(async () => {
      try {
        const st = await api.getCyclePtUpgradeStatus();
        setPtUpgrade(st);
        ptPollCountRef.current += 1;
        if (!st.running || ptPollCountRef.current % 3 === 0) {
          await onRefreshWatchlist();
        }
      } catch {
        // ignore transient poll error
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [ptUpgrade?.running, onRefreshWatchlist]);

  const sectors = useMemo(() => {
    const set = new Set<string>();
    for (const s of stocks) {
      const norm = canonicalSector(s.sector);
      if (norm) set.add(norm);
    }
    return Array.from(set).sort();
  }, [stocks]);

  const universeStocks = useMemo(() => {
    if (universeFilter === "all") return stocks;
    if (universeFilter === "all_equities") {
      return stocks.filter((s) => (s.universe_pack ?? "sp500") !== "etfs");
    }
    if (universeFilter === "sp500") {
      return stocks.filter((s) => (s.universe_pack ?? "sp500") === "sp500");
    }
    return stocks.filter((s) => s.universe_pack === universeFilter);
  }, [stocks, universeFilter]);

  const counts = useMemo(() => {
    let strongBuy = 0;
    let buy = 0;
    let hold = 0;
    let caution = 0;
    for (const s of universeStocks) {
      if (s.signal_tier === "Strong Buy") strongBuy++;
      else if (s.signal_tier === "Buy") buy++;
      else if (s.signal_tier === "Hold / Watch") hold++;
      else if (s.signal_tier === "Caution") caution++;
    }
    return { total: universeStocks.length, strongBuy, buy, hold, caution };
  }, [universeStocks]);

  const upgrades7d = useMemo(
    () =>
      stocks
        .filter((s) => (s.score_delta_7d ?? 0) >= 2.0)
        .sort((a, b) => (b.score_delta_7d ?? 0) - (a.score_delta_7d ?? 0))
        .slice(0, 6),
    [stocks]
  );

  const upcomingEarnings14d = useMemo(() => {
    const owned = ownedSymbols ?? new Set<string>();
    const list: { stock: StockSummary; days: number; owned: boolean }[] = [];
    for (const s of stocks) {
      if (!s.next_earnings_date) continue;
      const d = daysUntil(s.next_earnings_date);
      if (d !== null && d >= 0 && d <= 14) {
        list.push({ stock: s, days: d, owned: owned.has(s.symbol) });
      }
    }
    list.sort((a, b) => {
      if (a.owned !== b.owned) return a.owned ? -1 : 1;
      if (a.days !== b.days) return a.days - b.days;
      return (b.stock.composite_score ?? 0) - (a.stock.composite_score ?? 0);
    });
    return { total: list.length, items: list.slice(0, 8) };
  }, [stocks, ownedSymbols]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const mcapMin = parseNum(rangeFilters.mcapMin);
    const mcapMax = parseNum(rangeFilters.mcapMax);
    const pegMin = parseNum(rangeFilters.pegMin);
    const pegMax = parseNum(rangeFilters.pegMax);
    const peMin = parseNum(rangeFilters.peMin);
    const peMax = parseNum(rangeFilters.peMax);
    const scoreMin = parseNum(rangeFilters.scoreMin);
    const scoreMax = parseNum(rangeFilters.scoreMax);
    const modelUpsideMin = parseNum(rangeFilters.modelUpsideMin);
    const epsGrMin = parseNum(rangeFilters.epsGrMin);
    const rsiMin = parseNum(rangeFilters.rsiMin);
    const rsiMax = parseNum(rangeFilters.rsiMax);
    const yieldMin = parseNum(rangeFilters.yieldMin);

    const list = universeStocks.filter((s) => {
      if (tierFilter !== "ALL" && s.signal_tier !== tierFilter) return false;
      if (sectorFilter !== "ALL" && canonicalSector(s.sector) !== sectorFilter) return false;
      if (q) {
        const hay = `${s.symbol} ${s.name ?? ""} ${s.sector ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }

      if (mcapMin !== null && (s.market_cap == null || s.market_cap < mcapMin * 1e9)) return false;
      if (mcapMax !== null && (s.market_cap == null || s.market_cap > mcapMax * 1e9)) return false;
      if (pegMin !== null && (s.peg_fwd == null || s.peg_fwd < pegMin)) return false;
      if (pegMax !== null && (s.peg_fwd == null || s.peg_fwd > pegMax)) return false;
      if (peMin !== null && (s.pe_fwd == null || s.pe_fwd < peMin)) return false;
      if (peMax !== null && (s.pe_fwd == null || s.pe_fwd > peMax)) return false;
      if (scoreMin !== null && (s.composite_score == null || s.composite_score < scoreMin)) return false;
      if (scoreMax !== null && (s.composite_score == null || s.composite_score > scoreMax)) return false;
      if (modelUpsideMin !== null && (s.model_upside_pct == null || s.model_upside_pct * 100 < modelUpsideMin)) return false;
      if (excludeHighCycleRisk && s.cycle_risk_level === "High") return false;
      if (presetExtra?.asymmetryMin !== undefined && (s.model_asymmetry_rr == null || s.model_asymmetry_rr < presetExtra.asymmetryMin)) return false;
      if (presetExtra?.scoreDeltaMin !== undefined && (s.score_delta_7d == null || s.score_delta_7d < presetExtra.scoreDeltaMin)) return false;
      if (presetExtra?.debtToFcfMax !== undefined && (s.debt_to_fcf == null || s.debt_to_fcf < 0 || s.debt_to_fcf > presetExtra.debtToFcfMax)) return false;
      if (presetExtra?.modelUpsideMax !== undefined && (s.model_upside_pct == null || s.model_upside_pct * 100 > presetExtra.modelUpsideMax)) return false;
      if (presetExtra?.hasForm4Only && !s.has_recent_form4) return false;
      if (presetExtra?.elevatedCycleOnly && s.cycle_risk_level !== "Elevated" && s.cycle_risk_level !== "High") return false;
      if (
        presetExtra?.stabilizedBargainOnly &&
        ((s.bargain_score ?? 0) < 45 || s.knife_status !== "stabilized")
      ) {
        return false;
      }
      if (presetExtra?.capitulationWashoutOnly) {
        const trig = s.tactical_triggers ?? [];
        const hasWashout = trig.some(
          (k) =>
            k === "quality_washout" ||
            k === "capitulation_reversal" ||
            k === "sma200_floor" ||
            k === "model_bear_floor"
        );
        if ((s.bargain_score ?? 0) < 35 || !hasWashout) return false;
      }
      if (hideFallingKnives && s.knife_status === "falling_knife") return false;
      if (hideOwned && ownedSymbols?.has(s.symbol)) return false;
      if (epsGrMin !== null && (s.eps_growth_fwd == null || s.eps_growth_fwd * 100 < epsGrMin)) return false;
      if (rsiMin !== null && (s.rsi_14 == null || s.rsi_14 < rsiMin)) return false;
      if (rsiMax !== null && (s.rsi_14 == null || s.rsi_14 > rsiMax)) return false;
      if (yieldMin !== null && (s.yield_fwd == null || s.yield_fwd * 100 < yieldMin)) return false;
      if (earningsWithin14d) {
        const d = daysUntil(s.next_earnings_date);
        if (d === null || d < 0 || d > 14) return false;
      }
      if (prebuyOnly && !prebuyMap?.[s.symbol]) {
        return false;
      }
      if (alphaFilter === "rs_leader" && (s.rs_vs_spy_3m == null || s.rs_vs_spy_3m < 0.05)) {
        return false;
      }
      if (
        alphaFilter === "vol_accum" &&
        (s.rel_volume == null || s.rel_volume < 1.5 || (s.change_pct ?? 0) < 0)
      ) {
        return false;
      }
      if (alphaFilter === "bb_squeeze" && s.bb_squeeze !== 1) {
        return false;
      }
      if (bubbleFilter) {
        const symBubbles = bubblesBySymbol.get(s.symbol) ?? [];
        if (!symBubbles.some((b) => b.id === bubbleFilter)) return false;
      }
      if (aiMemoFilter === "has_memo" && !s.ai_verdict) {
        return false;
      }
      if (
        aiMemoFilter === "high_conviction" &&
        (!s.ai_verdict || (s.ai_conviction || "").toLowerCase() !== "high")
      ) {
        return false;
      }

      return true;
    });

    list.sort((a, b) => {
      if (sortKey === "symbol") {
        return sortAsc ? a.symbol.localeCompare(b.symbol) : b.symbol.localeCompare(a.symbol);
      }
      const va = (a[sortKey] as number | null | undefined) ?? -Infinity;
      const vb = (b[sortKey] as number | null | undefined) ?? -Infinity;
      return sortAsc ? va - vb : vb - va;
    });
    return list;
  }, [universeStocks, search, tierFilter, sectorFilter, rangeFilters, earningsWithin14d, excludeHighCycleRisk, hideFallingKnives, hideOwned, ownedSymbols, presetExtra, prebuyOnly, prebuyMap, alphaFilter, bubbleFilter, aiMemoFilter, bubblesBySymbol, sortKey, sortAsc]);

  useEffect(() => {
    setPage(1);
  }, [universeFilter, search, tierFilter, sectorFilter, rangeFilters, earningsWithin14d, excludeHighCycleRisk, hideFallingKnives, hideOwned, presetExtra, prebuyOnly, alphaFilter, bubbleFilter, aiMemoFilter, pageSize]);

  const allBaselineCandidates = useMemo(
    () => filtered.filter((s) => !s.cycle_risk_level).map((s) => s.symbol),
    [filtered]
  );

  const selectedUpgradeCandidates = useMemo(
    () =>
      ptBatchLimit > 0
        ? allBaselineCandidates.slice(0, ptBatchLimit)
        : allBaselineCandidates,
    [allBaselineCandidates, ptBatchLimit]
  );

  const staleCycleCandidates = useMemo(() => {
    const cutoffMs = Date.now() - 7 * 86400 * 1000;
    return filtered
      .filter((s) => {
        if (!s.cycle_risk_level) return false;
        if (!s.model_updated_at) return true;
        const parsed = Date.parse(s.model_updated_at);
        return Number.isNaN(parsed) || parsed < cutoffMs;
      })
      .map((s) => s.symbol);
  }, [filtered]);

  const selectedStaleCandidates = useMemo(
    () =>
      ptBatchLimit > 0
        ? staleCycleCandidates.slice(0, ptBatchLimit)
        : staleCycleCandidates,
    [staleCycleCandidates, ptBatchLimit]
  );

  const handleUpgradeCyclePts = async () => {
    if (selectedUpgradeCandidates.length === 0 || ptUpgrade?.running) return;
    setActionError(null);
    try {
      ptPollCountRef.current = 0;
      const st = await api.startCyclePtUpgrade(selectedUpgradeCandidates, null, false);
      setPtUpgrade(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to start Cycle PT upgrade");
    }
  };

  const handleRefreshStalePts = async () => {
    if (selectedStaleCandidates.length === 0 || ptUpgrade?.running) return;
    setActionError(null);
    try {
      ptPollCountRef.current = 0;
      const st = await api.startCyclePtUpgrade(selectedStaleCandidates, null, true, 7);
      setPtUpgrade(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to refresh stale PTs");
    }
  };

  const handleCancelCyclePts = async () => {
    setActionError(null);
    try {
      const st = await api.cancelCyclePtUpgrade();
      setPtUpgrade(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to stop Cycle PT upgrade");
    }
  };

  const totalPages = pageSize === 0 ? 1 : Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const paginated = useMemo(() => {
    if (pageSize === 0) return filtered;
    const start = (safePage - 1) * pageSize;
    return filtered.slice(start, start + pageSize);
  }, [filtered, pageSize, safePage]);

  const startIdx = filtered.length === 0 ? 0 : pageSize === 0 ? 1 : (safePage - 1) * pageSize + 1;
  const endIdx = pageSize === 0 ? filtered.length : Math.min(filtered.length, safePage * pageSize);

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortAsc(!sortAsc);
    } else {
      setSortKey(key);
      setSortAsc(key === "symbol");
    }
  };

  const SortIcon: React.FC<{ col: SortKey }> = ({ col }) => {
    if (sortKey !== col) return <ArrowUpDown className="w-3 h-3 opacity-40" />;
    return sortAsc ? <ArrowUp className="w-3 h-3 text-cyan-400" /> : <ArrowDown className="w-3 h-3 text-cyan-400" />;
  };

  const dataJobRunning = Boolean(hydration?.running || ptUpgrade?.running);
  const dataAttentionCount =
    (hydration?.missing_count ?? 0) > 0 || staleCycleCandidates.length > 0 ? 1 : 0;

  return (
    <div className="space-y-3">
      {/* Compact Signal Ribbon: 7D Upgrades + Upcoming 14D Earnings */}
      {(upgrades7d.length > 0 || upcomingEarnings14d.total > 0) && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3.5 py-2 space-y-1.5 text-[11px]">
          {upgrades7d.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-emerald-400 mr-1 shrink-0">
                <TrendingUp className="w-3 h-3" />
                7D Upgrades:
              </span>
              {upgrades7d.map((s) => (
                <button
                  key={s.symbol}
                  type="button"
                  onClick={() => onSelectStock(s.symbol)}
                  title={s.name ?? s.symbol}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-emerald-500/30 transition"
                >
                  <span className="font-bold text-slate-100">{s.symbol}</span>
                  <span className="text-emerald-400 font-semibold tabular-nums">
                    +{(s.score_delta_7d ?? 0).toFixed(1)}
                  </span>
                </button>
              ))}
            </div>
          )}
          {upcomingEarnings14d.total > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-amber-300 mr-1 shrink-0">
                  <Calendar className="w-3 h-3" />
                  Earnings 14D ({upcomingEarnings14d.total}):
                </span>
                {upcomingEarnings14d.items.map(({ stock: s, days, owned }) => (
                  <button
                    key={s.symbol}
                    type="button"
                    onClick={() => onSelectStock(s.symbol)}
                    title={`${s.name ?? s.symbol}${owned ? " (Owned)" : ""}`}
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border transition ${
                      owned ? "border-cyan-500/45" : "border-amber-500/25"
                    }`}
                  >
                    <span className={`font-bold ${owned ? "text-cyan-300" : "text-slate-100"}`}>
                      {s.symbol}
                    </span>
                    <span className="text-amber-300 font-semibold tabular-nums">
                      {days === 0 ? "Today" : `${days}d`}
                    </span>
                  </button>
                ))}
              </div>
              <button
                type="button"
                onClick={() => {
                  setEarningsWithin14d((v) => !v);
                  setPage(1);
                }}
                className={`px-2 py-0.5 rounded border text-[10px] font-semibold transition shrink-0 ${
                  earningsWithin14d
                    ? "bg-amber-500/20 border-amber-400/50 text-amber-200"
                    : "bg-slate-900 border-slate-700 text-slate-300 hover:text-slate-100"
                }`}
              >
                {earningsWithin14d ? "Showing 14D ✓" : "Filter Table"}
              </button>
            </div>
          )}
        </div>
      )}

      {/* Row 1: Search, Quick Filters, Compare & Data Tools Popover */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter ticker or company..."
              className="w-52 sm:w-56 pl-8 pr-2.5 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>

          <select
            value={sectorFilter}
            onChange={(e) => setSectorFilter(e.target.value)}
            className="px-2.5 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-200 focus:outline-none focus:border-cyan-500"
          >
            <option value="ALL">All Sectors ({sectors.length})</option>
            {sectors.map((sec) => (
              <option key={sec} value={sec}>
                {sec}
              </option>
            ))}
          </select>

          <select
            value={bubbleFilter ?? "ALL"}
            onChange={(e) => setBubbleFilter(e.target.value === "ALL" ? null : e.target.value)}
            className={`px-2.5 py-1.5 text-xs rounded-lg border focus:outline-none focus:border-cyan-500 ${
              bubbleFilter
                ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200 font-medium"
                : "bg-slate-900 border-slate-700 text-slate-200"
            }`}
            title="Filter watchlist by active signal bubble"
          >
            <option value="ALL">All Signals ({bubbleOptions.length})</option>
            {bubbleOptions.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label} ({opt.count})
              </option>
            ))}
          </select>

          <select
            value={aiMemoFilter}
            onChange={(e) => setAiMemoFilter(e.target.value as "all" | "has_memo" | "high_conviction")}
            className={`px-2.5 py-1.5 text-xs rounded-lg border focus:outline-none focus:border-cyan-500 ${
              aiMemoFilter !== "all"
                ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200 font-medium"
                : "bg-slate-900 border-slate-700 text-slate-200"
            }`}
            title="Filter by cached AI Investment Memo"
          >
            <option value="all">AI Memo: All</option>
            <option value="has_memo">Has AI Memo</option>
            <option value="high_conviction">AI High Conviction</option>
          </select>

          <button
            type="button"
            onClick={() => setShowFilters((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
              showFilters || activeFilterCount > 0
                ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800"
            }`}
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            Filters{activeFilterCount > 0 ? ` (${activeFilterCount})` : ""}
          </button>

          {hasAnyResettableFilter && (
            <button
              type="button"
              onClick={() => {
                setRangeFilters(EMPTY_RANGE_FILTERS);
                setEarningsWithin14d(false);
                setExcludeHighCycleRisk(false);
                setHideFallingKnives(false);
                setHideOwned(false);
                setPrebuyOnly(false);
                setPresetExtra(null);
                setAlphaFilter(null);
                setBubbleFilter(null);
                setAiMemoFilter("all");
                setTierFilter("ALL");
                setSectorFilter("ALL");
                setSearch("");
                setUniverseFilter("all_equities");
                setActivePreset(null);
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-400 hover:text-slate-200"
              title="Reset all filters and search"
            >
              <RotateCcw className="w-3 h-3" />
              Reset
            </button>
          )}

          {onCompareSymbols && selectedCompare.length >= 2 && (
            <div className="inline-flex items-center rounded-lg border border-cyan-500/45 bg-cyan-500/15 overflow-hidden">
              <button
                type="button"
                onClick={() => onCompareSymbols(selectedCompare)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 hover:bg-cyan-500/25 text-cyan-200 text-xs font-semibold transition"
              >
                <GitCompare className="w-3.5 h-3.5" />
                Compare ({selectedCompare.length})
              </button>
              <button
                type="button"
                onClick={() => setSelectedCompare([])}
                className="px-1.5 py-1.5 border-l border-cyan-500/35 text-cyan-300 hover:text-white hover:bg-cyan-500/25"
                title="Clear selection"
              >
                <X className="w-3 h-3" />
              </button>
            </div>
          )}
        </div>

        {/* Data Tools Popover */}
        <div className="relative" ref={dataToolsRef}>
          <button
            type="button"
            onClick={() => setShowDataTools((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
              dataJobRunning
                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                : showDataTools
                ? "bg-slate-800 border-slate-600 text-slate-100"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
            }`}
            title="Hydrate Yahoo fundamentals or batch-upgrade Cycle-Adjusted Price Targets"
          >
            {dataJobRunning ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin text-emerald-300" />
            ) : (
              <Database className="w-3.5 h-3.5 text-slate-400" />
            )}
            <span>
              {hydration?.running
                ? `Hydrating ${hydration.completed}/${hydration.total}`
                : ptUpgrade?.running
                ? `PTs ${ptUpgrade.completed}/${ptUpgrade.total}`
                : "Data Tools"}
            </span>
            {!dataJobRunning && dataAttentionCount > 0 && (
              <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
            )}
            <ChevronDown className="w-3 h-3 text-slate-400" />
          </button>

          {showDataTools && (
            <div className="absolute right-0 mt-1.5 z-40 w-72 rounded-xl bg-[#0b1120] border border-slate-700 shadow-2xl p-3 space-y-2.5 text-xs">
              <div className="flex items-center justify-between text-[11px] text-slate-400">
                <span className="font-semibold text-slate-200 uppercase tracking-wider text-[10px]">
                  Watchlist Data Jobs
                </span>
                <span className="tabular-nums">
                  {filtered.length} filtered
                </span>
              </div>

              <button
                type="button"
                onClick={() => {
                  void handleHydrate();
                  setShowDataTools(false);
                }}
                disabled={Boolean(hydration?.running)}
                className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-300 font-medium disabled:opacity-50 transition"
              >
                <Database className="w-3.5 h-3.5" />
                {hydration?.running
                  ? `Hydrating ${hydration.completed}/${hydration.total}...`
                  : (hydration?.missing_count ?? 0) > 0
                  ? `Hydrate Fundamentals (${hydration?.missing_count} missing)`
                  : "Re-hydrate Fundamentals"}
              </button>

              {(allBaselineCandidates.length > 0 || staleCycleCandidates.length > 0 || ptUpgrade?.running) && (
                <div className="pt-2 border-t border-slate-800 space-y-2">
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>Batch Size</span>
                    <select
                      aria-label="Cycle PT batch size"
                      value={ptBatchLimit}
                      disabled={Boolean(ptUpgrade?.running)}
                      onChange={(e) => setPtBatchLimit(Number(e.target.value))}
                      className="bg-slate-950 border border-slate-700 rounded px-2 py-0.5 text-[11px] text-indigo-200 focus:outline-none disabled:opacity-50"
                    >
                      <option value={25}>25</option>
                      <option value={50}>50</option>
                      <option value={100}>100</option>
                      <option value={250}>250</option>
                      <option value={0}>
                        All ({Math.max(allBaselineCandidates.length, staleCycleCandidates.length)})
                      </option>
                    </select>
                  </div>

                  {(allBaselineCandidates.length > 0 || ptUpgrade?.running) && (
                    <button
                      type="button"
                      onClick={() => {
                        void handleUpgradeCyclePts();
                        setShowDataTools(false);
                      }}
                      disabled={Boolean(ptUpgrade?.running) || selectedUpgradeCandidates.length === 0}
                      className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/35 text-indigo-200 font-medium disabled:opacity-50 transition"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${ptUpgrade?.running ? "animate-spin" : ""}`} />
                      {ptUpgrade?.running
                        ? `Upgrading PTs ${ptUpgrade.completed}/${ptUpgrade.total}...`
                        : `Upgrade Cycle PTs (${selectedUpgradeCandidates.length})`}
                    </button>
                  )}

                  {staleCycleCandidates.length > 0 && !ptUpgrade?.running && (
                    <button
                      type="button"
                      onClick={() => {
                        void handleRefreshStalePts();
                        setShowDataTools(false);
                      }}
                      className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-200 font-medium transition"
                    >
                      <RefreshCw className="w-3.5 h-3.5" />
                      Refresh Stale PTs ({selectedStaleCandidates.length})
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Row 2: Tier Filter Pills (with KPI counts) + Decision Toggles */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: "ALL", label: "All", count: counts.total, activeCls: "bg-cyan-500/20 border-cyan-500/50 text-cyan-200" },
            { id: "Strong Buy", label: "Strong Buy", count: counts.strongBuy, activeCls: "bg-emerald-500/20 border-emerald-500/50 text-emerald-200", numCls: "text-emerald-400" },
            { id: "Buy", label: "Buy", count: counts.buy, activeCls: "bg-cyan-500/20 border-cyan-500/50 text-cyan-200", numCls: "text-cyan-400" },
            { id: "Hold / Watch", label: "Hold", count: counts.hold, activeCls: "bg-amber-500/20 border-amber-500/50 text-amber-200", numCls: "text-amber-300" },
            { id: "Caution", label: "Caution", count: counts.caution, activeCls: "bg-rose-500/20 border-rose-500/50 text-rose-200", numCls: "text-rose-400" },
          ].map((t) => {
            const active = tierFilter === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setTierFilter(active && t.id !== "ALL" ? "ALL" : t.id)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border font-semibold transition ${
                  active
                    ? t.activeCls
                    : "bg-slate-900/80 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700"
                }`}
              >
                <span>{t.label}</span>
                <span className={`px-1 rounded bg-slate-950/75 text-[10px] tabular-nums ${!active && t.numCls ? t.numCls : ""}`}>
                  {t.count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setHideFallingKnives((v) => !v)}
            className={`px-2.5 py-1 rounded-lg border font-semibold transition ${
              hideFallingKnives
                ? "bg-rose-500/15 border-rose-500/45 text-rose-200"
                : "bg-slate-900 border-slate-800 text-slate-400 hover:text-rose-200"
            }`}
            title="Exclude stocks currently classified as Falling Knife (below 20/50-DMA with soft momentum)"
          >
            Hide Falling Knives
          </button>
          {(ownedSymbols?.size ?? 0) > 0 && (
            <button
              type="button"
              onClick={() => setHideOwned((v) => !v)}
              className={`px-2.5 py-1 rounded-lg border font-semibold transition ${
                hideOwned
                  ? "bg-emerald-500/15 border-emerald-500/45 text-emerald-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-emerald-200"
              }`}
              title="Hide positions you already hold in Portfolio"
            >
              Hide Owned
            </button>
          )}
          {onStagePreBuy && (
            <button
              type="button"
              onClick={() => setPrebuyOnly((v) => !v)}
              className={`px-2.5 py-1 rounded-lg border font-semibold transition ${
                prebuyOnly
                  ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-cyan-300"
              }`}
              title="Filter Screening Room to stocks staged in Antechamber"
            >
              Pre-Buy Only ({Object.keys(prebuyMap ?? {}).length})
            </button>
          )}
        </div>
      </div>

      {/* Universe Packs Bar */}
      {packs.length > 0 && (
        <div className="flex flex-wrap items-center gap-1 text-xs">
          <span className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wider text-slate-500 mr-1">
            <Globe className="w-3 h-3" />
            Universe:
          </span>
          <button
            type="button"
            onClick={() => setUniverseFilter("all_equities")}
            className={`px-2 py-0.5 rounded-md border text-[11px] transition ${
              universeFilter === "all_equities"
                ? "bg-indigo-500/20 border-indigo-400/60 text-indigo-200 font-semibold"
                : "bg-slate-900/70 hover:bg-slate-800 border-slate-800 text-slate-300"
            }`}
            title="Show all equities (excludes ETFs)"
          >
            All Equities
          </button>
          {packs.map((pack) => {
            const isSeeded = pack.seeded_count > 0 || pack.id === "sp500";
            const isActive = universeFilter === pack.id;
            const isSeeding = seedingPackId === pack.id;
            return (
              <button
                key={pack.id}
                type="button"
                disabled={seedingPackId !== null}
                onClick={() => void handleSelectOrSeedPack(pack)}
                title={
                  isSeeded
                    ? `${pack.description} (Click to filter)`
                    : `Click to add ${pack.total_symbols} ${pack.label} tickers and fetch live quotes: ${pack.description}`
                }
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md border text-[11px] transition disabled:opacity-60 ${
                  isActive
                    ? "bg-indigo-500/25 border-indigo-400 text-indigo-100 font-semibold"
                    : isSeeded
                    ? "bg-slate-900/70 hover:bg-slate-800 border-slate-800 text-slate-300"
                    : "bg-slate-950/70 hover:bg-slate-800/80 border-dashed border-slate-700 text-cyan-300"
                }`}
              >
                {isSeeding ? (
                  <RefreshCw className="w-3 h-3 animate-spin" />
                ) : !isSeeded ? (
                  <Plus className="w-3 h-3" />
                ) : null}
                <span>
                  {pack.label} ({isSeeded ? pack.seeded_count : pack.total_symbols})
                </span>
              </button>
            );
          })}
        </div>
      )}

      {/* 1-Click Strategy Screen Presets */}
      <div className="flex flex-wrap items-center gap-1 text-xs">
        <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">
          Screens:
        </span>
        {STRATEGY_PRESETS.map((preset) => {
          const isActive = activePreset === preset.id;
          return (
            <button
              key={preset.id}
              type="button"
              onClick={() => applyStrategyPreset(preset.id)}
              title={preset.description}
              className={`px-2 py-0.5 rounded-md border text-[11px] transition ${
                isActive
                  ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-300 font-semibold"
                  : "bg-slate-900/70 hover:bg-slate-800 border-slate-800 text-slate-300"
              }`}
            >
              {preset.label}
            </button>
          );
        })}
      </div>

      {/* Advanced Range Filter Panel */}
      {showFilters && (
        <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-slate-200">Quantitative Range Filters</span>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-slate-500 mr-1">Mkt Cap Presets:</span>
              <button
                onClick={() => updateRange({ mcapMin: "1", mcapMax: "10" })}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-300"
              >
                $1–10B
              </button>
              <button
                onClick={() => updateRange({ mcapMin: "10", mcapMax: "100" })}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-300"
              >
                $10–100B
              </button>
              <button
                onClick={() => updateRange({ mcapMin: "100", mcapMax: "" })}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-300"
              >
                $100B+
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-8 gap-3 text-xs">
            <div className="space-y-1">
              <span className="text-[11px] text-slate-400 block">Market Cap ($B)</span>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="any"
                  placeholder="Min"
                  value={rangeFilters.mcapMin}
                  onChange={(e) => updateRange({ mcapMin: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
                <input
                  type="number"
                  step="any"
                  placeholder="Max"
                  value={rangeFilters.mcapMax}
                  onChange={(e) => updateRange({ mcapMax: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
              </div>
            </div>

            <div className="space-y-1">
              <span className="text-[11px] text-slate-400 block">PEG FWD</span>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.1"
                  placeholder="Min"
                  value={rangeFilters.pegMin}
                  onChange={(e) => updateRange({ pegMin: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
                <input
                  type="number"
                  step="0.1"
                  placeholder="Max"
                  value={rangeFilters.pegMax}
                  onChange={(e) => updateRange({ pegMax: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
              </div>
            </div>

            <div className="space-y-1">
              <span className="text-[11px] text-slate-400 block">P/E FWD</span>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="any"
                  placeholder="Min"
                  value={rangeFilters.peMin}
                  onChange={(e) => updateRange({ peMin: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
                <input
                  type="number"
                  step="any"
                  placeholder="Max"
                  value={rangeFilters.peMax}
                  onChange={(e) => updateRange({ peMax: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
              </div>
            </div>

            <div className="space-y-1">
              <span className="text-[11px] text-slate-400 block">Buy Score</span>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="1"
                  placeholder="Min"
                  value={rangeFilters.scoreMin}
                  onChange={(e) => updateRange({ scoreMin: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
                <input
                  type="number"
                  step="1"
                  placeholder="Max"
                  value={rangeFilters.scoreMax}
                  onChange={(e) => updateRange({ scoreMax: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
              </div>
            </div>

            <div className="space-y-1">
              <span className="text-[11px] text-slate-400 block">EPS Growth % (Min)</span>
              <input
                type="number"
                step="any"
                placeholder="e.g. 15"
                value={rangeFilters.epsGrMin}
                onChange={(e) => updateRange({ epsGrMin: e.target.value })}
                className="w-full px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
              />
            </div>

            <div className="space-y-1">
              <span className="text-[11px] text-slate-400 block">RSI (14)</span>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="1"
                  placeholder="Min"
                  value={rangeFilters.rsiMin}
                  onChange={(e) => updateRange({ rsiMin: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
                <input
                  type="number"
                  step="1"
                  placeholder="Max"
                  value={rangeFilters.rsiMax}
                  onChange={(e) => updateRange({ rsiMax: e.target.value })}
                  className="w-1/2 px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                />
              </div>
            </div>

            <div className="space-y-1">
              <span className="text-[11px] text-slate-400 block">Yield % (Min)</span>
              <input
                type="number"
                step="0.1"
                placeholder="e.g. 2.0"
                value={rangeFilters.yieldMin}
                onChange={(e) => updateRange({ yieldMin: e.target.value })}
                className="w-full px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
              />
            </div>

            <div className="space-y-1">
              <span className="text-[11px] text-slate-400 block">Model Upside % (Min)</span>
              <input
                type="number"
                step="1"
                placeholder="e.g. 10"
                value={rangeFilters.modelUpsideMin}
                onChange={(e) => updateRange({ modelUpsideMin: e.target.value })}
                className="w-full px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
              />
            </div>
          </div>

          {activeScreenRules.length > 0 && (
            <div className="pt-2 border-t border-slate-800/80 flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-[11px] text-slate-400 mr-1">Active Screen Rules:</span>
              {activeScreenRules.map((rule) => (
                <button
                  key={rule.id}
                  type="button"
                  onClick={rule.onClear}
                  title={`Remove "${rule.label}" rule`}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-200 text-[11px] transition"
                >
                  <span>{rule.label}</span>
                  <X className="w-3 h-3 opacity-80" />
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {actionError && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300 flex items-center justify-between gap-2">
          <span>{actionError}</span>
          <button type="button" onClick={() => setActionError(null)} className="text-rose-300 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Hydration Progress Banner */}
      {hydration?.running && (
        <div className="bg-slate-900/80 border border-emerald-500/30 rounded-xl p-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 font-medium text-emerald-300">
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
              <span>
                Hydrating Yahoo Finance fundamentals &amp; recalculating scores
                {hydration.current_symbol ? ` — ${hydration.current_symbol}` : ""}
              </span>
            </div>
            <div className="tabular-nums text-slate-300">
              {hydration.completed} / {hydration.total} (
              {hydration.total > 0 ? Math.round((hydration.completed / hydration.total) * 100) : 0}%)
              <span className="text-slate-500 ml-2">
                {hydration.succeeded} ok · {hydration.failed} failed
              </span>
            </div>
          </div>
          <div className="h-2 bg-slate-800 rounded-full overflow-hidden">
            <div
              className="h-full bg-emerald-500 transition-all duration-300"
              style={{
                width: `${
                  hydration.total > 0 ? Math.min(100, (hydration.completed / hydration.total) * 100) : 0
                }%`,
              }}
            />
          </div>
        </div>
      )}

      {/* Cycle PT Upgrade Progress Banner */}
      {ptUpgrade?.running && (
        <div className="bg-slate-900/80 border border-indigo-500/35 rounded-xl p-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 font-medium text-indigo-300">
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
              <span>
                Upgrading Cycle-Adjusted PTs (SEC XBRL + Consensus Revisions)
                {ptUpgrade.current_symbol ? ` — ${ptUpgrade.current_symbol}` : ""}
              </span>
            </div>
            <div className="flex items-center gap-3 tabular-nums text-slate-300">
              <span>
                {ptUpgrade.completed} / {ptUpgrade.total} (
                {ptUpgrade.total > 0 ? Math.round((ptUpgrade.completed / ptUpgrade.total) * 100) : 0}%)
                <span className="text-slate-500 ml-2">
                  {ptUpgrade.succeeded} ok · {ptUpgrade.failed} failed
                </span>
              </span>
              <button
                type="button"
                onClick={handleCancelCyclePts}
                className="px-2 py-0.5 rounded bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/35 text-rose-300 text-[11px] font-medium"
              >
                Stop
              </button>
            </div>
          </div>
          <div className="h-2 bg-slate-800 rounded-full overflow-hidden">
            <div
              className="h-full bg-indigo-500 transition-all duration-300"
              style={{
                width: `${
                  ptUpgrade.total > 0 ? Math.min(100, (ptUpgrade.completed / ptUpgrade.total) * 100) : 0
                }%`,
              }}
            />
          </div>
        </div>
      )}

      {/* Compact 10-Column Screening Table */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-950/60 text-slate-400 uppercase text-[10px] tracking-wider">
                {onCompareSymbols && (
                  <th className="py-2 pl-2.5 pr-1 w-7 text-center" title="Select up to 4 stocks to compare">
                    Cmp
                  </th>
                )}
                <th className="py-2 px-2.5">
                  <div className="inline-flex items-center gap-2">
                    <button type="button" onClick={() => handleSort("symbol")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      Symbol <SortIcon col="symbol" />
                    </button>
                    <button type="button" onClick={() => handleSort("market_cap")} className="inline-flex items-center gap-0.5 text-slate-500 hover:text-slate-200">
                      Cap <SortIcon col="market_cap" />
                    </button>
                  </div>
                </th>
                <th className="py-2 px-2.5 text-right">
                  <div className="inline-flex items-center justify-end gap-1.5">
                    <button type="button" onClick={() => handleSort("price")} className="inline-flex items-center gap-0.5 hover:text-slate-200">
                      Price <SortIcon col="price" />
                    </button>
                    <button type="button" onClick={() => handleSort("change_pct")} className="inline-flex items-center gap-0.5 text-slate-500 hover:text-slate-200">
                      1D <SortIcon col="change_pct" />
                    </button>
                  </div>
                </th>
                <th className="py-2 px-2.5 text-right">
                  <div className="inline-flex items-center justify-end gap-1">
                    <button type="button" onClick={() => handleSort("composite_score")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      Quant &amp; AI <SortIcon col="composite_score" />
                    </button>
                    {onExplainMetric && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onExplainMetric({ metricKey: "composite_score", metricLabel: "Alpha Buy Score & 4 Pillars" });
                        }}
                        className="text-slate-600 hover:text-cyan-300 transition"
                        title="Explain Alpha Buy Score & 4-Pillar Scoring"
                        aria-label="Explain Alpha Buy Score"
                      >
                        <HelpCircle className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                </th>
                <th className="py-2 px-2.5 text-right cursor-pointer" onClick={() => handleSort("model_upside_pct")}>
                  <span className="inline-flex items-center justify-end gap-1">Model PT <SortIcon col="model_upside_pct" /></span>
                </th>
                <th
                  className="py-2 px-2.5 cursor-pointer"
                  onClick={() => handleSort("bargain_score")}
                  title="Bargain Radar Conviction Score & Anti-Knife Entry Guard"
                >
                  <span className="inline-flex items-center gap-1">
                    Entry / Guard
                    {onExplainMetric && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onExplainMetric({ metricKey: "bargain_score", metricLabel: "Bargain Radar & Entry Guard" });
                        }}
                        className="text-slate-600 hover:text-cyan-300 transition"
                        title="Explain Bargain Radar & Entry Guard"
                        aria-label="Explain Bargain Radar"
                      >
                        <HelpCircle className="w-3 h-3" />
                      </button>
                    )}
                    <SortIcon col="bargain_score" />
                  </span>
                </th>
                <th className="py-2 px-2.5 text-right">
                  <div className="inline-flex items-center justify-end gap-1.5">
                    <button type="button" onClick={() => handleSort("pe_fwd")} className="inline-flex items-center gap-0.5 hover:text-slate-200">
                      P/E <SortIcon col="pe_fwd" />
                    </button>
                    <button type="button" onClick={() => handleSort("peg_fwd")} className="inline-flex items-center gap-0.5 text-slate-500 hover:text-slate-200">
                      PEG <SortIcon col="peg_fwd" />
                    </button>
                    {onExplainMetric && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onExplainMetric({ metricKey: "peg_fwd", metricLabel: "Forward P/E & PEG Ratio" });
                        }}
                        className="text-slate-600 hover:text-cyan-300 transition"
                        title="Explain Forward P/E & PEG"
                        aria-label="Explain Valuation"
                      >
                        <HelpCircle className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                </th>
                <th className="py-2 px-2.5 text-right">
                  <div className="inline-flex items-center justify-end gap-1.5">
                    <button type="button" onClick={() => handleSort("eps_growth_fwd")} className="inline-flex items-center gap-0.5 hover:text-slate-200">
                      EPS <SortIcon col="eps_growth_fwd" />
                    </button>
                    <button type="button" onClick={() => handleSort("yield_fwd")} className="inline-flex items-center gap-0.5 text-slate-500 hover:text-slate-200">
                      Yld <SortIcon col="yield_fwd" />
                    </button>
                    {onExplainMetric && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onExplainMetric({ metricKey: "eps_growth_fwd", metricLabel: "Forward EPS Growth & Yield" });
                        }}
                        className="text-slate-600 hover:text-cyan-300 transition"
                        title="Explain EPS Growth & Yield"
                        aria-label="Explain Growth and Yield"
                      >
                        <HelpCircle className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                </th>
                <th className="py-2 px-2.5 text-right w-28">
                  <div className="inline-flex items-center justify-end gap-1">
                    <button type="button" onClick={() => handleSort("rsi_14")} className="inline-flex items-center gap-0.5 hover:text-slate-200">
                      Tech / 52W <SortIcon col="rsi_14" />
                    </button>
                    {onExplainMetric && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onExplainMetric({ metricKey: "rsi_14", metricLabel: "RSI (14-Day) & 52W Range" });
                        }}
                        className="text-slate-600 hover:text-cyan-300 transition"
                        title="Explain RSI-14"
                        aria-label="Explain RSI"
                      >
                        <HelpCircle className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                </th>
                <th className="py-2 px-3">Signals</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {paginated.map((s) => {
                const up = (s.change_pct ?? 0) >= 0;
                const ernDays = daysUntil(s.next_earnings_date);
                const showErn = ernDays !== null && ernDays >= 0 && ernDays <= 90;
                const wLow = s.week52_low;
                const wHigh = s.week52_high;
                const pos52 =
                  s.price && wLow !== null && wLow !== undefined && wHigh !== null && wHigh !== undefined && wHigh > wLow
                    ? Math.max(0, Math.min(100, ((s.price - wLow) / (wHigh - wLow)) * 100))
                    : null;
                const rowBubbles = bubblesBySymbol.get(s.symbol) ?? [];
                const visibleBubbles = rowBubbles.slice(0, 2);
                const hiddenBubbles = rowBubbles.slice(2);

                return (
                  <tr
                    key={s.symbol}
                    onClick={() => onSelectStock(s.symbol)}
                    className="hover:bg-slate-800/50 cursor-pointer transition"
                  >
                    {onCompareSymbols && (
                      <td
                        className="py-1.5 pl-2.5 pr-1 text-center"
                        onClick={(e) => {
                          e.stopPropagation();
                          toggleCompareSym(s.symbol);
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={selectedCompare.includes(s.symbol)}
                          onChange={() => {}}
                          aria-label={`Select ${s.symbol} to compare`}
                          className="accent-cyan-400 cursor-pointer"
                        />
                      </td>
                    )}

                    {/* 1. Symbol + inline OWNED/Pre-Buy/Ern badges + Name · Cap */}
                    <td className="py-1.5 px-2.5">
                      <div className="flex items-center gap-1 whitespace-nowrap">
                        <span className="font-bold text-slate-100">{s.symbol}</span>
                        {ownedSymbols?.has(s.symbol) && (
                          <span
                            title="Held in Portfolio"
                            className="px-1 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-[8.5px] font-bold tracking-wide"
                          >
                            OWNED
                          </span>
                        )}
                        {onStagePreBuy && onRemovePreBuy && (
                          <PreBuyPillButton
                            compact
                            symbol={s.symbol}
                            item={prebuyMap?.[s.symbol]}
                            onStage={onStagePreBuy}
                            onRemove={onRemovePreBuy}
                          />
                        )}
                        {showErn && (
                          <span
                            title={`Next earnings: ${s.next_earnings_date}`}
                            className={`px-1 py-0.5 rounded text-[8.5px] font-semibold tabular-nums border ${
                              ernDays <= 14
                                ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                                : "bg-slate-800 border-slate-700 text-slate-400"
                            }`}
                          >
                            E {ernDays}d
                          </span>
                        )}
                      </div>
                      <div className="text-[10px] text-slate-500 flex items-center gap-1 tabular-nums leading-tight mt-0.5">
                        <span className="truncate max-w-[110px]">
                          {s.name && s.name !== s.symbol ? s.name : s.sector || s.data_source}
                        </span>
                        {s.market_cap != null && (
                          <>
                            <span>·</span>
                            <span className="text-slate-400 whitespace-nowrap">
                              {fmtCompact(s.market_cap, true)}
                            </span>
                          </>
                        )}
                      </div>
                    </td>

                    {/* 2. Price / 1D */}
                    <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                      <div className="font-semibold text-slate-100 whitespace-nowrap">
                        {fmtPrice(s.price)}
                      </div>
                      <div
                        className={`text-[10px] font-medium ${
                          up ? "text-emerald-400" : "text-rose-400"
                        }`}
                      >
                        {fmtPct(s.change_pct, true)}
                      </div>
                    </td>

                    {/* 3. Quant & AI (Score + 7D delta + Tier + AiRatingBadge + V/G/H/T) */}
                    <td className="py-1.5 px-2.5 text-right leading-tight">
                      <div className="inline-flex flex-col items-end gap-0.5">
                        <div className="flex items-center gap-1 whitespace-nowrap">
                          <span className={`font-bold tabular-nums ${scoreTextColor(s.composite_score)}`}>
                            {s.composite_score?.toFixed(1) ?? "—"}
                          </span>
                          {s.score_delta_7d !== null &&
                            s.score_delta_7d !== undefined &&
                            Math.abs(s.score_delta_7d) >= 0.1 && (
                              <span
                                title="7D Buy Score Change"
                                className={`text-[9.5px] font-semibold tabular-nums ${
                                  s.score_delta_7d >= 0 ? "text-emerald-400" : "text-rose-400"
                                }`}
                              >
                                {s.score_delta_7d >= 0
                                  ? `+${s.score_delta_7d.toFixed(1)}`
                                  : s.score_delta_7d.toFixed(1)}
                              </span>
                            )}
                          {s.signal_tier && (
                            <span
                              title={s.signal_tier}
                              className={`px-1 py-0.5 rounded border text-[9px] font-semibold ${tierStyle(
                                s.signal_tier
                              )}`}
                            >
                              {shortTierLabel(s.signal_tier)}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5">
                          {s.ai_verdict && (
                            <AiRatingBadge
                              compact
                              verdict={s.ai_verdict}
                              conviction={s.ai_conviction}
                              generatedAt={s.ai_memo_at}
                            />
                          )}
                          <span
                            className="text-[9.5px] tabular-nums text-slate-400"
                            title="Pillars: Valuation / Growth / Health / Technical"
                          >
                            {Math.round(s.valuation_score ?? 50)}/{Math.round(s.growth_score ?? 50)}/
                            {Math.round(s.health_score ?? 50)}/{Math.round(s.technical_score ?? 50)}
                          </span>
                        </div>
                      </div>
                    </td>

                    {/* 4. Model PT */}
                    <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                      {s.model_base_target != null ? (
                        <div className="inline-flex flex-col items-end gap-0.5">
                          <div className="font-semibold text-slate-100 whitespace-nowrap flex items-center justify-end gap-1">
                            {s.model_pt_is_custom && (
                              <span
                                className="px-1 py-0.5 rounded text-[9px] font-semibold bg-indigo-500/20 border border-indigo-500/40 text-indigo-300"
                                title="Custom published PT"
                              >
                                Custom
                              </span>
                            )}
                            {fmtPrice(s.model_base_target)}
                          </div>
                          <div className="flex items-center gap-1 whitespace-nowrap">
                            {s.model_upside_pct != null && (
                              <span
                                className={`text-[10px] font-semibold ${
                                  s.model_upside_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                                }`}
                              >
                                {fmtPct(s.model_upside_pct, true)}
                              </span>
                            )}
                            <span
                              title={
                                s.cycle_risk_level
                                  ? `Cycle risk: ${s.cycle_risk_level}`
                                  : "Baseline 2-anchor estimate (Forward P/E + 5Y Fade DCF)"
                              }
                              className={`px-1 py-0.5 rounded text-[9px] font-semibold border ${
                                s.cycle_risk_level === "Low"
                                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                  : s.cycle_risk_level === "Moderate"
                                  ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                                  : s.cycle_risk_level === "Elevated"
                                  ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                                  : s.cycle_risk_level
                                  ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                  : "bg-slate-800 border-slate-700 text-slate-400"
                              }`}
                            >
                              {shortCycleLabel(s.cycle_risk_level)}
                            </span>
                          </div>
                        </div>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>

                    {/* 5. Entry / Guard */}
                    <td className="py-1.5 px-2.5 leading-tight">
                      {s.bargain_score != null && (s.bargain_score > 0 || s.knife_status === "falling_knife" || s.knife_status === "stretched_high") ? (
                        <div
                          className="flex flex-col items-start gap-0.5"
                          title={[s.tactical_top_trigger || s.knife_label, s.recommended_tranche_label].filter(Boolean).join(" · ")}
                        >
                          <div className="flex items-center gap-1 whitespace-nowrap">
                            {s.bargain_score > 0 && (
                              <span
                                className={`px-1 py-0.5 rounded border text-[9.5px] font-bold tabular-nums ${
                                  s.bargain_score >= 60
                                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                    : s.bargain_score >= 35
                                    ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                                    : "bg-slate-800 border-slate-700 text-slate-300"
                                }`}
                              >
                                {s.bargain_score}
                              </span>
                            )}
                            <span
                              className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${
                                s.knife_status === "stabilized"
                                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                  : s.knife_status === "falling_knife"
                                  ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                                  : s.knife_status === "stretched_high" || s.knife_status === "pullback_watch"
                                  ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                                  : "bg-slate-800 border-slate-700 text-slate-300"
                              }`}
                            >
                              {s.knife_status === "stabilized"
                                ? "Stabilized"
                                : s.knife_status === "falling_knife"
                                ? "Knife"
                                : s.knife_status === "stretched_high"
                                ? "Extended"
                                : s.knife_status === "pullback_watch"
                                ? "Pullback"
                                : "Trend"}
                            </span>
                          </div>
                          {s.tactical_top_trigger && (
                            <span className="text-[9.5px] text-slate-400 truncate max-w-[115px]">
                              {s.tactical_top_trigger}
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>

                    {/* 6. Valuation (P/E FWD + PEG) */}
                    <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                      <div className="text-slate-200 whitespace-nowrap">
                        {s.pe_fwd != null ? `${fmtNum(s.pe_fwd, 1, "x")} PE` : "—"}
                      </div>
                      <div
                        className={`text-[10px] whitespace-nowrap ${
                          s.peg_fwd != null && s.peg_fwd > 0 && s.peg_fwd <= 1.2
                            ? "text-emerald-400 font-medium"
                            : "text-slate-400"
                        }`}
                      >
                        {s.peg_fwd != null ? `${fmtNum(s.peg_fwd, 2)} PEG` : "—"}
                      </div>
                    </td>

                    {/* 7. Growth / Yld (EPS Gr + Yield) */}
                    <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                      <div
                        className={`whitespace-nowrap ${
                          (s.eps_growth_fwd ?? 0) >= 0.15 ? "text-emerald-400 font-medium" : "text-slate-200"
                        }`}
                      >
                        {s.eps_growth_fwd != null ? `${fmtPct(s.eps_growth_fwd)} EPS` : "—"}
                      </div>
                      <div className="text-[10px] text-slate-400 whitespace-nowrap">
                        {s.yield_fwd != null && s.yield_fwd > 0 ? `${fmtPct(s.yield_fwd)} Yld` : "—"}
                      </div>
                    </td>

                    {/* 8. Tech / 52W (RSI + 52W range dot bar) */}
                    <td
                      className="py-1.5 px-2.5 text-right tabular-nums leading-tight"
                      title={
                        wLow != null && wHigh != null
                          ? `52W Range: ${fmtPrice(wLow)} – ${fmtPrice(wHigh)}`
                          : undefined
                      }
                    >
                      <div className="flex items-center justify-end gap-1.5 text-[10.5px]">
                        <span
                          className={
                            s.rsi_14 !== null && s.rsi_14 !== undefined && s.rsi_14 <= 35
                              ? "text-emerald-400 font-semibold"
                              : s.rsi_14 !== null && s.rsi_14 !== undefined && s.rsi_14 >= 70
                              ? "text-rose-400 font-semibold"
                              : "text-slate-300"
                          }
                        >
                          RSI {fmtNum(s.rsi_14, 0)}
                        </span>
                        {pos52 !== null && (
                          <span className="text-[9.5px] text-slate-500">
                            {Math.round(pos52)}%
                          </span>
                        )}
                      </div>
                      {pos52 !== null ? (
                        <div className="mt-1 h-1.5 bg-slate-800 rounded-full relative">
                          <div
                            className="w-2 h-2 rounded-full bg-cyan-400 absolute top-1/2 -translate-y-1/2 -translate-x-1/2"
                            style={{ left: `${pos52}%` }}
                          />
                        </div>
                      ) : (
                        <div className="text-[10px] text-slate-600">—</div>
                      )}
                    </td>

                    {/* 9. Signals (up to 2 clickable bubbles + overflow badge) */}
                    <td className="py-1.5 px-3">
                      {rowBubbles.length > 0 ? (
                        <div className="flex flex-wrap items-center gap-1 max-w-[140px]">
                          {visibleBubbles.map((b) => {
                            const active = bubbleFilter === b.id;
                            return (
                              <button
                                key={b.id}
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setBubbleFilter(active ? null : b.id);
                                }}
                                title={`${b.title} (click to filter)`}
                                className={`px-1 py-0.5 rounded border text-[9px] font-semibold tabular-nums transition ${
                                  b.cls
                                } ${active ? "ring-1 ring-white/70" : "hover:brightness-125"}`}
                              >
                                {b.label}
                              </button>
                            );
                          })}
                          {hiddenBubbles.length > 0 && (
                            <span
                              title={hiddenBubbles.map((h) => `${h.label}: ${h.title}`).join(" | ")}
                              className="px-1 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-400 text-[9px] font-semibold tabular-nums"
                            >
                              +{hiddenBubbles.length}
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={onCompareSymbols ? 10 : 9} className="py-10 text-center text-slate-500">
                    No stocks match the current filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Footer */}
        <div className="px-4 py-3 border-t border-slate-800 bg-slate-950/40 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-400">
          <div className="tabular-nums">
            Showing <span className="font-semibold text-slate-200">{startIdx}–{endIdx}</span> of{" "}
            <span className="font-semibold text-slate-200">{filtered.length}</span> stocks
          </div>

          <div className="flex items-center gap-3">
            <label className="inline-flex items-center gap-1.5">
              <span>Rows:</span>
              <select
                value={pageSize}
                onChange={(e) => setPageSize(Number(e.target.value))}
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value={50}>50</option>
                <option value={100}>100</option>
                <option value={0}>All</option>
              </select>
            </label>

            {pageSize !== 0 && totalPages > 1 && (
              <div className="inline-flex items-center gap-1">
                <button
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  disabled={safePage <= 1}
                  className="p-1 rounded bg-slate-900 border border-slate-700 text-slate-300 hover:bg-slate-800 disabled:opacity-40"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <span className="px-2 tabular-nums">
                  Page {safePage} / {totalPages}
                </span>
                <button
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  disabled={safePage >= totalPages}
                  className="p-1 rounded bg-slate-900 border border-slate-700 text-slate-300 hover:bg-slate-800 disabled:opacity-40"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
