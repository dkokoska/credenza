import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FlaskConical,
  GitCompare,
  HelpCircle,
  Layers,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
  TrendingUp,
  Trophy,
  X,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import type { AcademyMetricContext } from "../components/AcademyMetricDrawer";
import { AiRatingBadge } from "../components/AiRatingBadge";
import { daysUntil } from "../components/CatalystsPanel";
import { PreBuyPillButton } from "../components/PreBuyPillButton";
import { SectorHeatmap } from "../components/SectorHeatmap";
import type {
  AcademyTickerLabMetric,
  AcademyTickerLabResponse,
  CandlePoint,
  MarketAssetItem,
  PeerCompareAiResponse,
  PreBuyItem,
  PreBuyStage,
  StockSummary,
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
import { computeStockBubbles } from "../utils/signals";

interface Props {
  watchlist: StockSummary[];
  initialSymbols?: string[] | null;
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  refreshVersion?: number;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSeedConsumed?: () => void;
  onSelectStock: (symbol: string) => void;
  onExplainMetric?: (ctx: AcademyMetricContext) => void;
  onOpenTickerLab?: (symbol: string) => void;
}

const COLORS = ["#22d3ee", "#10b981", "#f59e0b", "#c084fc"];

type PeerLens = "score" | "value" | "growth" | "dividend";
type CompareSubTab = "xray" | "matrix" | "performance";
type PerfPeriod = "3M" | "6M" | "1Y";
type MetricCategory = "all" | "scores" | "valuation" | "growth" | "health" | "technicals";
type MetricSection = Exclude<MetricCategory, "all">;

const PEER_LENSES: { id: PeerLens; label: string }[] = [
  { id: "score", label: "Top Buy Score" },
  { id: "value", label: "Best Value (PEG)" },
  { id: "growth", label: "Fastest Growth" },
  { id: "dividend", label: "Top Dividend" },
];

const METRIC_CATEGORIES: { id: MetricCategory; label: string; heading: string }[] = [
  { id: "all", label: "All", heading: "All Metrics" },
  { id: "scores", label: "Scores & Signals", heading: "Scores & Signals" },
  { id: "valuation", label: "Valuation", heading: "Valuation & Yield" },
  { id: "growth", label: "Growth", heading: "Growth & Performance" },
  { id: "health", label: "Health", heading: "Financial Health" },
  { id: "technicals", label: "Technicals", heading: "Technicals & Catalysts" },
];

function rankStocksByLens(pool: StockSummary[], lens: PeerLens): string[] {
  let candidates = pool;
  if (lens === "value") {
    candidates = pool.filter((w) => w.peg_fwd != null && w.peg_fwd > 0);
  } else if (lens === "growth") {
    candidates = pool.filter((w) => w.eps_growth_fwd != null);
  } else if (lens === "dividend") {
    candidates = pool.filter((w) => w.yield_fwd != null && w.yield_fwd > 0);
  }

  return [...candidates]
    .sort((a, b) => {
      if (lens === "value") {
        return (a.peg_fwd ?? Infinity) - (b.peg_fwd ?? Infinity) || a.symbol.localeCompare(b.symbol);
      }
      if (lens === "growth") {
        return (b.eps_growth_fwd ?? -Infinity) - (a.eps_growth_fwd ?? -Infinity) || a.symbol.localeCompare(b.symbol);
      }
      if (lens === "dividend") {
        return (b.yield_fwd ?? -Infinity) - (a.yield_fwd ?? -Infinity) || a.symbol.localeCompare(b.symbol);
      }
      return (b.composite_score ?? -1) - (a.composite_score ?? -1) || a.symbol.localeCompare(b.symbol);
    })
    .slice(0, 4)
    .map((w) => w.symbol);
}

type MetricRowDef = {
  label: string;
  category: MetricSection;
  metricKey?: string;
  labKey?: string;
  getValue: (s: StockSummary) => number | null | undefined;
  format: (s: StockSummary) => string;
  best?: "max" | "min";
};

function computeBaseMarginOfSafety(s: StockSummary): number | null {
  if (!s.price || s.price <= 0) return null;
  let fwdEps: number | null = null;
  if (s.pe_fwd && s.pe_fwd > 0) {
    fwdEps = s.price / s.pe_fwd;
  } else if (s.eps_estimate && s.eps_estimate > 0) {
    fwdEps = s.eps_estimate * 4;
  }
  if (!fwdEps || fwdEps <= 0) return null;

  const g = Math.max(0, Math.min(0.45, s.eps_growth_fwd ?? 0.12));
  const termPe = Math.max(10, Math.min(35, s.pe_fwd && s.pe_fwd > 0 ? s.pe_fwd * 0.85 : 20));
  const r = 0.1;
  const target5Y = fwdEps * Math.pow(1 + g, 5) * termPe;
  const fairValue = target5Y / Math.pow(1 + r, 5);
  return (fairValue - s.price) / s.price;
}

function getMaTrend(s: StockSummary): string {
  if (s.sma_50 == null || s.sma_200 == null) return "Neutral";
  if (s.sma_50 > s.sma_200) return "Golden Cross";
  if (s.sma_50 < s.sma_200) return "Death Cross";
  return "Neutral";
}

function getMacdSignal(s: StockSummary): string {
  if (s.macd == null || s.macd_signal == null) return "Neutral";
  if (s.macd > s.macd_signal) return "Bullish";
  if (s.macd < s.macd_signal) return "Bearish";
  return "Neutral";
}

function formatPriceVsSma(s: StockSummary): string {
  if (!s.price) return "—";
  const parts: string[] = [];
  if (s.sma_50 && s.sma_50 > 0) {
    const d50 = ((s.price - s.sma_50) / s.sma_50) * 100;
    parts.push(`50D ${d50 >= 0 ? "+" : ""}${d50.toFixed(1)}%`);
  }
  if (s.sma_200 && s.sma_200 > 0) {
    const d200 = ((s.price - s.sma_200) / s.sma_200) * 100;
    parts.push(`200D ${d200 >= 0 ? "+" : ""}${d200.toFixed(1)}%`);
  }
  return parts.length > 0 ? parts.join(" / ") : "—";
}

function labVerdictDotCls(verdict?: string): string {
  switch ((verdict || "").toLowerCase()) {
    case "strong":
      return "bg-emerald-400";
    case "caution":
      return "bg-amber-400";
    case "neutral":
      return "bg-sky-400";
    default:
      return "bg-slate-600";
  }
}

function labVerdictPillCls(verdict?: string): string {
  switch ((verdict || "").toLowerCase()) {
    case "strong":
      return "bg-emerald-500/15 border-emerald-500/35 text-emerald-300";
    case "caution":
      return "bg-amber-500/15 border-amber-500/35 text-amber-300";
    case "neutral":
      return "bg-sky-500/15 border-sky-500/30 text-sky-200";
    default:
      return "bg-slate-800 border-slate-700 text-slate-400";
  }
}

function pillarBarColor(val: number | null | undefined): string {
  const n = val ?? 0;
  if (n >= 70) return "bg-emerald-400";
  if (n >= 50) return "bg-cyan-400";
  if (n >= 35) return "bg-amber-400";
  return "bg-rose-400";
}

export const ComparePage: React.FC<Props> = ({
  watchlist,
  initialSymbols,
  ownedSymbols,
  prebuyMap,
  refreshVersion = 0,
  onStagePreBuy,
  onRemovePreBuy,
  onSeedConsumed,
  onSelectStock,
  onExplainMetric,
  onOpenTickerLab,
}) => {
  const mountedRef = useRef(true);
  const [selected, setSelected] = useState<string[]>(
    initialSymbols && initialSymbols.length > 0 ? initialSymbols.slice(0, 4) : ["NVDA", "AMD", "QCOM"]
  );
  const selectedKeyRef = useRef(selected.join(","));
  selectedKeyRef.current = selected.join(",");

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const [subTab, setSubTab] = useState<CompareSubTab>("xray");
  const [sectors, setSectors] = useState<MarketAssetItem[]>([]);
  const [selectedSector, setSelectedSector] = useState<string | null>(null);
  const [showPickerDrawer, setShowPickerDrawer] = useState(false);
  const [activeLens, setActiveLens] = useState<PeerLens | null>("score");
  const [metricCategory, setMetricCategory] = useState<MetricCategory>("all");
  const [differencesOnly, setDifferencesOnly] = useState(false);
  const [sectorSearch, setSectorSearch] = useState("");
  const [sectorSort, setSectorSort] = useState<"score" | "alpha">("score");
  const [customTicker, setCustomTicker] = useState("");

  const [items, setItems] = useState<StockSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [labMap, setLabMap] = useState<Record<string, AcademyTickerLabResponse | null>>({});
  const [labLoading, setLabLoading] = useState(false);

  const [aiReview, setAiReview] = useState<PeerCompareAiResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);
  const [aiCollapsed, setAiCollapsed] = useState(false);

  // Relative Performance tab state
  const [perfPeriod, setPerfPeriod] = useState<PerfPeriod>("6M");
  const [includeSpy, setIncludeSpy] = useState(true);
  const [perfLoading, setPerfLoading] = useState(false);
  const [perfTick, setPerfTick] = useState(0);
  const chartCacheRef = useRef<Map<string, CandlePoint[]>>(new Map());

  useEffect(() => {
    if (initialSymbols && initialSymbols.length > 0) {
      const next = initialSymbols.slice(0, 4);
      if (next.join(",") !== selectedKeyRef.current) {
        setSelected(next);
      }
      setSelectedSector(null);
      setActiveLens(null);
      onSeedConsumed?.();
    }
  }, [initialSymbols, onSeedConsumed]);

  useEffect(() => {
    api
      .getMarketsOverview(false)
      .then((res) => setSectors(res.sectors ?? []))
      .catch(() => {});
  }, []);

  const sectorPool = useMemo(() => {
    if (!selectedSector) return watchlist;
    const target = canonicalSector(selectedSector);
    return watchlist.filter((w) => canonicalSector(w.sector) === target);
  }, [watchlist, selectedSector]);

  const handleSelectSector = (sector: string | null) => {
    setSelectedSector(sector);
    setSectorSearch("");
    if (!sector) return;
    const target = canonicalSector(sector);
    const pool = watchlist.filter((w) => canonicalSector(w.sector) === target);
    const top4 = rankStocksByLens(pool, "score");
    setActiveLens("score");
    if (top4.length > 0) {
      setSelected(top4);
    }
  };

  const applyLens = (lens: PeerLens) => {
    const picks = rankStocksByLens(sectorPool, lens);
    setActiveLens(lens);
    if (picks.length > 0) {
      setSelected(picks);
    }
  };

  const filteredSectorPool = useMemo(() => {
    const q = sectorSearch.trim().toLowerCase();
    const list = q
      ? sectorPool.filter((w) => {
          const sym = w.symbol.toLowerCase();
          const name = (w.name ?? "").toLowerCase();
          return sym.includes(q) || name.includes(q);
        })
      : sectorPool;
    return [...list].sort((a, b) => {
      if (sectorSort === "alpha") {
        return a.symbol.localeCompare(b.symbol);
      }
      return (b.composite_score ?? -1) - (a.composite_score ?? -1) || a.symbol.localeCompare(b.symbol);
    });
  }, [sectorPool, sectorSearch, sectorSort]);

  const dropdownPool = useMemo(() => {
    return [...sectorPool]
      .filter((w) => !selected.includes(w.symbol))
      .sort((a, b) => a.symbol.localeCompare(b.symbol));
  }, [sectorPool, selected]);

  // Fetch core comparison metrics, then Ticker Lab X-Rays once new tickers exist in SQLite
  useEffect(() => {
    if (selected.length === 0) {
      setItems([]);
      setLabMap({});
      return;
    }
    let active = true;
    const symsSnapshot = [...selected];
    setLoading(true);
    setLabLoading(true);
    setError(null);

    api
      .compareStocks(symsSnapshot)
      .then((res) => {
        if (!active) return;
        setItems(res);
        setLoading(false);

        const targetSyms = res.length > 0 ? res.map((s) => s.symbol) : [];
        if (targetSyms.length === 0) {
          setLabMap({});
          setLabLoading(false);
          return;
        }

        return Promise.all(
          targetSyms.map(async (sym) => {
            try {
              const lab = await api.getAcademyTickerLab(sym);
              return [sym, lab] as const;
            } catch {
              return [sym, null] as const;
            }
          })
        )
          .then((entries) => {
            if (!active) return;
            const map: Record<string, AcademyTickerLabResponse | null> = {};
            for (const [sym, data] of entries) {
              map[sym] = data;
            }
            setLabMap(map);
          })
          .finally(() => {
            if (active) setLabLoading(false);
          });
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to compare tickers");
          setLoading(false);
          setLabLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [selected, refreshVersion]);

  useEffect(() => {
    setAiReview(null);
    setAiError(null);
    if (selected.length < 2) return;
    let active = true;
    api
      .getCachedPeerComparison(selected)
      .then((res) => {
        if (active && res) setAiReview(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [selected]);

  // Lazy-fetch candle histories for Relative Performance tab (cached in ref)
  useEffect(() => {
    if (subTab !== "performance" || selected.length === 0) return;
    const needed = includeSpy && !selected.includes("SPY") ? [...selected, "SPY"] : [...selected];
    const missing = needed.filter((sym) => !chartCacheRef.current.has(`${sym}:${perfPeriod}`));
    if (missing.length === 0) return;

    let active = true;
    setPerfLoading(true);
    Promise.all(
      missing.map(async (sym) => {
        try {
          const res = await api.getMarketChart(sym, perfPeriod);
          return [sym, res.chart?.candles ?? []] as const;
        } catch {
          return [sym, [] as CandlePoint[]] as const;
        }
      })
    )
      .then((results) => {
        if (!active) return;
        for (const [sym, candles] of results) {
          chartCacheRef.current.set(`${sym}:${perfPeriod}`, candles);
        }
        setPerfTick((t) => t + 1);
      })
      .finally(() => {
        if (active) setPerfLoading(false);
      });

    return () => {
      active = false;
    };
  }, [subTab, selected, perfPeriod, includeSpy]);

  useEffect(() => {
    if (refreshVersion > 0) {
      chartCacheRef.current.clear();
    }
  }, [refreshVersion]);

  const handleGenerateAi = async (forceRefresh = false) => {
    if (selected.length < 2) return;
    const reqKey = selected.join(",");
    const reqSyms = [...selected];
    setSubTab("xray");
    setAiLoading(true);
    setAiError(null);
    try {
      const res = await api.generatePeerComparison(reqSyms, forceRefresh);
      if (!mountedRef.current || selectedKeyRef.current !== reqKey) return;
      setAiReview(res);
      setAiCollapsed(false);
    } catch (err) {
      if (!mountedRef.current || selectedKeyRef.current !== reqKey) return;
      setAiError(err instanceof Error ? err.message : "Failed to run Gemini peer comparison");
    } finally {
      if (mountedRef.current && selectedKeyRef.current === reqKey) {
        setAiLoading(false);
      }
    }
  };

  const addSymbol = (symRaw: string) => {
    const sym = symRaw.trim().toUpperCase();
    if (!sym || selected.includes(sym) || selected.length >= 4) return;
    setActiveLens(null);
    setSelected((prev) => [...prev, sym]);
  };

  const removeSymbol = (sym: string) => {
    if (selected.length <= 1) return;
    setActiveLens(null);
    setSelected((prev) => prev.filter((s) => s !== sym));
  };

  const toggleSectorSymbol = (sym: string) => {
    setActiveLens(null);
    setSelected((prev) => {
      if (prev.includes(sym)) {
        return prev.length > 1 ? prev.filter((s) => s !== sym) : prev;
      }
      if (prev.length < 4) {
        return [...prev, sym];
      }
      return [...prev.slice(0, 3), sym];
    });
  };

  // Lookup map: symbol -> metricKey -> AcademyTickerLabMetric
  const labMetricLookup = useMemo(() => {
    const out: Record<string, Record<string, AcademyTickerLabMetric>> = {};
    for (const [sym, lab] of Object.entries(labMap)) {
      if (!lab) continue;
      const byKey: Record<string, AcademyTickerLabMetric> = {};
      for (const sec of lab.sections) {
        for (const item of sec.items) {
          byKey[item.key] = item;
        }
      }
      out[sym] = byKey;
    }
    return out;
  }, [labMap]);

  const radarData = useMemo(() => {
    const pillars = [
      { pillar: "Valuation", key: "valuation_score" as const },
      { pillar: "Growth", key: "growth_score" as const },
      { pillar: "Health", key: "health_score" as const },
      { pillar: "Technical", key: "technical_score" as const },
    ];
    return pillars.map((p) => {
      const row: Record<string, string | number> = { pillar: p.pillar };
      for (const s of items) {
        row[s.symbol] = Number((s[p.key] ?? 50).toFixed(1));
      }
      return row;
    });
  }, [items]);

  const rows: MetricRowDef[] = useMemo(
    () => [
      {
        label: "Composite Buy Score",
        category: "scores",
        metricKey: "composite_score",
        labKey: "composite_score",
        getValue: (s) => s.composite_score,
        format: (s) =>
          s.composite_score !== null && s.composite_score !== undefined
            ? `${s.composite_score.toFixed(1)} / 100`
            : "—",
        best: "max",
      },
      {
        label: "7D Score Change",
        category: "scores",
        metricKey: "composite_score",
        getValue: (s) => s.score_delta_7d,
        format: (s) => {
          if (s.score_delta_7d == null) return "—";
          return s.score_delta_7d >= 0
            ? `▲ +${s.score_delta_7d.toFixed(1)}`
            : `▼ ${s.score_delta_7d.toFixed(1)}`;
        },
        best: "max",
      },
      {
        label: "Valuation Pillar",
        category: "scores",
        metricKey: "composite_score",
        getValue: (s) => s.valuation_score,
        format: (s) => fmtNum(s.valuation_score, 1),
        best: "max",
      },
      {
        label: "Growth Pillar",
        category: "scores",
        metricKey: "composite_score",
        getValue: (s) => s.growth_score,
        format: (s) => fmtNum(s.growth_score, 1),
        best: "max",
      },
      {
        label: "Health Pillar",
        category: "scores",
        metricKey: "composite_score",
        getValue: (s) => s.health_score,
        format: (s) => fmtNum(s.health_score, 1),
        best: "max",
      },
      {
        label: "Technical Pillar",
        category: "scores",
        metricKey: "composite_score",
        getValue: (s) => s.technical_score,
        format: (s) => fmtNum(s.technical_score, 1),
        best: "max",
      },
      {
        label: "Model Base Target",
        category: "valuation",
        getValue: (s) => s.model_base_target,
        format: (s) => fmtPrice(s.model_base_target),
      },
      {
        label: "Model Upside / Downside",
        category: "valuation",
        getValue: (s) => s.model_upside_pct,
        format: (s) => fmtPct(s.model_upside_pct, true),
        best: "max",
      },
      {
        label: "Model Asymmetry (R:R)",
        category: "valuation",
        metricKey: "prebuy-risk-reward-and-sizing",
        getValue: (s) => s.model_asymmetry_rr,
        format: (s) => (s.model_asymmetry_rr != null ? `${s.model_asymmetry_rr.toFixed(2)}x` : "—"),
        best: "max",
      },
      {
        label: "Durability / Cycle Risk",
        category: "valuation",
        getValue: (s) => s.durability_score,
        format: (s) =>
          s.durability_score != null
            ? `${s.durability_score}/100 (${s.cycle_risk_level ?? "—"})`
            : "—",
        best: "max",
      },
      {
        label: "Est. Margin of Safety (DCF)",
        category: "valuation",
        getValue: (s) => computeBaseMarginOfSafety(s),
        format: (s) => fmtPct(computeBaseMarginOfSafety(s), true),
        best: "max",
      },
      {
        label: "Market Cap",
        category: "valuation",
        getValue: (s) => s.market_cap,
        format: (s) => fmtCompact(s.market_cap, true),
        best: "max",
      },
      {
        label: "Forward P/E",
        category: "valuation",
        metricKey: "pe_fwd",
        labKey: "pe_fwd",
        getValue: (s) => (s.pe_fwd && s.pe_fwd > 0 ? s.pe_fwd : null),
        format: (s) => fmtNum(s.pe_fwd, 1, "x"),
        best: "min",
      },
      {
        label: "Forward PEG",
        category: "valuation",
        metricKey: "peg_fwd",
        labKey: "peg_fwd",
        getValue: (s) => (s.peg_fwd && s.peg_fwd > 0 ? s.peg_fwd : null),
        format: (s) => fmtNum(s.peg_fwd, 2),
        best: "min",
      },
      {
        label: "Price / Cash Flow",
        category: "valuation",
        metricKey: "price_to_cf",
        labKey: "price_to_cf",
        getValue: (s) => (s.price_to_cf && s.price_to_cf > 0 ? s.price_to_cf : null),
        format: (s) => fmtNum(s.price_to_cf, 1, "x"),
        best: "min",
      },
      {
        label: "Dividend Yield (FWD)",
        category: "valuation",
        metricKey: "yield_fwd",
        labKey: "yield_fwd",
        getValue: (s) => s.yield_fwd,
        format: (s) => fmtPct(s.yield_fwd),
        best: "max",
      },
      {
        label: "EPS Growth (FWD)",
        category: "growth",
        metricKey: "eps_growth_fwd",
        labKey: "eps_growth_fwd",
        getValue: (s) => s.eps_growth_fwd,
        format: (s) => fmtPct(s.eps_growth_fwd),
        best: "max",
      },
      {
        label: "Revenue Growth (FWD)",
        category: "growth",
        metricKey: "revenue_fwd",
        labKey: "revenue_fwd",
        getValue: (s) => s.revenue_fwd,
        format: (s) => fmtPct(s.revenue_fwd),
        best: "max",
      },
      {
        label: "EBITDA Growth (FWD)",
        category: "growth",
        metricKey: "ebitda_fwd",
        labKey: "ebitda_fwd",
        getValue: (s) => s.ebitda_fwd,
        format: (s) => fmtPct(s.ebitda_fwd),
        best: "max",
      },
      {
        label: "Day Change %",
        category: "growth",
        getValue: (s) => s.change_pct,
        format: (s) => fmtPct(s.change_pct, true),
        best: "max",
      },
      {
        label: "3M Performance",
        category: "growth",
        metricKey: "relative-strength-and-leadership",
        getValue: (s) => s.perf_3m,
        format: (s) => fmtPct(s.perf_3m, true),
        best: "max",
      },
      {
        label: "3Y Performance",
        category: "growth",
        metricKey: "relative-strength-and-leadership",
        getValue: (s) => s.perf_3y,
        format: (s) => fmtPct(s.perf_3y, true),
        best: "max",
      },
      {
        label: "Debt / FCF",
        category: "health",
        metricKey: "debt_to_fcf",
        labKey: "debt_to_fcf",
        getValue: (s) =>
          s.debt_to_fcf !== null && s.debt_to_fcf !== undefined && s.debt_to_fcf >= 0
            ? s.debt_to_fcf
            : null,
        format: (s) => fmtNum(s.debt_to_fcf, 2, "x"),
        best: "min",
      },
      {
        label: "LT Debt / Total Capital",
        category: "health",
        metricKey: "lt_debt_to_cap",
        labKey: "lt_debt_to_cap",
        getValue: (s) => s.lt_debt_to_cap,
        format: (s) => fmtPct(s.lt_debt_to_cap),
        best: "min",
      },
      {
        label: "Total Cash",
        category: "health",
        metricKey: "debt_to_fcf",
        getValue: (s) => s.total_cash,
        format: (s) => fmtCompact(s.total_cash, true),
        best: "max",
      },
      {
        label: "24M Beta",
        category: "health",
        getValue: (s) => s.beta_24m,
        format: (s) => fmtNum(s.beta_24m, 2),
        best: "min",
      },
      {
        label: "Short Interest",
        category: "health",
        getValue: (s) => s.short_interest,
        format: (s) => fmtPct(s.short_interest),
        best: "min",
      },
      {
        label: "Pullback from 52W High",
        category: "technicals",
        getValue: (s) =>
          s.price && s.week52_high && s.week52_high > 0
            ? (s.week52_high - s.price) / s.week52_high
            : null,
        format: (s) =>
          s.price && s.week52_high && s.week52_high > 0
            ? `-${(((s.week52_high - s.price) / s.week52_high) * 100).toFixed(1)}%`
            : "—",
      },
      {
        label: "RSI (14)",
        category: "technicals",
        metricKey: "rsi_14",
        labKey: "rsi_14",
        getValue: (s) => s.rsi_14,
        format: (s) => fmtNum(s.rsi_14, 1),
      },
      {
        label: "MA Trend (50 vs 200)",
        category: "technicals",
        metricKey: "sma_50",
        labKey: "sma_50",
        getValue: () => null,
        format: (s) => getMaTrend(s),
      },
      {
        label: "MACD Signal",
        category: "technicals",
        metricKey: "rsi_14",
        getValue: () => null,
        format: (s) => getMacdSignal(s),
      },
      {
        label: "Price vs SMA 50 / 200",
        category: "technicals",
        metricKey: "sma_50",
        getValue: () => null,
        format: (s) => formatPriceVsSma(s),
      },
      {
        label: "Next Earnings",
        category: "technicals",
        getValue: () => null,
        format: (s) => {
          if (!s.next_earnings_date) return "—";
          const d = daysUntil(s.next_earnings_date);
          return d !== null && d >= 0 ? `${s.next_earnings_date} (${d}d)` : s.next_earnings_date;
        },
      },
    ],
    []
  );

  const rowHasDifference = useCallback(
    (r: MetricRowDef): boolean => {
      if (items.length < 2) return true;
      const numVals = items.map((s) => r.getValue(s));
      const finite = numVals.filter(
        (v): v is number => v !== null && v !== undefined && !Number.isNaN(v)
      );
      if (finite.length > 0) {
        if (finite.length < items.length) return true; // mixed missing/present differentiates peers
        if (finite.length === 1) return false;
        const minV = Math.min(...finite);
        const maxV = Math.max(...finite);
        const denom = Math.max(Math.abs(minV), Math.abs(maxV), 1e-6);
        return (maxV - minV) / denom > 0.03;
      }
      const rendered = new Set(items.map((s) => r.format(s)));
      return rendered.size > 1;
    },
    [items]
  );

  const visibleSections = useMemo(() => {
    const order: MetricSection[] = ["scores", "valuation", "growth", "health", "technicals"];
    const targetSections = metricCategory === "all" ? order : [metricCategory];
    return targetSections
      .map((sec) => {
        const secRows = rows.filter((r) => r.category === sec);
        const filteredRows = differencesOnly ? secRows.filter(rowHasDifference) : secRows;
        return {
          section: sec,
          heading: METRIC_CATEGORIES.find((c) => c.id === sec)?.heading ?? sec,
          metrics: filteredRows,
        };
      })
      .filter((g) => g.metrics.length > 0 || (g.section === "scores" && !differencesOnly));
  }, [rows, metricCategory, differencesOnly, rowHasDifference]);

  // Build aligned normalized % return series for Relative Performance tab
  const perfSeries = useMemo(() => {
    if (subTab !== "performance" || selected.length === 0) {
      return { chartData: [] as Record<string, string | number>[], returns: {} as Record<string, number> };
    }
    const syms = includeSpy && !selected.includes("SPY") ? [...selected, "SPY"] : [...selected];
    const seriesBySym: Record<string, Map<string, number>> = {};
    const availableSyms: string[] = [];

    for (const sym of syms) {
      const candles = chartCacheRef.current.get(`${sym}:${perfPeriod}`);
      if (candles && candles.length >= 2) {
        const map = new Map<string, number>();
        for (const c of candles) {
          if (c.close != null && c.close > 0) {
            map.set(String(c.time).slice(0, 10), c.close);
          }
        }
        if (map.size >= 2) {
          seriesBySym[sym] = map;
          availableSyms.push(sym);
        }
      }
    }

    if (availableSyms.length === 0) {
      return { chartData: [] as Record<string, string | number>[], returns: {} as Record<string, number> };
    }

    const baseDates = Array.from(seriesBySym[availableSyms[0]].keys()).sort();
    const commonDates = baseDates.filter((d) =>
      selected.every((sym) => !seriesBySym[sym] || seriesBySym[sym].has(d))
    );
    const datesToUse = commonDates.length >= 2 ? commonDates : baseDates;

    const basePrices: Record<string, number> = {};
    for (const sym of availableSyms) {
      const firstDate = datesToUse.find((d) => seriesBySym[sym].has(d));
      if (firstDate) {
        basePrices[sym] = seriesBySym[sym].get(firstDate)!;
      }
    }

    const latestReturns: Record<string, number> = {};
    const chartData: Record<string, string | number>[] = datesToUse.map((d) => {
      const pt: Record<string, string | number> = { date: d };
      for (const sym of availableSyms) {
        const px = seriesBySym[sym].get(d);
        const base = basePrices[sym];
        if (px != null && base > 0) {
          const retPct = Number((((px - base) / base) * 100).toFixed(2));
          pt[sym] = retPct;
          latestReturns[sym] = retPct;
        }
      }
      return pt;
    });

    return { chartData, returns: latestReturns };
  }, [subTab, selected, perfPeriod, includeSpy, perfTick]);

  const scrollToAdvisor = () => {
    setSubTab("xray");
    window.setTimeout(() => {
      document.getElementById("gemini-peer-advisor")?.scrollIntoView({ behavior: "smooth" });
    }, 40);
  };

  const renderMetricLabel = (r: MetricRowDef) => {
    if (r.metricKey && onExplainMetric) {
      return (
        <button
          type="button"
          onClick={() =>
            onExplainMetric({
              metricKey: r.metricKey!,
              metricLabel: r.label,
              symbol: items[0]?.symbol,
            })
          }
          title={`Explain ${r.label} in Alpha Academy`}
          className="inline-flex items-center gap-1 text-left text-slate-300 hover:text-cyan-300 font-medium group transition"
        >
          <span className="group-hover:underline">{r.label}</span>
          <HelpCircle className="w-3 h-3 text-slate-600 group-hover:text-cyan-400 shrink-0" />
        </button>
      );
    }
    return <span className="text-slate-300 font-medium">{r.label}</span>;
  };

  const cardGridCols =
    items.length <= 1
      ? "grid-cols-1"
      : items.length === 2
      ? "grid-cols-1 md:grid-cols-2"
      : items.length === 3
      ? "grid-cols-1 md:grid-cols-3"
      : "grid-cols-1 md:grid-cols-2 xl:grid-cols-4";

  return (
    <div className="space-y-3.5">
      {/* Compact 1-Bar Controls Header */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <GitCompare className="w-4 h-4 text-cyan-400 shrink-0" />
            <h1 className="text-sm font-bold text-slate-100">Peer Comparison</h1>
            {selectedSector && (
              <button
                type="button"
                onClick={() => handleSelectSector(null)}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 text-cyan-300 text-[11px] font-semibold hover:bg-cyan-500/25"
                title="Clear sector filter"
              >
                {selectedSector}
                <X className="w-3 h-3" />
              </button>
            )}

            <span className="h-4 w-px bg-slate-800 mx-0.5 hidden sm:inline-block" />

            {/* Inline Selected Peer Chips */}
            <div className="flex flex-wrap items-center gap-1.5">
              {selected.map((sym, idx) => (
                <div
                  key={sym}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs font-semibold"
                >
                  <span
                    className="w-2 h-2 rounded-full shrink-0"
                    style={{ backgroundColor: COLORS[idx % COLORS.length] }}
                  />
                  <span className="text-slate-100">{sym}</span>
                  {selected.length > 1 && (
                    <button
                      type="button"
                      onClick={() => removeSymbol(sym)}
                      className="text-slate-500 hover:text-rose-400"
                      title={`Remove ${sym}`}
                    >
                      <X className="w-3 h-3" />
                    </button>
                  )}
                </div>
              ))}
            </div>

            {/* Inline + Add controls */}
            {selected.length < 4 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <select
                  value=""
                  onChange={(e) => {
                    if (e.target.value) addSymbol(e.target.value);
                  }}
                  className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-200 max-w-[180px]"
                >
                  <option value="">
                    {selectedSector
                      ? `+ ${selectedSector} (${dropdownPool.length})...`
                      : `+ Watchlist (${dropdownPool.length})...`}
                  </option>
                  {dropdownPool.map((w) => (
                    <option key={w.symbol} value={w.symbol}>
                      {w.symbol}
                      {w.name && w.name !== w.symbol ? ` — ${w.name}` : ""}
                    </option>
                  ))}
                </select>

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    addSymbol(customTicker);
                    setCustomTicker("");
                  }}
                  className="inline-flex items-center gap-1"
                >
                  <input
                    type="text"
                    value={customTicker}
                    onChange={(e) => setCustomTicker(e.target.value)}
                    placeholder="Add ticker..."
                    className="w-24 px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-500"
                  />
                  <button
                    type="submit"
                    className="p-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-300"
                    title="Add ticker"
                  >
                    <Plus className="w-3.5 h-3.5" />
                  </button>
                </form>
              </div>
            )}
          </div>

          {/* Right Controls: Sector & Lenses Toggle + On-Demand Gemini */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setShowPickerDrawer((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-medium transition ${
                showPickerDrawer || selectedSector
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                  : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>Sector &amp; Lenses</span>
              {activeLens && (
                <span className="px-1 py-0.2 rounded bg-cyan-500/20 text-[9.5px] text-cyan-200">
                  {PEER_LENSES.find((l) => l.id === activeLens)?.label.split(" ")[0]}
                </span>
              )}
            </button>

            {aiReview ? (
              <button
                type="button"
                onClick={scrollToAdvisor}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border bg-emerald-500/15 border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/25 text-[11px] font-semibold transition"
                title="Jump to Gemini Peer Comparison Advisor"
              >
                <Trophy className="w-3.5 h-3.5" />
                Top Pick: {aiReview.top_pick}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void handleGenerateAi(false)}
                disabled={selected.length < 2 || aiLoading}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-[11px] font-semibold disabled:opacity-50 transition"
              >
                <Sparkles className={`w-3.5 h-3.5 ${aiLoading ? "animate-spin" : ""}`} />
                {aiLoading ? "Comparing..." : "Compare with Gemini"}
              </button>
            )}
          </div>
        </div>

        {/* Collapsible Sector & Peer Lenses Panel */}
        {showPickerDrawer && (
          <div className="pt-2.5 border-t border-slate-800 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[10.5px] font-bold uppercase tracking-wider text-slate-500 mr-1">
                  Quick Preset:
                </span>
                {PEER_LENSES.map((lens) => {
                  const isActive = activeLens === lens.id;
                  return (
                    <button
                      key={lens.id}
                      type="button"
                      onClick={() => applyLens(lens.id)}
                      className={`px-2.5 py-1 rounded-md border text-[11px] transition ${
                        isActive
                          ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-300 font-medium"
                          : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
                      }`}
                    >
                      {lens.label}
                    </button>
                  );
                })}
              </div>
              <button
                type="button"
                onClick={() => setShowPickerDrawer(false)}
                className="text-slate-400 hover:text-slate-200"
                title="Close Sector & Lenses"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <SectorHeatmap
              sectors={sectors}
              selectedSector={selectedSector}
              onSelectSector={handleSelectSector}
            />

            {selectedSector && (
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-slate-200">
                      {selectedSector} Universe ({sectorPool.length})
                    </span>
                    <span className="text-[11px] text-slate-400">
                      Click to toggle (max 4; 5th replaces last)
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="relative">
                      <Search className="w-3 h-3 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                      <input
                        type="text"
                        value={sectorSearch}
                        onChange={(e) => setSectorSearch(e.target.value)}
                        placeholder={`Filter ${selectedSector}...`}
                        className="w-36 pl-7 pr-2.5 py-1 rounded-md bg-slate-950 border border-slate-700 text-[11px] text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                      />
                    </div>
                    <div className="inline-flex rounded-md border border-slate-700 overflow-hidden text-[11px]">
                      <button
                        type="button"
                        onClick={() => setSectorSort("score")}
                        className={`px-2 py-1 transition ${
                          sectorSort === "score"
                            ? "bg-cyan-500/20 text-cyan-300 font-medium"
                            : "bg-slate-950 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        Score
                      </button>
                      <button
                        type="button"
                        onClick={() => setSectorSort("alpha")}
                        className={`px-2 py-1 border-l border-slate-700 transition ${
                          sectorSort === "alpha"
                            ? "bg-cyan-500/20 text-cyan-300 font-medium"
                            : "bg-slate-950 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        A–Z
                      </button>
                    </div>
                  </div>
                </div>

                {filteredSectorPool.length === 0 ? (
                  <div className="py-2 text-xs text-slate-500">
                    No matching tickers in {selectedSector}.
                  </div>
                ) : (
                  <div className="max-h-32 overflow-y-auto flex flex-wrap gap-1.5 pt-1 pr-1">
                    {filteredSectorPool.map((w) => {
                      const selectedIdx = selected.indexOf(w.symbol);
                      const isSelected = selectedIdx !== -1;
                      const scoreRounded =
                        w.composite_score != null ? Math.round(w.composite_score) : null;
                      return (
                        <button
                          key={w.symbol}
                          type="button"
                          onClick={() => toggleSectorSymbol(w.symbol)}
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] transition ${
                            isSelected
                              ? "bg-cyan-500/15 border-cyan-500/50 text-slate-100"
                              : "bg-slate-950/70 hover:bg-slate-800 border-slate-800 hover:border-slate-600 text-slate-300"
                          }`}
                        >
                          {isSelected && (
                            <span
                              className="w-2 h-2 rounded-full shrink-0"
                              style={{ backgroundColor: COLORS[selectedIdx % COLORS.length] }}
                            />
                          )}
                          <span className="font-semibold">{w.symbol}</span>
                          {scoreRounded != null && (
                            <span className={`text-[10px] ${scoreTextColor(w.composite_score)}`}>
                              {scoreRounded}
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="py-14 text-center text-sm text-slate-400">Loading peer comparison...</div>
      ) : (
        <div className={`space-y-3.5 transition-opacity ${loading ? "opacity-75" : "opacity-100"}`}>
          {/* Always-Visible Peer Scorecard Strip */}
          <div className={`grid ${cardGridCols} gap-3`}>
            {items.map((s, idx) => {
              const color = COLORS[idx % COLORS.length];
              const up = (s.change_pct ?? 0) >= 0;
              const lab = labMap[s.symbol];
              const glCount = lab?.green_lights?.length ?? 0;
              const woCount = lab?.watch_outs?.length ?? 0;
              const isTopPick = aiReview?.top_pick === s.symbol;
              const pillarBars = [
                { label: "Val", val: s.valuation_score },
                { label: "Gro", val: s.growth_score },
                { label: "Hlth", val: s.health_score },
                { label: "Tech", val: s.technical_score },
              ];

              return (
                <div
                  key={s.symbol}
                  className={`bg-[#0d1424] border rounded-xl p-3 space-y-2.5 ${
                    isTopPick ? "border-emerald-500/45" : "border-slate-800"
                  }`}
                  style={{ borderTopWidth: "3px", borderTopColor: color }}
                >
                  {/* Card Header: Ticker + Actions */}
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <button
                          type="button"
                          onClick={() => onSelectStock(s.symbol)}
                          className="text-base font-bold hover:underline"
                          style={{ color }}
                          title={`Open ${s.symbol} Stock Terminal`}
                        >
                          {s.symbol}
                        </button>
                        {ownedSymbols?.has(s.symbol) && (
                          <span className="px-1.5 py-0.2 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-[9px] font-bold">
                            OWNED
                          </span>
                        )}
                        {isTopPick && (
                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-emerald-500/20 border border-emerald-500/45 text-emerald-200 text-[9px] font-bold">
                            <Trophy className="w-2.5 h-2.5" />
                            TOP
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-400 truncate max-w-[190px]">
                        {s.name && s.name !== s.symbol ? s.name : s.sector || "Equity"}
                      </div>
                    </div>

                    <div className="flex items-center gap-1 shrink-0">
                      {onStagePreBuy && onRemovePreBuy && (
                        <PreBuyPillButton
                          compact
                          symbol={s.symbol}
                          item={prebuyMap?.[s.symbol]}
                          onStage={onStagePreBuy}
                          onRemove={onRemovePreBuy}
                        />
                      )}
                      {onOpenTickerLab && (
                        <button
                          type="button"
                          onClick={() => onOpenTickerLab(s.symbol)}
                          title={`Inspect ${s.symbol} in Live Ticker Lab`}
                          className="p-1.5 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 hover:text-cyan-200 transition"
                        >
                          <FlaskConical className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Price + Composite Score */}
                  <div className="flex items-baseline justify-between gap-2 tabular-nums">
                    <div className="flex items-baseline gap-1.5">
                      <span className="text-sm font-bold text-slate-100">{fmtPrice(s.price)}</span>
                      <span className={`text-[11px] font-semibold ${up ? "text-emerald-400" : "text-rose-400"}`}>
                        {fmtPct(s.change_pct, true)}
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <span className={`text-sm font-black ${scoreTextColor(s.composite_score)}`}>
                        {s.composite_score != null ? s.composite_score.toFixed(1) : "—"}
                      </span>
                      <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-semibold ${tierStyle(s.signal_tier)}`}>
                        {s.signal_tier || "—"}
                      </span>
                    </div>
                  </div>

                  {/* 4 Mini Pillar Bars */}
                  <div className="grid grid-cols-4 gap-1.5 pt-0.5">
                    {pillarBars.map((pb) => {
                      const pct = Math.max(0, Math.min(100, pb.val ?? 0));
                      return (
                        <div key={pb.label} className="space-y-0.5">
                          <div className="flex items-center justify-between text-[9.5px] tabular-nums">
                            <span className="text-slate-500">{pb.label}</span>
                            <span className="text-slate-300 font-semibold">
                              {pb.val != null ? Math.round(pb.val) : "—"}
                            </span>
                          </div>
                          <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                            <div
                              className={`h-full rounded-full ${pillarBarColor(pb.val)}`}
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {/* Model Target & Cycle Durability */}
                  {(s.model_base_target != null || s.durability_score != null) && (
                    <div className="flex items-center justify-between gap-2 text-[10.5px] text-slate-400 tabular-nums pt-0.5">
                      <span>
                        PT {fmtPrice(s.model_base_target)}
                        {s.model_upside_pct != null && (
                          <span
                            className={`ml-1 font-semibold ${
                              s.model_upside_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                            }`}
                          >
                            ({fmtPct(s.model_upside_pct, true)})
                          </span>
                        )}
                      </span>
                      {s.durability_score != null && (
                        <span className="truncate">
                          Dur {s.durability_score} · {s.cycle_risk_level ?? "—"}
                        </span>
                      )}
                    </div>
                  )}

                  {/* Ticker Lab Pulse Footer */}
                  <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between gap-1.5 text-[10.5px]">
                    <div className="flex items-center gap-1.5">
                      {lab ? (
                        <>
                          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 font-semibold tabular-nums">
                            <CheckCircle2 className="w-3 h-3" />
                            {glCount}
                          </span>
                          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 font-semibold tabular-nums">
                            <AlertTriangle className="w-3 h-3" />
                            {woCount}
                          </span>
                        </>
                      ) : (
                        <span className="text-slate-500">
                          {labLoading ? "Loading Lab..." : "X-Ray ready"}
                        </span>
                      )}
                    </div>
                    <AiRatingBadge
                      compact
                      verdict={s.ai_verdict}
                      conviction={s.ai_conviction}
                      generatedAt={s.ai_memo_at}
                    />
                  </div>
                </div>
              );
            })}
          </div>

          {/* 3-Tab Sub-Navigation Strip */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2 flex flex-wrap items-center justify-between gap-2.5">
            <div className="inline-flex flex-wrap items-center gap-1 rounded-lg bg-slate-950 p-1 border border-slate-800">
              <button
                type="button"
                onClick={() => setSubTab("xray")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  subTab === "xray"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                <FlaskConical className="w-3.5 h-3.5" />
                X-Ray &amp; Verdict
              </button>
              <button
                type="button"
                onClick={() => setSubTab("matrix")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  subTab === "matrix"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                <GitCompare className="w-3.5 h-3.5" />
                Metrics Matrix
              </button>
              <button
                type="button"
                onClick={() => setSubTab("performance")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  subTab === "performance"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                <TrendingUp className="w-3.5 h-3.5" />
                Relative Performance
              </button>
            </div>

            {subTab === "matrix" && (
              <div className="flex flex-wrap items-center gap-1.5">
                {METRIC_CATEGORIES.map((cat) => {
                  const active = metricCategory === cat.id;
                  return (
                    <button
                      key={cat.id}
                      type="button"
                      onClick={() => setMetricCategory(cat.id)}
                      className={`px-2 py-1 rounded-md border text-[11px] font-medium transition ${
                        active
                          ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-300"
                          : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {cat.label}
                    </button>
                  );
                })}
                <button
                  type="button"
                  onClick={() => setDifferencesOnly((d) => !d)}
                  title="Hide rows where all selected peers are within 3% of each other"
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-[11px] font-semibold transition ${
                    differencesOnly
                      ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <SlidersHorizontal className="w-3 h-3" />
                  Differences Only
                </button>
              </div>
            )}

            {subTab === "performance" && (
              <div className="flex flex-wrap items-center gap-2">
                <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
                  {(["3M", "6M", "1Y"] as const).map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => setPerfPeriod(p)}
                      className={`px-2.5 py-1 rounded-md font-semibold transition ${
                        perfPeriod === p ? "bg-cyan-500/20 text-cyan-200" : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {p}
                    </button>
                  ))}
                </div>
                <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={includeSpy}
                    onChange={(e) => setIncludeSpy(e.target.checked)}
                    className="rounded border-slate-600 bg-slate-900 text-cyan-400 focus:ring-0"
                  />
                  <span>SPY Baseline</span>
                </label>
              </div>
            )}
          </div>

          {/* TAB 1: X-RAY & VERDICT */}
          {subTab === "xray" && (
            <div className="space-y-4">
              {/* Side-by-Side Live Ticker Lab Green Lights & Watch-Outs */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <FlaskConical className="w-4 h-4 text-cyan-400" />
                    <h2 className="text-sm font-bold text-slate-100">
                      Ticker Lab Peer X-Ray (Deterministic Rules)
                    </h2>
                    {labLoading && <Loader2 className="w-3.5 h-3.5 animate-spin text-cyan-400" />}
                  </div>
                  <span className="text-[11px] text-slate-400">
                    Click any metric chip to view Academy guide &amp; healthy ranges
                  </span>
                </div>

                <div className={`grid ${cardGridCols} gap-3`}>
                  {items.map((s, idx) => {
                    const color = COLORS[idx % COLORS.length];
                    const lab = labMap[s.symbol];
                    return (
                      <div
                        key={s.symbol}
                        className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 space-y-2.5 flex flex-col justify-between"
                      >
                        <div className="space-y-2.5">
                          <div className="flex items-center justify-between gap-2 pb-1.5 border-b border-slate-800/80">
                            <button
                              type="button"
                              onClick={() => onSelectStock(s.symbol)}
                              className="inline-flex items-center gap-1.5 text-xs font-bold hover:underline"
                              style={{ color }}
                            >
                              <span className="w-2 h-2 rounded-full" style={{ backgroundColor: color }} />
                              {s.symbol}
                            </button>
                            {onOpenTickerLab && (
                              <button
                                type="button"
                                onClick={() => onOpenTickerLab(s.symbol)}
                                className="text-[10.5px] font-semibold text-cyan-300 hover:underline"
                              >
                                Open Lab &rarr;
                              </button>
                            )}
                          </div>

                          {/* Green Lights */}
                          <div className="space-y-1">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-1">
                              <CheckCircle2 className="w-3 h-3" />
                              Green Lights ({lab?.green_lights?.length ?? 0})
                            </div>
                            {lab && lab.green_lights.length > 0 ? (
                              <ul className="space-y-1 text-[11px] text-slate-300">
                                {lab.green_lights.map((gl, gi) => (
                                  <li key={gi} className="flex items-start gap-1.5 leading-snug">
                                    <span className="mt-1.5 w-1 h-1 rounded-full bg-emerald-400 shrink-0" />
                                    <span>{gl}</span>
                                  </li>
                                ))}
                              </ul>
                            ) : (
                              <div className="text-[11px] text-slate-500">
                                {labLoading ? "Analyzing..." : "No standout green lights flagged."}
                              </div>
                            )}
                          </div>

                          {/* Watch-Outs */}
                          <div className="space-y-1">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1">
                              <AlertTriangle className="w-3 h-3" />
                              Watch-Outs ({lab?.watch_outs?.length ?? 0})
                            </div>
                            {lab && lab.watch_outs.length > 0 ? (
                              <ul className="space-y-1 text-[11px] text-slate-300">
                                {lab.watch_outs.map((wo, wi) => (
                                  <li key={wi} className="flex items-start gap-1.5 leading-snug">
                                    <span className="mt-1.5 w-1 h-1 rounded-full bg-amber-400 shrink-0" />
                                    <span>{wo}</span>
                                  </li>
                                ))}
                              </ul>
                            ) : (
                              <div className="text-[11px] text-slate-500">
                                {labLoading ? "Analyzing..." : "No major quantitative red flags."}
                              </div>
                            )}
                          </div>
                        </div>

                        {/* Graded X-Ray Pills */}
                        {lab && lab.sections.length > 0 && (
                          <div className="pt-2 border-t border-slate-800/80 flex flex-wrap gap-1">
                            {lab.sections
                              .flatMap((sec) => sec.items)
                              .slice(0, 8)
                              .map((it) => (
                                <button
                                  key={it.key}
                                  type="button"
                                  onClick={() =>
                                    onExplainMetric?.({
                                      metricKey: it.key,
                                      metricLabel: it.label,
                                      metricValue: it.display_value,
                                      symbol: s.symbol,
                                    })
                                  }
                                  title={`${it.label}: ${it.display_value} — ${it.explanation}`}
                                  className={`px-1.5 py-0.5 rounded border text-[9.5px] font-medium tabular-nums transition hover:brightness-110 ${labVerdictPillCls(
                                    it.verdict
                                  )}`}
                                >
                                  {it.label.split(" ")[0]} {it.display_value}
                                </button>
                              ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Radar Chart + Gemini Peer Comparison Advisor */}
              <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
                <div className="xl:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="text-sm font-bold text-slate-100">4-Pillar Score Overlay</h2>
                  </div>
                  <p className="text-[11px] text-slate-400">
                    Higher area = stronger overall GARP + Technical profile
                  </p>
                  <div className="h-72 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <RadarChart data={radarData} outerRadius="72%">
                        <PolarGrid stroke="#334155" />
                        <PolarAngleAxis dataKey="pillar" stroke="#cbd5e1" fontSize={12} />
                        <PolarRadiusAxis domain={[0, 100]} stroke="#64748b" fontSize={10} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0f172a",
                            border: "1px solid #334155",
                            borderRadius: "8px",
                            fontSize: "12px",
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: "12px" }} />
                        {items.map((s, idx) => (
                          <Radar
                            key={s.symbol}
                            name={s.symbol}
                            dataKey={s.symbol}
                            stroke={COLORS[idx % COLORS.length]}
                            fill={COLORS[idx % COLORS.length]}
                            fillOpacity={0.18}
                          />
                        ))}
                      </RadarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div id="gemini-peer-advisor" className="xl:col-span-7">
                  {aiReview ? (
                    <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-4 space-y-3">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <Sparkles className="w-4 h-4 text-cyan-400" />
                            <span className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
                              Gemini Peer Comparison Advisor
                            </span>
                            <button
                              type="button"
                              onClick={() => onSelectStock(aiReview.top_pick)}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded border bg-emerald-500/15 border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/25 text-[11px] font-bold transition"
                              title={`Inspect Top Pick ${aiReview.top_pick}`}
                            >
                              <Trophy className="w-3 h-3" />
                              Top Pick: {aiReview.top_pick}
                            </button>
                            {onStagePreBuy && onRemovePreBuy && (
                              <PreBuyPillButton
                                compact
                                symbol={aiReview.top_pick}
                                item={prebuyMap?.[aiReview.top_pick]}
                                onStage={onStagePreBuy}
                                onRemove={onRemovePreBuy}
                              />
                            )}
                            <span className="text-[11px] text-slate-500">
                              {new Date(aiReview.generated_at).toLocaleTimeString()}
                            </span>
                          </div>
                          <h2 className="text-sm font-bold text-slate-100">{aiReview.headline}</h2>
                        </div>

                        <div className="flex items-center gap-2">
                          {aiError && <span className="text-xs text-rose-400">{aiError}</span>}
                          <button
                            type="button"
                            onClick={() => void handleGenerateAi(true)}
                            disabled={aiLoading || selected.length < 2}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50"
                          >
                            <RefreshCw className={`w-3 h-3 ${aiLoading ? "animate-spin" : ""}`} />
                            {aiLoading ? "Comparing..." : "Regenerate"}
                          </button>
                          <button
                            type="button"
                            onClick={() => setAiCollapsed((c) => !c)}
                            className="p-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300"
                            title={aiCollapsed ? "Expand advisor" : "Collapse advisor"}
                          >
                            {aiCollapsed ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                      </div>

                      {!aiCollapsed && (
                        <>
                          <p className="text-xs text-slate-200 leading-relaxed">
                            {aiReview.executive_summary}
                          </p>

                          {aiReview.peer_verdicts.length > 0 && (
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                              {aiReview.peer_verdicts.map((pv) => {
                                const selIdx = selected.indexOf(pv.symbol);
                                const color = COLORS[(selIdx >= 0 ? selIdx : 0) % COLORS.length];
                                const isTop = pv.symbol === aiReview.top_pick;
                                return (
                                  <div
                                    key={pv.symbol}
                                    className={`bg-slate-900/70 border rounded-lg p-3 space-y-1.5 ${
                                      isTop ? "border-emerald-500/40" : "border-slate-800"
                                    }`}
                                  >
                                    <div className="flex items-center justify-between gap-2">
                                      <button
                                        type="button"
                                        onClick={() => onSelectStock(pv.symbol)}
                                        className="inline-flex items-center gap-1.5 font-bold text-xs hover:underline"
                                        style={{ color }}
                                      >
                                        <span
                                          className="w-2 h-2 rounded-full shrink-0"
                                          style={{ backgroundColor: color }}
                                        />
                                        {pv.symbol}
                                      </button>
                                      <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] font-semibold text-slate-300 truncate max-w-[165px]">
                                        {pv.role}
                                      </span>
                                    </div>
                                    <p className="text-xs text-slate-300 leading-relaxed">
                                      {pv.takeaway}
                                    </p>
                                  </div>
                                );
                              })}
                            </div>
                          )}

                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                            <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                              <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
                                Key Differentiators
                              </div>
                              <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                                {aiReview.key_differentiators.map((d, i) => (
                                  <li key={i}>{d}</li>
                                ))}
                              </ul>
                            </div>

                            <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                              <div className="text-[11px] font-bold uppercase tracking-wider text-amber-400">
                                Risks &amp; Tradeoffs
                              </div>
                              <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                                {aiReview.risks_and_tradeoffs.map((r, i) => (
                                  <li key={i}>{r}</li>
                                ))}
                              </ul>
                            </div>
                          </div>
                        </>
                      )}
                    </div>
                  ) : (
                    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 flex flex-col justify-between space-y-4">
                      <div className="flex items-start gap-3">
                        <Sparkles className="w-5 h-5 text-cyan-400 shrink-0 mt-0.5" />
                        <div className="space-y-1">
                          <h2 className="text-sm font-bold text-slate-100">
                            Gemini Peer Comparison Advisor
                          </h2>
                          <p className="text-xs text-slate-400 leading-relaxed">
                            Synthesize valuation multiples, forward growth, balance-sheet quality, active watchlist signals, and technical timing across{" "}
                            <strong className="text-slate-200">
                              {selected.length >= 2 ? selected.join(", ") : "selected peers"}
                            </strong>{" "}
                            to pick the strongest risk-adjusted setup.
                          </p>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800/80">
                        {aiError ? (
                          <span className="text-xs text-rose-400">{aiError}</span>
                        ) : (
                          <span className="text-[11px] text-slate-500">
                            On-demand synthesis cached in local SQLite
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleGenerateAi(false)}
                          disabled={selected.length < 2 || aiLoading}
                          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition"
                        >
                          <Sparkles className={`w-3.5 h-3.5 ${aiLoading ? "animate-spin" : ""}`} />
                          {aiLoading ? "Comparing Peers..." : "Compare with Gemini"}
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: TICKER-LAB-GRADED METRICS MATRIX */}
          {subTab === "matrix" && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
              <div className="px-4 py-2 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                <span className="inline-flex items-center gap-3">
                  <span>Click any metric with <HelpCircle className="w-3 h-3 inline text-slate-500" /> for Academy explanation</span>
                  <span className="hidden sm:inline-flex items-center gap-2">
                    <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-emerald-400 inline-block" /> Strong</span>
                    <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-sky-400 inline-block" /> Fair</span>
                    <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-amber-400 inline-block" /> Caution</span>
                    <span className="text-emerald-300 font-semibold">★ Peer Winner</span>
                  </span>
                </span>
                {differencesOnly && (
                  <span className="text-emerald-300">Showing rows with &gt;3% spread across peers</span>
                )}
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-slate-800 bg-slate-950/60">
                      <th className="py-2.5 px-4 text-slate-400 uppercase text-[10px] tracking-wider w-60">
                        Metric
                      </th>
                      {items.map((s, idx) => (
                        <th key={s.symbol} className="py-2.5 px-4 text-right min-w-[140px]">
                          <div className="inline-flex items-center justify-end gap-1.5">
                            <span
                              className="w-2 h-2 rounded-full shrink-0"
                              style={{ backgroundColor: COLORS[idx % COLORS.length] }}
                            />
                            <button
                              type="button"
                              onClick={() => onSelectStock(s.symbol)}
                              className="font-bold text-sm hover:underline"
                              style={{ color: COLORS[idx % COLORS.length] }}
                            >
                              {s.symbol}
                            </button>
                          </div>
                        </th>
                      ))}
                    </tr>
                  </thead>

                  <tbody className="divide-y divide-slate-800/70">
                    {visibleSections.map((group) => (
                      <React.Fragment key={group.section}>
                        {metricCategory === "all" && (
                          <tr className="bg-slate-950/45">
                            <td
                              colSpan={Math.max(2, items.length + 1)}
                              className="py-1.5 px-4 text-[10px] font-bold uppercase tracking-wider text-cyan-400/90"
                            >
                              {group.heading}
                            </td>
                          </tr>
                        )}

                        {group.section === "scores" && !differencesOnly && (
                          <>
                            <tr className="hover:bg-slate-800/40">
                              <td className="py-1.5 px-4 text-slate-300 font-medium align-middle">
                                AI Memo Rating
                              </td>
                              {items.map((s) => (
                                <td key={s.symbol} className="py-1.5 px-4 text-right align-middle">
                                  <div className="flex justify-end">
                                    <AiRatingBadge
                                      compact
                                      verdict={s.ai_verdict}
                                      conviction={s.ai_conviction}
                                      generatedAt={s.ai_memo_at}
                                      showEmpty
                                    />
                                  </div>
                                </td>
                              ))}
                            </tr>
                            <tr className="hover:bg-slate-800/40">
                              <td className="py-1.5 px-4 text-slate-300 font-medium align-top">
                                Active Signals
                              </td>
                              {items.map((s) => {
                                const bubbles = computeStockBubbles(s);
                                return (
                                  <td key={s.symbol} className="py-1.5 px-4 text-right align-top">
                                    {bubbles.length > 0 ? (
                                      <div className="flex flex-wrap justify-end gap-1">
                                        {bubbles.map((b) => (
                                          <span
                                            key={b.id}
                                            title={b.title}
                                            className={`inline-block px-1.5 py-0.5 rounded border text-[9px] font-bold tracking-tight whitespace-nowrap ${b.cls}`}
                                          >
                                            {b.label}
                                          </span>
                                        ))}
                                      </div>
                                    ) : (
                                      <span className="text-slate-500">—</span>
                                    )}
                                  </td>
                                );
                              })}
                            </tr>
                          </>
                        )}

                        {group.metrics.map((r) => {
                          const vals = items.map((s) => r.getValue(s));
                          const numericVals = vals.filter(
                            (v): v is number => v !== null && v !== undefined && !Number.isNaN(v)
                          );
                          let bestVal: number | null = null;
                          if (r.best && numericVals.length >= 2) {
                            bestVal =
                              r.best === "max"
                                ? Math.max(...numericVals)
                                : Math.min(...numericVals);
                          }

                          return (
                            <tr key={r.label} className="hover:bg-slate-800/40">
                              <td className="py-1.5 px-4">{renderMetricLabel(r)}</td>
                              {items.map((s, idx) => {
                                const v = vals[idx];
                                const isBest =
                                  bestVal !== null &&
                                  v !== null &&
                                  v !== undefined &&
                                  Math.abs(v - bestVal) < 1e-9;
                                const labMetric = r.labKey
                                  ? labMetricLookup[s.symbol]?.[r.labKey]
                                  : undefined;

                                return (
                                  <td
                                    key={s.symbol}
                                    className={`py-1.5 px-4 text-right tabular-nums ${
                                      r.label === "Composite Buy Score"
                                        ? `font-bold ${scoreTextColor(s.composite_score)}`
                                        : isBest
                                        ? "text-emerald-300 font-semibold"
                                        : "text-slate-200"
                                    }`}
                                  >
                                    <span className="inline-flex items-center justify-end gap-1.5">
                                      {isBest && (
                                        <span className="text-[10px] text-emerald-400" title="Best among selected peers">
                                          ★
                                        </span>
                                      )}
                                      <span>{r.format(s)}</span>
                                      {labMetric && (
                                        <span
                                          className={`w-2 h-2 rounded-full shrink-0 ${labVerdictDotCls(
                                            labMetric.verdict
                                          )}`}
                                          title={`Ticker Lab (${labMetric.verdict}): ${labMetric.explanation}`}
                                        />
                                      )}
                                    </span>
                                  </td>
                                );
                              })}
                            </tr>
                          );
                        })}
                      </React.Fragment>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* TAB 3: RELATIVE PERFORMANCE (%) */}
          {subTab === "performance" && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-bold text-slate-100">
                    Normalized Relative Return ({perfPeriod})
                  </h2>
                  <p className="text-[11px] text-slate-400">
                    Cumulative % return indexed to 0% on the first aligned trading day in the window
                  </p>
                </div>

                {/* Period Return Strip */}
                <div className="flex flex-wrap items-center gap-2 tabular-nums">
                  {selected.map((sym, idx) => {
                    const ret = perfSeries.returns[sym];
                    const spyRet = includeSpy ? perfSeries.returns["SPY"] : undefined;
                    const spread =
                      ret != null && spyRet != null && sym !== "SPY" ? ret - spyRet : null;
                    return (
                      <div
                        key={sym}
                        className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs flex items-center gap-1.5"
                      >
                        <span
                          className="w-2 h-2 rounded-full"
                          style={{ backgroundColor: COLORS[idx % COLORS.length] }}
                        />
                        <span className="font-bold text-slate-200">{sym}</span>
                        <span
                          className={`font-semibold ${
                            ret == null
                              ? "text-slate-500"
                              : ret >= 0
                              ? "text-emerald-400"
                              : "text-rose-400"
                          }`}
                        >
                          {ret != null ? `${ret >= 0 ? "+" : ""}${ret.toFixed(1)}%` : "—"}
                        </span>
                        {spread != null && (
                          <span className="text-[10px] text-slate-400">
                            ({spread >= 0 ? "+" : ""}
                            {spread.toFixed(1)} vs SPY)
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {perfLoading && perfSeries.chartData.length === 0 ? (
                <div className="h-80 flex items-center justify-center gap-2 text-xs text-slate-400">
                  <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
                  Loading {perfPeriod} price histories...
                </div>
              ) : perfSeries.chartData.length < 2 ? (
                <div className="h-80 flex items-center justify-center text-xs text-slate-500">
                  Not enough overlapping historical price data for {perfPeriod}.
                </div>
              ) : (
                <div className="h-80 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={perfSeries.chartData} margin={{ top: 10, right: 16, left: 0, bottom: 5 }}>
                      <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                      <XAxis
                        dataKey="date"
                        stroke="#64748b"
                        fontSize={11}
                        minTickGap={28}
                      />
                      <YAxis
                        stroke="#64748b"
                        fontSize={11}
                        tickFormatter={(v) => `${Number(v) >= 0 ? "+" : ""}${Number(v).toFixed(0)}%`}
                        width={54}
                      />
                      <ReferenceLine y={0} stroke="#475569" strokeDasharray="4 4" />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0f172a",
                          border: "1px solid #334155",
                          borderRadius: "8px",
                          fontSize: "12px",
                        }}
                        formatter={(val: unknown, name: unknown) => {
                          const num = Number(val);
                          return [
                            `${num >= 0 ? "+" : ""}${num.toFixed(2)}%`,
                            String(name),
                          ];
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: "12px" }} />
                      {selected.map((sym, idx) => (
                        <Line
                          key={sym}
                          type="monotone"
                          dataKey={sym}
                          stroke={COLORS[idx % COLORS.length]}
                          strokeWidth={2}
                          dot={false}
                          connectNulls
                        />
                      ))}
                      {includeSpy && !selected.includes("SPY") && (
                        <Line
                          type="monotone"
                          dataKey="SPY"
                          name="SPY (Benchmark)"
                          stroke="#94a3b8"
                          strokeWidth={1.75}
                          strokeDasharray="5 4"
                          dot={false}
                          connectNulls
                        />
                      )}
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
