import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  GitCompare,
  Layers,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trophy,
  X,
} from "lucide-react";
import {
  Legend,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import { api } from "../api";
import { AiRatingBadge } from "../components/AiRatingBadge";
import { daysUntil } from "../components/CatalystsPanel";
import { PreBuyPillButton } from "../components/PreBuyPillButton";
import { SectorHeatmap } from "../components/SectorHeatmap";
import type { MarketAssetItem, PeerCompareAiResponse, PreBuyItem, PreBuyStage, StockSummary } from "../types";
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
}

const COLORS = ["#22d3ee", "#10b981", "#f59e0b", "#c084fc"];

type PeerLens = "score" | "value" | "growth" | "dividend";
type MetricCategory = "all" | "scores" | "valuation" | "growth" | "health" | "technicals";
type MetricSection = Exclude<MetricCategory, "all">;

const PEER_LENSES: { id: PeerLens; label: string }[] = [
  { id: "score", label: "Top Buy Score" },
  { id: "value", label: "Best Value (PEG)" },
  { id: "growth", label: "Fastest Growth" },
  { id: "dividend", label: "Top Dividend" },
];

const METRIC_CATEGORIES: { id: MetricCategory; label: string; heading: string }[] = [
  { id: "all", label: "All Metrics", heading: "All Metrics" },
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
  const r = 0.10;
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
  const [sectors, setSectors] = useState<MarketAssetItem[]>([]);
  const [selectedSector, setSelectedSector] = useState<string | null>(null);
  const [showSectorBrowser, setShowSectorBrowser] = useState(false);
  const [activeLens, setActiveLens] = useState<PeerLens | null>("score");
  const [metricCategory, setMetricCategory] = useState<MetricCategory>("all");
  const [sectorSearch, setSectorSearch] = useState("");
  const [sectorSort, setSectorSort] = useState<"score" | "alpha">("score");
  const [customTicker, setCustomTicker] = useState("");
  const [items, setItems] = useState<StockSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [aiReview, setAiReview] = useState<PeerCompareAiResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);
  const [aiCollapsed, setAiCollapsed] = useState(false);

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

  useEffect(() => {
    if (selected.length === 0) {
      setItems([]);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    api
      .compareStocks(selected)
      .then((res) => {
        if (active) setItems(res);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to compare tickers");
      })
      .finally(() => {
        if (active) setLoading(false);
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

  const handleGenerateAi = async (forceRefresh = false) => {
    if (selected.length < 2) return;
    const reqKey = selected.join(",");
    const reqSyms = [...selected];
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
        getValue: (s) => s.valuation_score,
        format: (s) => fmtNum(s.valuation_score, 1),
        best: "max",
      },
      {
        label: "Growth Pillar",
        category: "scores",
        getValue: (s) => s.growth_score,
        format: (s) => fmtNum(s.growth_score, 1),
        best: "max",
      },
      {
        label: "Health Pillar",
        category: "scores",
        getValue: (s) => s.health_score,
        format: (s) => fmtNum(s.health_score, 1),
        best: "max",
      },
      {
        label: "Technical Pillar",
        category: "scores",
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
        getValue: (s) => (s.pe_fwd && s.pe_fwd > 0 ? s.pe_fwd : null),
        format: (s) => fmtNum(s.pe_fwd, 1, "x"),
        best: "min",
      },
      {
        label: "Forward PEG",
        category: "valuation",
        getValue: (s) => (s.peg_fwd && s.peg_fwd > 0 ? s.peg_fwd : null),
        format: (s) => fmtNum(s.peg_fwd, 2),
        best: "min",
      },
      {
        label: "Price / Cash Flow",
        category: "valuation",
        getValue: (s) => (s.price_to_cf && s.price_to_cf > 0 ? s.price_to_cf : null),
        format: (s) => fmtNum(s.price_to_cf, 1, "x"),
        best: "min",
      },
      {
        label: "Dividend Yield (FWD)",
        category: "valuation",
        getValue: (s) => s.yield_fwd,
        format: (s) => fmtPct(s.yield_fwd),
        best: "max",
      },
      {
        label: "EPS Growth (FWD)",
        category: "growth",
        getValue: (s) => s.eps_growth_fwd,
        format: (s) => fmtPct(s.eps_growth_fwd),
        best: "max",
      },
      {
        label: "Revenue Growth (FWD)",
        category: "growth",
        getValue: (s) => s.revenue_fwd,
        format: (s) => fmtPct(s.revenue_fwd),
        best: "max",
      },
      {
        label: "EBITDA Growth (FWD)",
        category: "growth",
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
        getValue: (s) => s.perf_3m,
        format: (s) => fmtPct(s.perf_3m, true),
        best: "max",
      },
      {
        label: "3Y Performance",
        category: "growth",
        getValue: (s) => s.perf_3y,
        format: (s) => fmtPct(s.perf_3y, true),
        best: "max",
      },
      {
        label: "Debt / FCF",
        category: "health",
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
        getValue: (s) => s.lt_debt_to_cap,
        format: (s) => fmtPct(s.lt_debt_to_cap),
        best: "min",
      },
      {
        label: "Total Cash",
        category: "health",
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
        getValue: (s) => s.rsi_14,
        format: (s) => fmtNum(s.rsi_14, 1),
      },
      {
        label: "MA Trend (50 vs 200)",
        category: "technicals",
        getValue: () => null,
        format: (s) => getMaTrend(s),
      },
      {
        label: "MACD Signal",
        category: "technicals",
        getValue: () => null,
        format: (s) => getMacdSignal(s),
      },
      {
        label: "Price vs SMA 50 / 200",
        category: "technicals",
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

  const visibleSections = useMemo(() => {
    const order: MetricSection[] = ["scores", "valuation", "growth", "health", "technicals"];
    const targetSections = metricCategory === "all" ? order : [metricCategory];
    return targetSections.map((sec) => ({
      section: sec,
      heading: METRIC_CATEGORIES.find((c) => c.id === sec)?.heading ?? sec,
      metrics: rows.filter((r) => r.category === sec),
    }));
  }, [rows, metricCategory]);

  const scrollToAdvisor = () => {
    document.getElementById("gemini-peer-advisor")?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <div className="space-y-4">
      {/* Compact Top Toolbar */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <GitCompare className="w-4 h-4 text-cyan-400" />
            <h1 className="text-base font-bold text-slate-100">Comparison Tool</h1>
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
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setShowSectorBrowser((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] font-medium transition ${
                showSectorBrowser || selectedSector
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                  : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
              }`}
            >
              <Layers className="w-3 h-3" />
              Browse by Sector
            </button>

            <span className="h-4 w-px bg-slate-800 mx-0.5 hidden sm:inline-block" />

            {PEER_LENSES.map((lens) => {
              const isActive = activeLens === lens.id;
              return (
                <button
                  key={lens.id}
                  onClick={() => applyLens(lens.id)}
                  className={`px-2.5 py-1 rounded-md border text-[11px] transition ${
                    isActive
                      ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-300 font-medium"
                      : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                  }`}
                >
                  {lens.label}
                </button>
              );
            })}

            <span className="h-4 w-px bg-slate-800 mx-0.5 hidden sm:inline-block" />

            {aiReview ? (
              <button
                type="button"
                onClick={scrollToAdvisor}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border bg-emerald-500/15 border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/25 text-[11px] font-semibold transition"
                title="Jump to Gemini Peer Comparison Advisor"
              >
                <Trophy className="w-3 h-3" />
                Top Pick: {aiReview.top_pick}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => {
                  handleGenerateAi(false);
                  scrollToAdvisor();
                }}
                disabled={selected.length < 2 || aiLoading}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-[11px] font-semibold disabled:opacity-50 transition"
              >
                <Sparkles className={`w-3 h-3 ${aiLoading ? "animate-spin" : ""}`} />
                {aiLoading ? "Comparing..." : "Compare with Gemini"}
              </button>
            )}
          </div>
        </div>

        {/* Peer Chips & Quick Adder */}
        <div className="flex flex-wrap items-center gap-2">
          {selected.map((sym, idx) => (
            <div
              key={sym}
              className="inline-flex items-center gap-2 px-3 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs font-semibold"
            >
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: COLORS[idx % COLORS.length] }}
              />
              <span className="text-slate-100">{sym}</span>
              {selected.length > 1 && (
                <button
                  onClick={() => removeSymbol(sym)}
                  className="text-slate-500 hover:text-rose-400"
                  title={`Remove ${sym}`}
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          ))}

          {selected.length < 4 && (
            <div className="flex flex-wrap items-center gap-2">
              <select
                value=""
                onChange={(e) => {
                  if (e.target.value) addSymbol(e.target.value);
                }}
                className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-200"
              >
                <option value="">
                  {selectedSector
                    ? `+ Add from ${selectedSector} (${dropdownPool.length})...`
                    : `+ Add from Screening Room (${dropdownPool.length})...`}
                </option>
                {dropdownPool.map((w) => (
                  <option key={w.symbol} value={w.symbol}>
                    {w.symbol}
                    {w.name && w.name !== w.symbol ? ` — ${w.name}` : ""}
                    {!selectedSector && w.sector ? ` (${w.sector})` : ""}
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
                  placeholder="Any ticker..."
                  className="w-28 px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-cyan-500"
                />
                <button
                  type="submit"
                  className="p-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-300"
                  title="Add ticker"
                >
                  <Plus className="w-3.5 h-3.5" />
                </button>
              </form>
            </div>
          )}
        </div>
      </div>

      {/* Collapsible Sector Heatmap & Sector Universe Picker */}
      {showSectorBrowser && (
        <div className="space-y-3">
          <SectorHeatmap
            sectors={sectors}
            selectedSector={selectedSector}
            onSelectSector={handleSelectSector}
          />

          {selectedSector && (
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold text-slate-200">
                    {selectedSector} Universe ({sectorPool.length} stocks)
                  </span>
                  <span className="text-[11px] text-slate-400">
                    Click any ticker to toggle (max 4; 5th replaces last)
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
                      className="w-40 pl-7 pr-2.5 py-1 rounded-md bg-slate-950 border border-slate-700 text-[11px] text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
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
                <div className="py-3 text-xs text-slate-500">
                  No matching tickers in {selectedSector}.
                </div>
              ) : (
                <div className="max-h-36 overflow-y-auto flex flex-wrap gap-1.5 pt-1 pr-1">
                  {filteredSectorPool.map((w) => {
                    const selectedIdx = selected.indexOf(w.symbol);
                    const isSelected = selectedIdx !== -1;
                    const scoreRounded =
                      w.composite_score != null ? Math.round(w.composite_score) : null;
                    const title = `${w.symbol}${w.name ? ` — ${w.name}` : ""}${
                      scoreRounded != null ? ` (Score: ${scoreRounded})` : ""
                    }${w.signal_tier ? ` · ${w.signal_tier}` : ""}`;
                    return (
                      <button
                        key={w.symbol}
                        type="button"
                        onClick={() => toggleSectorSymbol(w.symbol)}
                        title={title}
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

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="py-14 text-center text-sm text-slate-400">Loading peer comparison...</div>
      ) : (
        <div
          className={`space-y-5 transition-opacity ${
            loading ? "opacity-75" : "opacity-100"
          }`}
        >
          {/* Full-Width Side-by-Side Comparison Matrix Centerpiece */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-slate-100">Side-by-Side Metrics</h2>
                {loading && (
                  <span className="text-[11px] text-cyan-400 animate-pulse">Refreshing...</span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1">
                {METRIC_CATEGORIES.map((cat) => {
                  const active = metricCategory === cat.id;
                  return (
                    <button
                      key={cat.id}
                      type="button"
                      onClick={() => setMetricCategory(cat.id)}
                      className={`px-2.5 py-1 rounded-md border text-[11px] font-medium transition ${
                        active
                          ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-300"
                          : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {cat.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead>
                  <tr className="border-b border-slate-800 bg-slate-950/60">
                    <th className="py-3.5 px-4 text-slate-400 uppercase text-[10px] tracking-wider align-bottom w-56">
                      Metric
                    </th>
                    {items.map((s, idx) => {
                      const up = (s.change_pct ?? 0) >= 0;
                      return (
                        <th key={s.symbol} className="py-3.5 px-4 text-right align-top min-w-[155px]">
                          <div className="flex items-center justify-end gap-1.5">
                            <span
                              className="w-2 h-2 rounded-full shrink-0"
                              style={{ backgroundColor: COLORS[idx % COLORS.length] }}
                            />
                            <button
                              onClick={() => onSelectStock(s.symbol)}
                              className="font-bold text-base hover:underline"
                              style={{ color: COLORS[idx % COLORS.length] }}
                            >
                              {s.symbol}
                            </button>
                          </div>
                          {s.sector && (
                            <div className="text-[10px] text-slate-500 font-normal truncate max-w-[170px] ml-auto">
                              {s.sector}
                            </div>
                          )}
                          <div className="mt-1.5 flex items-baseline justify-end gap-1.5 tabular-nums">
                            <span className="text-sm font-bold text-slate-100">
                              {fmtPrice(s.price)}
                            </span>
                            <span className={`text-[11px] font-semibold ${up ? "text-emerald-400" : "text-rose-400"}`}>
                              {fmtPct(s.change_pct, true)}
                            </span>
                          </div>
                          <div className="mt-1.5 flex items-center justify-end gap-1.5 flex-wrap">
                            {ownedSymbols?.has(s.symbol) && (
                              <span className="px-1.5 py-0.2 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-[9px] font-bold">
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
                            <span className={`text-xs font-bold tabular-nums ${scoreTextColor(s.composite_score)}`}>
                              {s.composite_score != null ? s.composite_score.toFixed(1) : "—"}
                            </span>
                            <span
                              className={`inline-block px-2 py-0.5 rounded border text-[10px] font-semibold ${tierStyle(
                                s.signal_tier
                              )}`}
                            >
                              {s.signal_tier || "—"}
                            </span>
                          </div>
                        </th>
                      );
                    })}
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

                      {group.section === "scores" && (
                        <>
                          <tr className="hover:bg-slate-800/40">
                            <td className="py-2.5 px-4 text-slate-300 font-medium align-top">
                              AI Memo Rating
                            </td>
                            {items.map((s) => (
                              <td key={s.symbol} className="py-2.5 px-4 text-right align-top">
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
                            <td className="py-2.5 px-4 text-slate-300 font-medium align-top">
                              Active Signals
                            </td>
                            {items.map((s) => {
                              const bubbles = computeStockBubbles(s);
                              return (
                                <td key={s.symbol} className="py-2.5 px-4 text-right align-top">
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
                            <td className="py-2.5 px-4 text-slate-300 font-medium">{r.label}</td>
                            {items.map((s, idx) => {
                              const v = vals[idx];
                              const isBest =
                                bestVal !== null &&
                                v !== null &&
                                v !== undefined &&
                                Math.abs(v - bestVal) < 1e-9;
                              return (
                                <td
                                  key={s.symbol}
                                  className={`py-2.5 px-4 text-right tabular-nums ${
                                    r.label === "Composite Buy Score"
                                      ? `font-bold ${scoreTextColor(s.composite_score)}`
                                      : isBest
                                      ? "text-emerald-400 font-semibold"
                                      : "text-slate-200"
                                  }`}
                                >
                                  {r.format(s)}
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

          {/* Visuals & Gemini Advisor Underneath */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
            {/* Radar Chart (5 cols) */}
            <div className="xl:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-bold text-slate-100">4-Pillar Score Overlay</h2>
              </div>
              <p className="text-[11px] text-slate-400">
                Higher area = stronger overall GARP + Technical profile
              </p>
              <div className="h-80 w-full">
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

            {/* Gemini Peer Comparison Advisor (7 cols) */}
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
                        onClick={() => handleGenerateAi(true)}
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
                        {aiCollapsed ? (
                          <ChevronDown className="w-3.5 h-3.5" />
                        ) : (
                          <ChevronUp className="w-3.5 h-3.5" />
                        )}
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
                        Includes any matching Portfolio positions and active signals
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => handleGenerateAi(false)}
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
    </div>
  );
};
