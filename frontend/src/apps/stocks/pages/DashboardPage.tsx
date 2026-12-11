import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Database, Filter, GitCompare, Globe, Plus, RefreshCw, RotateCcw, Search, SlidersHorizontal, X } from "lucide-react";
import { api } from "../api";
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
  scoreColor,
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

export const DashboardPage: React.FC<Props> = ({
  stocks,
  ownedSymbols,
  prebuyMap,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
  onCompareSymbols,
  onRefreshWatchlist,
}) => {
  const [search, setSearch] = useState("");
  const [tierFilter, setTierFilter] = useState<string>("ALL");
  const [sectorFilter, setSectorFilter] = useState<string>("ALL");
  const [showFilters, setShowFilters] = useState<boolean>(false);
  const [rangeFilters, setRangeFilters] = useState<RangeFilters>(EMPTY_RANGE_FILTERS);
  const [earningsWithin14d, setEarningsWithin14d] = useState<boolean>(false);
  const [excludeHighCycleRisk, setExcludeHighCycleRisk] = useState<boolean>(false);
  const [hideFallingKnives, setHideFallingKnives] = useState<boolean>(false);
  const [prebuyOnly, setPrebuyOnly] = useState<boolean>(false);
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
      (prebuyOnly ? 1 : 0) +
      activeExtraCount +
      (alphaFilter ? 1 : 0) +
      (bubbleFilter ? 1 : 0) +
      (aiMemoFilter !== "all" ? 1 : 0),
    [rangeFilters, earningsWithin14d, excludeHighCycleRisk, hideFallingKnives, prebuyOnly, activeExtraCount, alphaFilter, bubbleFilter, aiMemoFilter]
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
  }, [excludeHighCycleRisk, hideFallingKnives, earningsWithin14d, alphaFilter, presetExtra]);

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
    for (const s of universeStocks) {
      if (s.signal_tier === "Strong Buy") strongBuy++;
      else if (s.signal_tier === "Buy") buy++;
      else if (s.signal_tier === "Hold / Watch") hold++;
    }
    return { total: universeStocks.length, strongBuy, buy, hold };
  }, [universeStocks]);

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
  }, [universeStocks, search, tierFilter, sectorFilter, rangeFilters, earningsWithin14d, excludeHighCycleRisk, hideFallingKnives, presetExtra, prebuyOnly, prebuyMap, alphaFilter, bubbleFilter, aiMemoFilter, bubblesBySymbol, sortKey, sortAsc]);

  useEffect(() => {
    setPage(1);
  }, [universeFilter, search, tierFilter, sectorFilter, rangeFilters, earningsWithin14d, excludeHighCycleRisk, hideFallingKnives, presetExtra, prebuyOnly, alphaFilter, bubbleFilter, aiMemoFilter, pageSize]);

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

  return (
    <div className="space-y-5">
      {/* KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Tracked Watchlist</div>
          <div className="text-2xl font-bold tabular-nums text-slate-100 mt-1">{counts.total}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">Equities evaluated</div>
        </div>
        <button
          onClick={() => setTierFilter(tierFilter === "Strong Buy" ? "ALL" : "Strong Buy")}
          className="text-left bg-slate-900/70 hover:bg-slate-900 border border-emerald-500/30 rounded-xl p-4 transition"
        >
          <div className="text-xs text-emerald-300">Strong Buy (≥ 80)</div>
          <div className="text-2xl font-bold tabular-nums text-emerald-400 mt-1">{counts.strongBuy}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">Click to filter</div>
        </button>
        <button
          onClick={() => setTierFilter(tierFilter === "Buy" ? "ALL" : "Buy")}
          className="text-left bg-slate-900/70 hover:bg-slate-900 border border-cyan-500/30 rounded-xl p-4 transition"
        >
          <div className="text-xs text-cyan-300">Buy Signals (65–79)</div>
          <div className="text-2xl font-bold tabular-nums text-cyan-400 mt-1">{counts.buy}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">Click to filter</div>
        </button>
        <button
          onClick={() => setTierFilter(tierFilter === "Hold / Watch" ? "ALL" : "Hold / Watch")}
          className="text-left bg-slate-900/70 hover:bg-slate-900 border border-amber-500/30 rounded-xl p-4 transition"
        >
          <div className="text-xs text-amber-300">Hold / Watch (45–64)</div>
          <div className="text-2xl font-bold tabular-nums text-amber-400 mt-1">{counts.hold}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">Click to filter</div>
        </button>
      </div>

      {/* Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative">
            <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter watchlist by symbol or name..."
              className="w-64 pl-9 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>

          <select
            value={sectorFilter}
            onChange={(e) => setSectorFilter(e.target.value)}
            className="px-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-200 focus:outline-none focus:border-cyan-500"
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
            className={`px-3 py-1.5 text-xs rounded-lg border focus:outline-none focus:border-cyan-500 ${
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
            className={`px-3 py-1.5 text-xs rounded-lg border focus:outline-none focus:border-cyan-500 ${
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
            onClick={() => setShowFilters((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition ${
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
              onClick={() => {
                setRangeFilters(EMPTY_RANGE_FILTERS);
                setEarningsWithin14d(false);
                setExcludeHighCycleRisk(false);
                setHideFallingKnives(false);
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
                className="inline-flex items-center gap-1.5 px-3 py-1.5 hover:bg-cyan-500/25 text-cyan-200 text-xs font-semibold transition"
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

          <button
            onClick={handleHydrate}
            disabled={Boolean(hydration?.running)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-emerald-300 text-xs font-medium disabled:opacity-50 transition"
            title="Fetch full Yahoo Finance fundamentals (P/E, PEG, EPS Growth, Market Cap, Yield) and rescore all stocks"
          >
            {hydration?.running ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Database className="w-3.5 h-3.5" />
            )}
            {hydration?.running
              ? `Hydrating ${hydration.completed}/${hydration.total}...`
              : (hydration?.missing_count ?? 0) > 0
              ? `Hydrate Fundamentals (${hydration?.missing_count})`
              : "Re-hydrate Fundamentals"}
          </button>

          {(allBaselineCandidates.length > 0 || staleCycleCandidates.length > 0 || ptUpgrade?.running) && (
            <div className="inline-flex items-center rounded-lg border border-indigo-500/35 bg-indigo-500/10 overflow-hidden">
              {(allBaselineCandidates.length > 0 || ptUpgrade?.running) && (
                <button
                  type="button"
                  onClick={handleUpgradeCyclePts}
                  disabled={Boolean(ptUpgrade?.running) || selectedUpgradeCandidates.length === 0}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 hover:bg-indigo-500/20 text-indigo-200 text-xs font-medium disabled:opacity-50 transition"
                  title="Upgrade filtered stocks from Baseline (Est) to full SEC XBRL + Consensus Revision Cycle-Adjusted PTs"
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
                  onClick={handleRefreshStalePts}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 border-l border-indigo-500/30 bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 text-xs font-medium transition"
                  title="Force-refresh filtered Cycle-Adjusted PTs whose model_updated_at is older than 7 days using the selected batch size"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Refresh Stale PTs ({selectedStaleCandidates.length})
                </button>
              )}
              <select
                aria-label="Cycle PT batch size"
                value={ptBatchLimit}
                disabled={Boolean(ptUpgrade?.running)}
                onChange={(e) => setPtBatchLimit(Number(e.target.value))}
                className="bg-slate-950/70 border-l border-indigo-500/30 px-2 py-1.5 text-[11px] font-medium text-indigo-200 focus:outline-none disabled:opacity-50"
                title="Choose how many filtered stocks to upgrade or refresh in this batch"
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
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <Filter className="w-3.5 h-3.5 text-slate-500 mr-1" />
          {["ALL", "Strong Buy", "Buy", "Hold / Watch", "Caution"].map((t) => (
            <button
              key={t}
              onClick={() => setTierFilter(t)}
              className={`px-2.5 py-1 rounded-md border font-medium transition ${
                tierFilter === t
                  ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {t}
            </button>
          ))}
          <button
            type="button"
            onClick={() => setHideFallingKnives((v) => !v)}
            className={`px-2.5 py-1 rounded-md border font-semibold transition ${
              hideFallingKnives
                ? "bg-rose-500/15 border-rose-500/45 text-rose-200"
                : "bg-slate-900 border-slate-800 text-slate-400 hover:text-rose-200"
            }`}
            title="Exclude stocks currently classified as Falling Knife (below 20/50-DMA with soft momentum)"
          >
            Hide Falling Knives
          </button>
          {onStagePreBuy && (
            <button
              type="button"
              onClick={() => setPrebuyOnly((v) => !v)}
              className={`ml-auto px-2.5 py-1 rounded-md border font-semibold transition ${
                prebuyOnly
                  ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-cyan-300"
              }`}
              title="Filter Screening Room to stocks staged in Pre-Buy Pad"
            >
              Pre-Buy Only ({Object.keys(prebuyMap ?? {}).length})
            </button>
          )}
        </div>
      </div>

      {/* Universe Packs Bar */}
      {packs.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="inline-flex items-center gap-1 text-[11px] uppercase tracking-wider text-slate-500 mr-1">
            <Globe className="w-3 h-3" />
            Universe:
          </span>
          <button
            type="button"
            onClick={() => setUniverseFilter("all_equities")}
            className={`px-2.5 py-1 rounded-md border text-[11px] transition ${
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
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-[11px] transition disabled:opacity-60 ${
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
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <span className="text-[11px] uppercase tracking-wider text-slate-500 mr-1">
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
              className={`px-2.5 py-1 rounded-md border text-[11px] transition ${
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

      {/* Main Table */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-950/60 text-slate-400 uppercase text-[10px] tracking-wider">
                {onCompareSymbols && (
                  <th className="py-3 pl-3 pr-1 w-8 text-center" title="Select up to 4 stocks to compare">
                    Cmp
                  </th>
                )}
                <th className="py-3 px-4 cursor-pointer" onClick={() => handleSort("symbol")}>
                  <span className="inline-flex items-center gap-1">Symbol <SortIcon col="symbol" /></span>
                </th>
                <th className="py-3 px-3">Signal</th>
                <th className="py-3 px-3 cursor-pointer" onClick={() => handleSort("composite_score")}>
                  <span className="inline-flex items-center gap-1">Buy Score <SortIcon col="composite_score" /></span>
                </th>
                <th
                  className="py-3 px-3 cursor-pointer"
                  onClick={() => handleSort("bargain_score")}
                  title="Bargain Radar Conviction Score & Anti-Knife Entry Guard"
                >
                  <span className="inline-flex items-center gap-1">Bargain / Guard <SortIcon col="bargain_score" /></span>
                </th>
                <th className="py-3 px-3 text-right cursor-pointer" onClick={() => handleSort("model_upside_pct")}>
                  <span className="inline-flex items-center justify-end gap-1">Model PT <SortIcon col="model_upside_pct" /></span>
                </th>
                <th className="py-3 px-3 text-center">Pillars (V / G / H / T)</th>
                <th className="py-3 px-3 text-right cursor-pointer" onClick={() => handleSort("price")}>
                  <span className="inline-flex items-center justify-end gap-1">Price <SortIcon col="price" /></span>
                </th>
                <th className="py-3 px-3 text-right cursor-pointer" onClick={() => handleSort("change_pct")}>
                  <span className="inline-flex items-center justify-end gap-1">Day % <SortIcon col="change_pct" /></span>
                </th>
                <th className="py-3 px-3 w-32">52W Range</th>
                <th className="py-3 px-3 text-right cursor-pointer" onClick={() => handleSort("pe_fwd")}>
                  <span className="inline-flex items-center justify-end gap-1">P/E FWD <SortIcon col="pe_fwd" /></span>
                </th>
                <th className="py-3 px-3 text-right cursor-pointer" onClick={() => handleSort("peg_fwd")}>
                  <span className="inline-flex items-center justify-end gap-1">PEG <SortIcon col="peg_fwd" /></span>
                </th>
                <th className="py-3 px-3 text-right cursor-pointer" onClick={() => handleSort("eps_growth_fwd")}>
                  <span className="inline-flex items-center justify-end gap-1">EPS Gr <SortIcon col="eps_growth_fwd" /></span>
                </th>
                <th className="py-3 px-3 text-right cursor-pointer" onClick={() => handleSort("rsi_14")}>
                  <span className="inline-flex items-center justify-end gap-1">RSI <SortIcon col="rsi_14" /></span>
                </th>
                <th className="py-3 px-3 text-right cursor-pointer" onClick={() => handleSort("yield_fwd")}>
                  <span className="inline-flex items-center justify-end gap-1">Yield <SortIcon col="yield_fwd" /></span>
                </th>
                <th className="py-3 px-4 text-right cursor-pointer" onClick={() => handleSort("market_cap")}>
                  <span className="inline-flex items-center justify-end gap-1">Mkt Cap <SortIcon col="market_cap" /></span>
                </th>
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

                return (
                  <tr
                    key={s.symbol}
                    onClick={() => onSelectStock(s.symbol)}
                    className="hover:bg-slate-800/50 cursor-pointer transition"
                  >
                    {onCompareSymbols && (
                      <td
                        className="py-3 pl-3 pr-1 text-center"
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
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-bold text-slate-100">{s.symbol}</span>
                        {ownedSymbols?.has(s.symbol) && (
                          <span
                            title="Held in Portfolio"
                            className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-[9px] font-bold tracking-wide"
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
                            className={`px-1.5 py-0.5 rounded text-[9px] font-semibold tabular-nums border ${
                              ernDays <= 14
                                ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                                : "bg-slate-800 border-slate-700 text-slate-400"
                            }`}
                          >
                            Ern {ernDays}d
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-500 truncate max-w-[140px]">
                        {s.name && s.name !== s.symbol ? s.name : s.sector || s.data_source}
                      </div>
                      {(() => {
                        const rowBubbles = bubblesBySymbol.get(s.symbol) ?? [];
                        if (rowBubbles.length === 0) return null;
                        const visible = rowBubbles.slice(0, 4);
                        const hidden = rowBubbles.slice(4);
                        return (
                          <div className="flex flex-wrap items-center gap-1 mt-1">
                            {visible.map((b) => {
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
                                  className={`px-1 py-0.2 rounded border text-[9px] font-semibold tabular-nums transition ${
                                    b.cls
                                  } ${active ? "ring-1 ring-white/70" : "hover:brightness-125"}`}
                                >
                                  {b.label}
                                </button>
                              );
                            })}
                            {hidden.length > 0 && (
                              <span
                                title={hidden.map((h) => `${h.label}: ${h.title}`).join(" | ")}
                                className="px-1 py-0.2 rounded bg-slate-800 border border-slate-700 text-slate-400 text-[9px] font-semibold tabular-nums"
                              >
                                +{hidden.length}
                              </span>
                            )}
                          </div>
                        );
                      })()}
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex flex-col items-start gap-1">
                        <span
                          className={`inline-block px-2 py-0.5 rounded-md border text-[11px] font-semibold whitespace-nowrap ${tierStyle(
                            s.signal_tier
                          )}`}
                        >
                          {s.signal_tier || "—"}
                        </span>
                        {s.ai_verdict && (
                          <AiRatingBadge
                            compact
                            verdict={s.ai_verdict}
                            conviction={s.ai_conviction}
                            generatedAt={s.ai_memo_at}
                          />
                        )}
                      </div>
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex items-center gap-2 min-w-[120px]">
                        <span className={`font-bold tabular-nums w-8 ${scoreTextColor(s.composite_score)}`}>
                          {s.composite_score?.toFixed(1) ?? "—"}
                        </span>
                        {s.score_delta_7d !== null &&
                          s.score_delta_7d !== undefined &&
                          Math.abs(s.score_delta_7d) >= 0.1 && (
                            <span
                              title="7D Buy Score Change"
                              className={`text-[10px] font-semibold tabular-nums whitespace-nowrap ${
                                s.score_delta_7d >= 0 ? "text-emerald-400" : "text-rose-400"
                              }`}
                            >
                              {s.score_delta_7d >= 0
                                ? `▲+${s.score_delta_7d.toFixed(1)}`
                                : `▼${s.score_delta_7d.toFixed(1)}`}
                            </span>
                          )}
                        <div className="flex-1 h-1.5 bg-slate-800 rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full ${scoreColor(s.composite_score)}`}
                            style={{ width: `${Math.min(100, Math.max(0, s.composite_score ?? 0))}%` }}
                          />
                        </div>
                      </div>
                    </td>
                    <td className="py-3 px-3">
                      {s.bargain_score != null && (s.bargain_score > 0 || s.knife_status === "falling_knife" || s.knife_status === "stretched_high") ? (
                        <div
                          className="flex flex-col items-start gap-0.5"
                          title={[s.tactical_top_trigger || s.knife_label, s.recommended_tranche_label].filter(Boolean).join(" · ")}
                        >
                          <div className="flex items-center gap-1.5">
                            {s.bargain_score > 0 && (
                              <span
                                className={`px-1.5 py-0.2 rounded border text-[10px] font-bold tabular-nums ${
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
                              className={`px-1.5 py-0.2 rounded border text-[9px] font-semibold whitespace-nowrap ${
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
                            <span className="text-[9px] text-slate-400 truncate max-w-[115px]">
                              {s.tactical_top_trigger}
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums">
                      {s.model_base_target != null ? (
                        <div className="inline-flex flex-col items-end gap-0.5">
                          <div className="font-semibold text-slate-100">{fmtPrice(s.model_base_target)}</div>
                          <div className="flex items-center gap-1">
                            {s.model_upside_pct != null && (
                              <span
                                className={`text-[10px] font-semibold ${
                                  s.model_upside_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                                }`}
                              >
                                {fmtPct(s.model_upside_pct, true)}
                              </span>
                            )}
                            {s.cycle_risk_level ? (
                              <span
                                className={`px-1 py-0.2 rounded text-[9px] font-semibold border ${
                                  s.cycle_risk_level === "Low"
                                    ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                    : s.cycle_risk_level === "Moderate"
                                    ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                                    : s.cycle_risk_level === "Elevated"
                                    ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                                    : "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                }`}
                              >
                                {s.cycle_risk_level === "Moderate"
                                  ? "Mod"
                                  : s.cycle_risk_level === "Elevated"
                                  ? "Elev"
                                  : s.cycle_risk_level}
                              </span>
                            ) : (
                              <span
                                title="Baseline 2-anchor estimate (Forward P/E + 5Y Fade DCF). Open ticker or click Upgrade Cycle PTs for full SEC XBRL & consensus adjustments."
                                className="px-1 py-0.2 rounded text-[9px] font-semibold border bg-slate-800 border-slate-700 text-slate-400"
                              >
                                Est
                              </span>
                            )}
                          </div>
                        </div>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                    <td className="py-3 px-3 text-center tabular-nums text-[11px] text-slate-300">
                      {Math.round(s.valuation_score ?? 50)} / {Math.round(s.growth_score ?? 50)} /{" "}
                      {Math.round(s.health_score ?? 50)} / {Math.round(s.technical_score ?? 50)}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums font-semibold text-slate-100">
                      {fmtPrice(s.price)}
                    </td>
                    <td
                      className={`py-3 px-3 text-right tabular-nums font-medium ${
                        up ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {fmtPct(s.change_pct, true)}
                    </td>
                    <td className="py-3 px-3">
                      {pos52 !== null ? (
                        <div className="space-y-1">
                          <div className="h-1.5 bg-slate-800 rounded-full relative">
                            <div
                              className="w-2 h-2 rounded-full bg-cyan-400 absolute top-1/2 -translate-y-1/2 -translate-x-1/2"
                              style={{ left: `${pos52}%` }}
                            />
                          </div>
                          <div className="flex justify-between text-[10px] text-slate-500 tabular-nums">
                            <span>{fmtNum(wLow, 0)}</span>
                            <span>{fmtNum(wHigh, 0)}</span>
                          </div>
                        </div>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums text-slate-300">
                      {fmtNum(s.pe_fwd, 1, "x")}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums text-slate-300">
                      {fmtNum(s.peg_fwd, 2)}
                    </td>
                    <td
                      className={`py-3 px-3 text-right tabular-nums ${
                        (s.eps_growth_fwd ?? 0) >= 0.15 ? "text-emerald-400" : "text-slate-300"
                      }`}
                    >
                      {fmtPct(s.eps_growth_fwd)}
                    </td>
                    <td
                      className={`py-3 px-3 text-right tabular-nums ${
                        s.rsi_14 !== null && s.rsi_14 !== undefined && s.rsi_14 <= 35
                          ? "text-emerald-400 font-semibold"
                          : s.rsi_14 !== null && s.rsi_14 !== undefined && s.rsi_14 >= 70
                          ? "text-rose-400"
                          : "text-slate-300"
                      }`}
                    >
                      {fmtNum(s.rsi_14, 1)}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums text-slate-300">
                      {fmtPct(s.yield_fwd)}
                    </td>
                    <td className="py-3 px-4 text-right tabular-nums text-slate-300">
                      {fmtCompact(s.market_cap, true)}
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={onCompareSymbols ? 16 : 15} className="py-10 text-center text-slate-500">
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
