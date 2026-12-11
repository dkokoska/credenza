import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  ArrowUp,
  BarChart3,
  Briefcase,
  Calculator,
  Calendar,
  CheckCircle2,
  ExternalLink,
  Eye,
  EyeOff,
  Pencil,
  Plus,
  Radar,
  RefreshCw,
  Save,
  ShieldAlert,
  Sparkles,
  Target,
  X,
  Youtube,
} from "lucide-react";
import { api } from "../api";
import { AiRatingBadge, hasQuantAiDivergence } from "../components/AiRatingBadge";
import { AiStockMemoCard } from "../components/AiStockMemoCard";
import { AnalystTargetsCard } from "../components/AnalystTargetsCard";
import { CandlestickChart } from "../components/CandlestickChart";
import { CatalystsPanel, daysUntil } from "../components/CatalystsPanel";
import { CompanyProfileCard } from "../components/CompanyProfileCard";
import { DurabilityCycleCard } from "../components/DurabilityCycleCard";
import { FairValueCalculator } from "../components/FairValueCalculator";
import { FinancialsTrendCard } from "../components/FinancialsTrendCard";
import { PreBuyPillButton } from "../components/PreBuyPillButton";
import { PriceTargetCard } from "../components/PriceTargetCard";
import { QuickHoldingModal } from "../components/QuickHoldingModal";
import { ScoreBreakdown } from "../components/ScoreBreakdown";
import { ScoreHistoryCard } from "../components/ScoreHistoryCard";
import { SecFilingsAndCallCard } from "../components/SecFilingsAndCallCard";
import { SectorPeersCard } from "../components/SectorPeersCard";
import { StockInsiderCard } from "../components/StockInsiderCard";
import { TechnicalLevelsGrid } from "../components/TechnicalLevelsGrid";
import { TechnicalOverviewCard } from "../components/TechnicalOverviewCard";
import type {
  CatalystsResponse,
  OfficialYouTubeChannelResponse,
  PortfolioHoldingItem,
  PreBuyItem,
  PreBuyStage,
  StockDetailResponse,
  StockDurabilityResponse,
  StockMemoResponse,
  StockSummary,
  SymbolEntryGuard,
  YouTubeAnalysis,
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
  symbol: string;
  backLabel?: string;
  holding?: PortfolioHoldingItem;
  prebuyItem?: PreBuyItem;
  watchlist?: StockSummary[];
  refreshVersion?: number;
  priceRefreshVersion?: number;
  onBack: () => void;
  onWatchlistChanged: () => void;
  onSelectStock?: (symbol: string) => void;
  onCompareSymbols?: (symbols: string[]) => void;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onStageAndAutoPlan?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSetPreBuyTargetEntry?: (symbol: string, targetEntry: number) => Promise<void> | void;
  onUpdatePreBuyPlan?: (
    symbol: string,
    patch: {
      target_entry?: number | null;
      stop_loss?: number | null;
      price_target?: number | null;
      planned_amount?: number | null;
      notes?: string;
    }
  ) => Promise<void> | void;
  onOpenPreBuyPad?: () => void;
  onPortfolioChanged?: () => Promise<void> | void;
}

type DetailTab = "overview" | "technicals" | "valuation" | "catalysts";

export const StockDetailPage: React.FC<Props> = ({
  symbol,
  backLabel = "Home",
  holding,
  prebuyItem,
  watchlist = [],
  refreshVersion = 0,
  priceRefreshVersion = 0,
  onBack,
  onWatchlistChanged,
  onSelectStock,
  onCompareSymbols,
  onStagePreBuy,
  onStageAndAutoPlan,
  onRemovePreBuy,
  onSetPreBuyTargetEntry,
  onUpdatePreBuyPlan,
  onOpenPreBuyPad,
  onPortfolioChanged,
}) => {
  const headerRef = useRef<HTMLDivElement | null>(null);
  const mountedRef = useRef(true);
  const detailReqIdRef = useRef(0);
  const prevRefreshVerRef = useRef(refreshVersion);
  const prevPriceRefreshVerRef = useRef(priceRefreshVersion);
  const [showStickyBar, setShowStickyBar] = useState(false);
  const [detailTab, setDetailTab] = useState<DetailTab>("overview");
  const [period, setPeriod] = useState("1Y");
  const [detail, setDetail] = useState<StockDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notes, setNotes] = useState("");
  const [savingNotes, setSavingNotes] = useState(false);
  const [notesSaved, setNotesSaved] = useState(false);
  const [notesError, setNotesError] = useState<string | null>(null);
  const [togglingWatchlist, setTogglingWatchlist] = useState(false);
  const [fairValuePrice, setFairValuePrice] = useState<number | null>(null);
  const [catalysts, setCatalysts] = useState<CatalystsResponse | null>(null);
  const [catalystsLoading, setCatalystsLoading] = useState(false);
  const [catalystsSettled, setCatalystsSettled] = useState(false);
  const [ytMentions, setYtMentions] = useState<YouTubeAnalysis[]>([]);
  const [officialYoutube, setOfficialYoutube] = useState<OfficialYouTubeChannelResponse | null>(null);
  const [durability, setDurability] = useState<StockDurabilityResponse | null>(null);
  const [durabilityLoading, setDurabilityLoading] = useState(false);
  const [plotModelTargets, setPlotModelTargets] = useState(false);
  const [holdingModalOpen, setHoldingModalOpen] = useState(false);
  const [cachedMemo, setCachedMemo] = useState<StockMemoResponse | null>(null);
  const [editingPreBuy, setEditingPreBuy] = useState(false);
  const [pbEntry, setPbEntry] = useState("");
  const [pbStop, setPbStop] = useState("");
  const [pbTarget, setPbTarget] = useState("");
  const [pbPlanned, setPbPlanned] = useState("");
  const [pbNotes, setPbNotes] = useState("");
  const [savingPreBuy, setSavingPreBuy] = useState(false);
  const [symbolGuard, setSymbolGuard] = useState<SymbolEntryGuard | null>(null);
  const [autoStagingGuard, setAutoStagingGuard] = useState(false);
  const guardReqIdRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadDetail = async (p: string) => {
    const reqId = ++detailReqIdRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getStockDetail(symbol, p);
      if (!mountedRef.current || detailReqIdRef.current !== reqId) return;
      setDetail(res);
      setNotes(res.stock.notes || "");
    } catch (err) {
      if (!mountedRef.current || detailReqIdRef.current !== reqId) return;
      setError(err instanceof Error ? err.message : "Failed to load ticker");
    } finally {
      if (mountedRef.current && detailReqIdRef.current === reqId) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    setDetailTab("overview");
    setFairValuePrice(null);
    setCachedMemo(null);
    setEditingPreBuy(false);
    setShowStickyBar(false);
    setOfficialYoutube(null);
    setSymbolGuard(null);
  }, [symbol]);

  useEffect(() => {
    const isBench = detail?.stock?.is_benchmark === 1;
    if (isBench) {
      setSymbolGuard(null);
      return;
    }
    const reqId = ++guardReqIdRef.current;
    api
      .getTacticalSignals({ symbol, limit: 1, liveMarkets: false })
      .then((res) => {
        if (mountedRef.current && guardReqIdRef.current === reqId) {
          setSymbolGuard(res.symbol_guard ?? null);
        }
      })
      .catch(() => {
        if (mountedRef.current && guardReqIdRef.current === reqId) {
          setSymbolGuard(null);
        }
      });
  }, [symbol, refreshVersion, detail?.stock?.is_benchmark]);

  useEffect(() => {
    if (!catalystsSettled) return;
    let active = true;
    api
      .getOfficialYouTube(symbol, catalysts?.company_profile?.website ?? null)
      .then((res) => {
        if (active && mountedRef.current) setOfficialYoutube(res);
      })
      .catch(() => {
        if (active && mountedRef.current) setOfficialYoutube(null);
      });
    return () => {
      active = false;
    };
  }, [symbol, catalystsSettled, catalysts?.company_profile?.website]);

  useEffect(() => {
    const el = headerRef.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const obs = new IntersectionObserver(
      ([entry]) => {
        setShowStickyBar(!entry.isIntersecting);
      },
      { rootMargin: "-56px 0px 0px 0px", threshold: 0 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, [symbol, Boolean(detail)]);

  useEffect(() => {
    loadDetail(period);
  }, [symbol, period]);

  useEffect(() => {
    if (prevRefreshVerRef.current === refreshVersion) return;
    prevRefreshVerRef.current = refreshVersion;
    loadDetail(period);
    api
      .getCatalysts(symbol, true)
      .then((res) => {
        if (mountedRef.current) setCatalysts(res);
      })
      .catch(() => {});
    api
      .getDurability(symbol, true)
      .then((res) => {
        if (mountedRef.current) setDurability(res);
      })
      .catch(() => {});
  }, [refreshVersion]);

  useEffect(() => {
    if (prevPriceRefreshVerRef.current === priceRefreshVersion) return;
    prevPriceRefreshVerRef.current = priceRefreshVersion;
    loadDetail(period);
  }, [priceRefreshVersion]);

  useEffect(() => {
    let active = true;
    setCatalystsLoading(true);
    setCatalystsSettled(false);
    setCatalysts(null);
    setYtMentions([]);
    setDurabilityLoading(true);
    setDurability(null);
    api
      .getDurability(symbol)
      .then((res) => {
        if (active && mountedRef.current) {
          setDurability(res);
          if (res.price_target) {
            const existing = watchlist.find((w) => w.symbol === symbol);
            const ptChanged =
              !existing ||
              !existing.cycle_risk_level ||
              existing.model_base_target !== res.price_target.base_target ||
              existing.durability_score !== res.durability_score;
            if (ptChanged) {
              onWatchlistChanged();
            }
          }
        }
      })
      .catch(() => {
        if (active && mountedRef.current) setDurability(null);
      })
      .finally(() => {
        if (active && mountedRef.current) setDurabilityLoading(false);
      });
    api
      .getCatalysts(symbol)
      .then((res) => {
        if (active && mountedRef.current) setCatalysts(res);
      })
      .catch(() => {
        if (active && mountedRef.current) setCatalysts(null);
      })
      .finally(() => {
        if (active && mountedRef.current) {
          setCatalystsLoading(false);
          setCatalystsSettled(true);
        }
      });
    api
      .getYouTubeAnalysesForStock(symbol)
      .then((res) => {
        if (active && mountedRef.current) setYtMentions(res);
      })
      .catch(() => {
        if (active && mountedRef.current) setYtMentions([]);
      });
    return () => {
      active = false;
    };
  }, [symbol]);

  const handleRefreshDurability = async () => {
    setDurabilityLoading(true);
    try {
      const res = await api.getDurability(symbol, true);
      if (mountedRef.current) {
        setDurability(res);
        if (res.price_target) {
          onWatchlistChanged();
        }
      }
    } catch {
      // non-fatal
    } finally {
      if (mountedRef.current) setDurabilityLoading(false);
    }
  };

  const handleRefreshTicker = async () => {
    setRefreshing(true);
    try {
      await api.refreshSingleStock(symbol);
      if (!mountedRef.current) return;
      await Promise.all([
        loadDetail(period),
        api
          .getCatalysts(symbol, true)
          .then((res) => {
            if (mountedRef.current) setCatalysts(res);
          })
          .catch(() => {}),
        api
          .getDurability(symbol, true)
          .then((res) => {
            if (mountedRef.current) setDurability(res);
          })
          .catch(() => {}),
      ]);
      if (mountedRef.current) onWatchlistChanged();
    } catch {
      if (mountedRef.current) await loadDetail(period);
    } finally {
      if (mountedRef.current) setRefreshing(false);
    }
  };

  const handleSaveNotes = async () => {
    setSavingNotes(true);
    setNotesSaved(false);
    setNotesError(null);
    try {
      await api.saveNotes(symbol, notes);
      setNotesSaved(true);
      setTimeout(() => setNotesSaved(false), 2500);
    } catch (err) {
      setNotesError(err instanceof Error ? err.message : "Failed to save notes");
    } finally {
      setSavingNotes(false);
    }
  };

  const handleToggleWatchlist = async () => {
    if (!detail || togglingWatchlist) return;
    setTogglingWatchlist(true);
    try {
      const currentlyIn = detail.stock.in_watchlist === 1;
      if (currentlyIn) {
        await api.removeFromWatchlist(detail.stock.symbol);
        setDetail((prev) =>
          prev ? { ...prev, stock: { ...prev.stock, in_watchlist: 0 } } : prev
        );
      } else {
        const updated = await api.addToWatchlist(detail.stock.symbol);
        setDetail((prev) => (prev ? { ...prev, stock: updated } : prev));
      }
      onWatchlistChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update watchlist status");
    } finally {
      setTogglingWatchlist(false);
    }
  };

  const headerBubbles = useMemo(() => {
    if (!detail) return [];
    const merged: StockSummary = {
      ...detail.stock,
      bb_squeeze: detail.technical_overview?.bb_squeeze ?? detail.stock.bb_squeeze,
    };
    return computeStockBubbles(merged);
  }, [detail]);

  const peerStocks = useMemo(() => {
    if (!detail || watchlist.length === 0) return [];
    const curSym = detail.stock.symbol;
    const curSec = canonicalSector(detail.stock.sector);
    const pool = curSec
      ? watchlist.filter((w) => w.symbol !== curSym && canonicalSector(w.sector) === curSec)
      : watchlist.filter((w) => w.symbol !== curSym);
    return [...pool]
      .sort(
        (a, b) =>
          (b.composite_score ?? -1) - (a.composite_score ?? -1) ||
          a.symbol.localeCompare(b.symbol)
      )
      .slice(0, 3);
  }, [detail, watchlist]);

  if (loading && !detail) {
    return (
      <div className="py-16 text-center text-sm text-slate-400">
        Loading analysis and historical chart for <span className="font-bold text-slate-200">{symbol}</span>...
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="space-y-4">
        <button
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-xs text-cyan-400 hover:text-cyan-300"
        >
          <ArrowLeft className="w-4 h-4" /> Back to {backLabel}
        </button>
        <div className="p-6 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-300">
          {error || "Ticker not found"}
        </div>
      </div>
    );
  }

  const s = detail.stock;
  const displayName = catalysts?.company_profile?.company_name || s.name;
  const aiVerdict = cachedMemo?.verdict ?? s.ai_verdict;
  const aiConviction = cachedMemo?.conviction ?? s.ai_conviction;
  const aiDiverges = hasQuantAiDivergence(s.signal_tier, aiVerdict);
  const up = (s.change_pct ?? 0) >= 0;
  const has52wRange =
    s.price != null &&
    s.week52_low != null &&
    s.week52_high != null &&
    s.week52_high > s.week52_low;
  const rangePct = has52wRange
    ? Math.max(
        0,
        Math.min(100, (((s.price as number) - (s.week52_low as number)) / ((s.week52_high as number) - (s.week52_low as number))) * 100)
      )
    : 0;
  const offHighPct =
    s.price != null && s.week52_high != null && s.week52_high > 0
      ? ((s.price - s.week52_high) / s.week52_high) * 100
      : null;

  const nextEarningsDate = catalysts?.next_earnings_date || s.next_earnings_date;
  const earnDays = daysUntil(nextEarningsDate);
  const watchouts: Array<{ id: string; label: string; tone: "rose" | "amber"; title: string }> = [];
  if (earnDays !== null && earnDays >= 0 && earnDays <= 7) {
    watchouts.push({
      id: "earnings",
      label: `Earnings in ${earnDays}d`,
      tone: earnDays <= 2 ? "rose" : "amber",
      title: `Upcoming quarterly earnings on ${nextEarningsDate}`,
    });
  }
  if (s.rsi_14 != null && s.rsi_14 > 72) {
    watchouts.push({
      id: "rsi",
      label: `Overbought RSI ${s.rsi_14.toFixed(1)}`,
      tone: "amber",
      title: "14-day RSI above 72 signals stretched short-term momentum",
    });
  }
  const extFrom50Pct =
    detail.technical_overview?.ext_from_sma50_pct ??
    (s.price != null && s.sma_50 != null && s.sma_50 > 0
      ? (s.price - s.sma_50) / s.sma_50
      : null);
  if (extFrom50Pct != null && extFrom50Pct >= 0.18) {
    const atrExt = detail.technical_overview?.ext_from_sma50_atr;
    watchouts.push({
      id: "extended_50d",
      label: `Extended +${(extFrom50Pct * 100).toFixed(0)}% vs 50D`,
      tone: "amber",
      title: `Price is ${(extFrom50Pct * 100).toFixed(1)}% above 50D SMA${
        atrExt != null ? ` (${atrExt.toFixed(1)} ATR)` : ""
      } — avoid chasing breakouts`,
    });
  }
  if (s.debt_to_fcf != null && s.debt_to_fcf > 5) {
    watchouts.push({
      id: "debt",
      label: `High Debt/FCF ${s.debt_to_fcf.toFixed(1)}x`,
      tone: "rose",
      title: "Total debt exceeds 5x Free Cash Flow",
    });
  }
  if (s.short_interest != null && s.short_interest >= 0.1) {
    watchouts.push({
      id: "short",
      label: `Short Int ${(s.short_interest * 100).toFixed(1)}%`,
      tone: "rose",
      title: "Elevated short interest >= 10% of float",
    });
  }
  if (offHighPct != null && offHighPct <= -35) {
    watchouts.push({
      id: "drawdown",
      label: `Deep Drawdown (${offHighPct.toFixed(0)}%)`,
      tone: "amber",
      title: "Trading >= 35% below 52-week high",
    });
  }
  if (aiVerdict === "Avoid") {
    watchouts.push({
      id: "ai_avoid",
      label: "AI Memo: Avoid",
      tone: "rose",
      title: "Cached Gemini Investment Memo recommends Avoid",
    });
  } else if (aiDiverges && aiVerdict) {
    watchouts.push({
      id: "divergence",
      label: `Quant ≠ AI (${aiVerdict})`,
      tone: "amber",
      title: `Quant signal (${s.signal_tier}) disagrees with AI Memo (${aiVerdict})`,
    });
  }
  for (const df of durability?.watchout_flags ?? []) {
    if (!watchouts.some((w) => w.id === df.id)) {
      watchouts.push({
        id: df.id,
        label: df.label,
        tone: df.tone === "rose" ? "rose" : "amber",
        title: df.title,
      });
    }
  }

  const openPreBuyEditor = () => {
    if (!prebuyItem) return;
    if (editingPreBuy) {
      setEditingPreBuy(false);
      return;
    }
    setPbEntry(
      prebuyItem.target_entry !== null && prebuyItem.target_entry !== undefined
        ? String(prebuyItem.target_entry)
        : ""
    );
    setPbStop(
      prebuyItem.stop_loss !== null && prebuyItem.stop_loss !== undefined
        ? String(prebuyItem.stop_loss)
        : ""
    );
    setPbTarget(
      prebuyItem.price_target !== null && prebuyItem.price_target !== undefined
        ? String(prebuyItem.price_target)
        : ""
    );
    setPbPlanned(
      prebuyItem.planned_amount !== null && prebuyItem.planned_amount !== undefined
        ? String(prebuyItem.planned_amount)
        : ""
    );
    setPbNotes(prebuyItem.notes || "");
    setEditingPreBuy(true);
  };

  const handleSaveInlinePreBuy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!onUpdatePreBuyPlan) return;
    const parseOpt = (raw: string): number | null => {
      const t = raw.trim();
      if (!t) return null;
      const n = Number(t);
      return Number.isFinite(n) ? n : null;
    };
    setSavingPreBuy(true);
    try {
      await onUpdatePreBuyPlan(s.symbol, {
        target_entry: parseOpt(pbEntry),
        stop_loss: parseOpt(pbStop),
        price_target: parseOpt(pbTarget),
        planned_amount: parseOpt(pbPlanned),
        notes: pbNotes.trim(),
      });
      setEditingPreBuy(false);
    } finally {
      setSavingPreBuy(false);
    }
  };

  const MetricRow: React.FC<{ label: string; value: string; highlight?: string }> = ({
    label,
    value,
    highlight,
  }) => (
    <div className="flex items-center justify-between py-1.5 border-b border-slate-800/60 text-xs last:border-b-0">
      <span className="text-slate-400">{label}</span>
      <span className={`tabular-nums font-medium ${highlight || "text-slate-200"}`}>{value}</span>
    </div>
  );

  return (
    <div className="relative">
      {/* Zero-flow-shift Sticky Mini-Header on Scroll */}
      <div className="sticky top-14 z-30 h-0 overflow-visible pointer-events-none">
        <div
          className={`transition-[opacity,transform] duration-150 ease-out bg-[#0d1424]/95 border border-slate-700/80 rounded-xl px-4 py-2 shadow-xl shadow-black/50 flex flex-wrap items-center justify-between gap-3 ${
            showStickyBar
              ? "opacity-100 translate-y-0 pointer-events-auto"
              : "opacity-0 -translate-y-2 pointer-events-none"
          }`}
          aria-hidden={!showStickyBar}
        >
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={onBack}
              className="inline-flex items-center gap-1 text-xs text-cyan-400 hover:text-cyan-300"
              title={`Back to ${backLabel}`}
            >
              <ArrowLeft className="w-3.5 h-3.5" />
            </button>
            <span className="text-sm font-bold text-slate-100">{s.symbol}</span>
            <span className="text-sm font-bold tabular-nums text-slate-100">{fmtPrice(s.price)}</span>
            <span className={`text-xs tabular-nums font-medium ${up ? "text-emerald-400" : "text-rose-400"}`}>
              {fmtPct(s.change_pct, true)}
            </span>
            <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[11px] font-bold tabular-nums">
              Score{" "}
              <span className={scoreTextColor(s.composite_score)}>
                {s.composite_score?.toFixed(1) ?? "—"}
              </span>
            </span>
            {aiVerdict && (
              <AiRatingBadge
                compact
                verdict={aiVerdict}
                conviction={aiConviction}
                generatedAt={cachedMemo?.generated_at ?? s.ai_memo_at}
              />
            )}
            {watchouts.length > 0 && (
              <span
                title={watchouts.map((w) => w.label).join(" · ")}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded border bg-amber-500/15 border-amber-500/40 text-amber-300 text-[10px] font-bold"
              >
                <AlertTriangle className="w-3 h-3" />
                {watchouts.length} flag{watchouts.length > 1 ? "s" : ""}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {onStagePreBuy && onRemovePreBuy && (
              <PreBuyPillButton
                compact
                symbol={s.symbol}
                item={prebuyItem}
                onStage={onStagePreBuy}
                onRemove={onRemovePreBuy}
              />
            )}
            <button
              type="button"
              onClick={() => setHoldingModalOpen(true)}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-[11px] font-semibold transition ${
                holding
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                  : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
              }`}
            >
              <Briefcase className="w-3 h-3" />
              {holding ? "Edit Pos" : "+ Position"}
            </button>
            <button
              type="button"
              onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-300"
              title="Scroll back to top"
            >
              <ArrowUp className="w-3 h-3" />
              Top
            </button>
          </div>
        </div>
      </div>

      <div className="space-y-5">
        {/* Header + Integrated Sub-Navigation */}
      <div ref={headerRef} className="bg-slate-900/70 border border-slate-800 rounded-xl">
        <div className="p-5 pb-4 space-y-3.5">
          {/* Top Utility Bar: Back Navigation + Watchouts (left/center) + Action Buttons (right) */}
          <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-800/70">
            <div className="flex flex-wrap items-center gap-3 min-w-0">
              <button
                onClick={onBack}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-400 hover:text-cyan-300 transition shrink-0"
              >
                <ArrowLeft className="w-3.5 h-3.5" /> {backLabel}
              </button>

              {watchouts.length > 0 && (
                <>
                  <span className="hidden sm:inline-block h-4 w-px bg-slate-800" />
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-amber-300">
                      <AlertTriangle className="w-3.5 h-3.5" />
                      Watchouts
                    </span>
                    {watchouts.map((w) => (
                      <span
                        key={w.id}
                        title={w.title}
                        className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${
                          w.tone === "rose"
                            ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                            : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                        }`}
                      >
                        {w.label}
                      </span>
                    ))}
                  </div>
                </>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {!s.is_benchmark && (
                <button
                  type="button"
                  onClick={() => void handleToggleWatchlist()}
                  disabled={togglingWatchlist}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border text-xs font-semibold disabled:opacity-50 transition ${
                    s.in_watchlist === 1
                      ? "bg-slate-900/90 hover:bg-rose-500/15 border-slate-700 hover:border-rose-500/40 text-slate-300 hover:text-rose-200"
                      : "bg-cyan-500/15 hover:bg-cyan-500/25 border-cyan-500/40 text-cyan-200"
                  }`}
                  title={
                    s.in_watchlist === 1
                      ? "Remove from Screening Room watchlist"
                      : "Add ticker to Screening Room watchlist"
                  }
                >
                  {s.in_watchlist === 1 ? (
                    <EyeOff className="w-3.5 h-3.5" />
                  ) : (
                    <Eye className="w-3.5 h-3.5" />
                  )}
                  <span className="hidden sm:inline">
                    {s.in_watchlist === 1 ? "In Watchlist" : "+ Watchlist"}
                  </span>
                </button>
              )}

              {onStagePreBuy && onRemovePreBuy && (
                <PreBuyPillButton
                  symbol={s.symbol}
                  item={prebuyItem}
                  onStage={onStagePreBuy}
                  onRemove={onRemovePreBuy}
                />
              )}

              <button
                type="button"
                onClick={() => setHoldingModalOpen(true)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border text-xs font-semibold transition ${
                  holding
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/25"
                    : "bg-slate-900/90 hover:bg-slate-800 border-slate-700 text-slate-200"
                }`}
                title={holding ? "Edit or remove your portfolio holding" : "Log a new position in Portfolio"}
              >
                <Briefcase className="w-3.5 h-3.5" />
                {holding ? "Edit Position" : "+ Log Position"}
              </button>

              <button
                type="button"
                onClick={handleRefreshTicker}
                disabled={refreshing}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-slate-900/90 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-semibold disabled:opacity-50 transition"
                title={`Refresh this ticker (Source: ${s.data_source ?? "snapshot"})`}
              >
                <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
                <span className="hidden sm:inline">{refreshing ? "Refreshing..." : "Refresh"}</span>
              </button>
            </div>
          </div>

          {/* Main Identity + Badges (left) | Unified KPI Metric Strip (right) */}
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-2 min-w-0">
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-2xl font-bold tracking-tight text-slate-100">{s.symbol}</h1>
                {displayName && displayName !== s.symbol && (
                  <span className="text-sm font-medium text-slate-400">{displayName}</span>
                )}
                <span className={`px-2.5 py-0.5 rounded-md border text-xs font-semibold ${tierStyle(s.signal_tier)}`}>
                  {s.signal_tier || "Unrated"}
                </span>
                {holding && (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md border bg-emerald-500/15 border-emerald-500/40 text-emerald-300 text-xs font-semibold tabular-nums">
                    <Briefcase className="w-3 h-3" />
                    Owned: {holding.shares.toLocaleString("en-US", { maximumFractionDigits: 4 })} sh · $
                    {holding.market_value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                    {holding.total_pnl_pct != null ? ` (${fmtPct(holding.total_pnl_pct, true)})` : ""}
                  </span>
                )}
              </div>

              {headerBubbles.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  {headerBubbles.map((b) => (
                    <span
                      key={b.id}
                      title={b.title}
                      className={`px-2 py-0.5 rounded border text-[10px] font-bold tracking-tight whitespace-nowrap ${b.cls}`}
                    >
                      {b.label}
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-stretch rounded-xl bg-slate-950/90 border border-slate-800 divide-y sm:divide-y-0 sm:divide-x divide-slate-800">
              <div className="px-4 py-2.5 flex flex-col justify-center text-right min-w-[126px]">
                <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">Price</div>
                <div className="text-xl font-bold tabular-nums text-slate-100 leading-tight mt-0.5">
                  {fmtPrice(s.price)}
                </div>
                <div className={`text-[11px] tabular-nums font-medium mt-0.5 ${up ? "text-emerald-400" : "text-rose-400"}`}>
                  {s.change !== null && s.change !== undefined ? `${s.change >= 0 ? "+" : ""}${s.change.toFixed(2)} ` : ""}
                  ({fmtPct(s.change_pct, true)})
                </div>
              </div>

              <div className="px-4 py-2.5 flex flex-col justify-center items-center text-center min-w-[104px]">
                <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">Buy Score</div>
                <div className={`text-xl font-bold tabular-nums leading-tight mt-0.5 ${scoreTextColor(s.composite_score)}`}>
                  {s.composite_score?.toFixed(1) ?? "—"}
                </div>
                {s.score_delta_7d != null ? (
                  <div
                    className={`text-[10px] font-semibold tabular-nums mt-0.5 ${
                      s.score_delta_7d >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    {s.score_delta_7d >= 0 ? "▲ +" : "▼ "}
                    {s.score_delta_7d.toFixed(1)} (7D)
                  </div>
                ) : (
                  <div className="text-[10px] text-slate-500 mt-0.5">/ 100</div>
                )}
              </div>

              {(durability?.price_target || durabilityLoading) && (
                durability?.price_target ? (
                  <button
                    type="button"
                    onClick={() => {
                      setDetailTab("valuation");
                      setTimeout(() => {
                        document
                          .getElementById("model-price-target")
                          ?.scrollIntoView({ behavior: "smooth", block: "start" });
                      }, 50);
                    }}
                    className={`px-4 py-2.5 flex flex-col justify-center items-center text-center hover:bg-indigo-500/10 transition min-w-[114px] ${
                      !aiVerdict ? "rounded-r-xl" : ""
                    }`}
                    title={`Cycle-adjusted Base Target (Bear ${fmtPrice(
                      durability.price_target.bear_target
                    )} – Bull ${fmtPrice(durability.price_target.bull_target)}) · Click for breakdown`}
                  >
                    <div className="flex items-center justify-center gap-1 text-[10px] uppercase tracking-wider text-indigo-300 font-semibold">
                      <Target className="w-2.5 h-2.5" />
                      Model PT
                    </div>
                    <div
                      className={`text-xl font-bold tabular-nums leading-tight mt-0.5 ${
                        durability.price_target.upside_to_base_pct >= 0.08
                          ? "text-emerald-400"
                          : durability.price_target.upside_to_base_pct <= -0.05
                          ? "text-rose-400"
                          : "text-slate-100"
                      }`}
                    >
                      {fmtPrice(durability.price_target.base_target)}
                    </div>
                    <div
                      className={`text-[10px] font-semibold tabular-nums mt-0.5 ${
                        durability.price_target.upside_to_base_pct >= 0
                          ? "text-emerald-400"
                          : "text-rose-400"
                      }`}
                    >
                      {durability.price_target.upside_to_base_pct >= 0 ? "+" : ""}
                      {(durability.price_target.upside_to_base_pct * 100).toFixed(1)}%
                    </div>
                  </button>
                ) : (
                  <div
                    className={`px-4 py-2.5 flex flex-col justify-center items-center text-center min-w-[114px] ${
                      !aiVerdict ? "rounded-r-xl" : ""
                    }`}
                  >
                    <div className="flex items-center justify-center gap-1 text-[10px] uppercase tracking-wider text-indigo-300/70 font-semibold">
                      <Target className="w-2.5 h-2.5" />
                      Model PT
                    </div>
                    <div className="text-sm font-bold text-slate-500 mt-1 animate-pulse">...</div>
                  </div>
                )
              )}

              {aiVerdict && (
                <button
                  type="button"
                  onClick={() => {
                    setDetailTab("overview");
                    setTimeout(() => {
                      document.getElementById("ai-stock-memo")?.scrollIntoView({ behavior: "smooth", block: "center" });
                    }, 50);
                  }}
                  className="px-4 py-2.5 flex flex-col justify-center items-center text-center hover:bg-cyan-500/10 rounded-r-xl transition min-w-[118px]"
                  title="Jump to AI Investment Memo"
                >
                  <div className="flex items-center justify-center gap-1 text-[10px] uppercase tracking-wider text-cyan-300 font-semibold">
                    <Sparkles className="w-2.5 h-2.5" />
                    AI Memo
                  </div>
                  <div className="mt-1.5">
                    <AiRatingBadge verdict={aiVerdict} conviction={aiConviction} generatedAt={cachedMemo?.generated_at ?? s.ai_memo_at} />
                  </div>
                </button>
              )}
            </div>
          </div>

        {/* Pre-Buy Status Strip + Inline Plan Editor */}
        {prebuyItem && (
          <div className="pt-3 border-t border-slate-800/70 space-y-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2.5 tabular-nums">
                <span className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 text-cyan-300 text-[11px] font-bold uppercase">
                  Pre-Buy: {prebuyItem.stage}
                </span>
                {prebuyItem.in_buy_zone && (
                  <span className="px-2 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/45 text-emerald-300 text-[11px] font-bold">
                    IN BUY ZONE
                  </span>
                )}
                {prebuyItem.target_entry && (
                  <span className="text-slate-300">
                    Target Entry: <strong>{fmtPrice(prebuyItem.target_entry)}</strong>
                    {prebuyItem.pct_to_entry !== null && prebuyItem.pct_to_entry !== undefined && (
                      <span
                        className={`ml-1 font-semibold ${
                          prebuyItem.pct_to_entry <= 0 ? "text-emerald-400" : "text-amber-300"
                        }`}
                      >
                        ({prebuyItem.pct_to_entry > 0 ? `+${prebuyItem.pct_to_entry}%` : `${prebuyItem.pct_to_entry}%`})
                      </span>
                    )}
                  </span>
                )}
                {prebuyItem.stop_loss && (
                  <span className="text-rose-300/90">
                    Stop: <strong>{fmtPrice(prebuyItem.stop_loss)}</strong>
                  </span>
                )}
                {prebuyItem.price_target && (
                  <span className="text-emerald-300/90">
                    Target: <strong>{fmtPrice(prebuyItem.price_target)}</strong>
                  </span>
                )}
                {prebuyItem.reward_risk && (
                  <span className="text-cyan-300 font-semibold">R:R {prebuyItem.reward_risk}R</span>
                )}
                {prebuyItem.planned_amount && (
                  <span className="text-slate-300">
                    Planned: <strong>${prebuyItem.planned_amount.toLocaleString("en-US", { maximumFractionDigits: 0 })}</strong>
                  </span>
                )}
                {prebuyItem.notes && (
                  <span className="text-slate-400 italic truncate max-w-[280px]">
                    &ldquo;{prebuyItem.notes}&rdquo;
                  </span>
                )}
              </div>

              <div className="flex items-center gap-3">
                {onUpdatePreBuyPlan && (
                  <button
                    type="button"
                    onClick={openPreBuyEditor}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-cyan-300 font-semibold transition"
                  >
                    <Pencil className="w-3 h-3" />
                    {editingPreBuy ? "Close Editor" : "Edit Plan"}
                  </button>
                )}
                {onOpenPreBuyPad && (
                  <button
                    type="button"
                    onClick={onOpenPreBuyPad}
                    className="text-cyan-300 hover:text-cyan-200 font-semibold underline decoration-dotted"
                  >
                    Open Pre-Buy Pad &rarr;
                  </button>
                )}
              </div>
            </div>

            {editingPreBuy && onUpdatePreBuyPlan && (
              <form
                onSubmit={(e) => void handleSaveInlinePreBuy(e)}
                className="p-3 rounded-lg bg-slate-950/90 border border-cyan-500/35 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 items-end"
              >
                <label className="space-y-1">
                  <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                    Target Entry ($)
                  </span>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={pbEntry}
                    onChange={(e) => setPbEntry(e.target.value)}
                    placeholder="e.g. 50.00"
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                    Stop Loss ($)
                  </span>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={pbStop}
                    onChange={(e) => setPbStop(e.target.value)}
                    placeholder="e.g. 46.00"
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                    Target Price ($)
                  </span>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={pbTarget}
                    onChange={(e) => setPbTarget(e.target.value)}
                    placeholder="e.g. 64.00"
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                    Planned ($)
                  </span>
                  <input
                    type="number"
                    step="1"
                    min="0"
                    value={pbPlanned}
                    onChange={(e) => setPbPlanned(e.target.value)}
                    placeholder="e.g. 2500"
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                    Plan Note
                  </span>
                  <input
                    type="text"
                    value={pbNotes}
                    onChange={(e) => setPbNotes(e.target.value)}
                    placeholder="Entry trigger..."
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
                  />
                </label>

                <div className="flex items-center gap-1.5">
                  <button
                    type="submit"
                    disabled={savingPreBuy}
                    className="flex-1 inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
                  >
                    <Save className="w-3.5 h-3.5" />
                    {savingPreBuy ? "..." : "Save"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingPreBuy(false)}
                    className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300"
                    title="Cancel"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              </form>
            )}
          </div>
        )}

          {/* 52-Week Price Range Bar */}
          {has52wRange && (
            <div className="pt-3 border-t border-slate-800/70 flex flex-wrap items-center gap-3 text-xs">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                52W Range
              </span>
              <span className="tabular-nums font-medium text-slate-300">{fmtPrice(s.week52_low)}</span>
              <div className="flex-1 min-w-[140px] relative flex items-center h-4">
                <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-rose-500/75 via-amber-400/85 to-emerald-400/90 rounded-full"
                    style={{ width: `${rangePct}%` }}
                  />
                </div>
                <div
                  className="w-3 h-3 rounded-full bg-white border-2 border-cyan-400 shadow-[0_0_8px_rgba(34,211,238,0.65)] absolute top-1/2 -translate-y-1/2 -translate-x-1/2 pointer-events-none"
                  style={{ left: `${rangePct}%` }}
                  title={`Current price ${fmtPrice(s.price)} (${rangePct.toFixed(0)}% of 52W range)`}
                />
              </div>
              <span className="tabular-nums font-medium text-slate-300">{fmtPrice(s.week52_high)}</span>
              {offHighPct != null && (
                <span
                  className={`text-[11px] font-semibold tabular-nums ${
                    offHighPct >= -3 ? "text-emerald-400" : "text-slate-400"
                  }`}
                >
                  ({offHighPct.toFixed(1)}% off high)
                </span>
              )}
            </div>
          )}
        </div>

        {/* Detail Sub-Navigation Tabs (Integrated Header Footer) */}
        <div className="px-4 py-2.5 bg-slate-950/60 border-t border-slate-800/80 rounded-b-xl flex flex-wrap items-center gap-1.5">
          {(
            [
              { id: "overview", label: "Overview", icon: <BarChart3 className="w-3.5 h-3.5" /> },
              { id: "technicals", label: "Technicals", icon: <Activity className="w-3.5 h-3.5" /> },
              { id: "valuation", label: "Valuation & Score", icon: <Calculator className="w-3.5 h-3.5" /> },
              { id: "catalysts", label: "Earnings & News", icon: <Calendar className="w-3.5 h-3.5" /> },
            ] as const
          ).map((tab) => {
            const active = detailTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setDetailTab(tab.id)}
                className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold border transition ${
                  active
                    ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300 shadow-sm"
                    : "bg-transparent border-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
                }`}
              >
                {tab.icon}
                {tab.label}
                {tab.id === "technicals" && aiVerdict && (
                  <span
                    className="w-1.5 h-1.5 rounded-full bg-cyan-400"
                    title={`Cached AI Memo: ${aiVerdict}`}
                  />
                )}
                {tab.id === "catalysts" && ytMentions.length > 0 && (
                  <span className="px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-500/35 text-rose-300 text-[10px] font-bold leading-none tabular-nums">
                    {ytMentions.length} video{ytMentions.length > 1 ? "s" : ""}
                  </span>
                )}
                {tab.id === "catalysts" && s.has_recent_form4 && (
                  <span className="px-1.5 py-0.5 rounded bg-violet-500/20 border border-violet-500/35 text-violet-300 text-[10px] font-bold leading-none">
                    Form 4
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* Tactical Entry & Capitulation Strip */}
      {!s.is_benchmark && symbolGuard && (
        <div
          className={`rounded-xl border px-4 py-3 space-y-2 ${
            symbolGuard.knife_status === "stabilized"
              ? "bg-emerald-500/[0.05] border-emerald-500/35"
              : symbolGuard.knife_status === "falling_knife"
              ? "bg-rose-500/[0.06] border-rose-500/35"
              : "bg-slate-900/75 border-slate-800"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <Radar className="w-4 h-4 text-emerald-400 shrink-0" />
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-200">
                Tactical Entry Guard
              </span>
              <span
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-bold ${
                  symbolGuard.knife_status === "stabilized"
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                    : symbolGuard.knife_status === "falling_knife"
                    ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                    : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                }`}
              >
                {symbolGuard.knife_status === "stabilized" ? (
                  <CheckCircle2 className="w-3 h-3" />
                ) : symbolGuard.knife_status === "falling_knife" ? (
                  <ShieldAlert className="w-3 h-3" />
                ) : (
                  <AlertTriangle className="w-3 h-3" />
                )}
                {symbolGuard.knife_label} · {symbolGuard.recommended_tranche_label}
              </span>
              <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[10px] font-extrabold text-emerald-300 tabular-nums">
                Bargain {symbolGuard.bargain_score ?? 0}/100
              </span>
              <span className="text-xs text-slate-300">{symbolGuard.guard_headline}</span>
            </div>

            {!prebuyItem && (onStageAndAutoPlan || onStagePreBuy) && (
              <button
                type="button"
                disabled={autoStagingGuard}
                onClick={async () => {
                  const fn = onStageAndAutoPlan ?? onStagePreBuy;
                  if (!fn || autoStagingGuard) return;
                  setAutoStagingGuard(true);
                  try {
                    await fn(
                      s.symbol,
                      symbolGuard.knife_status === "stabilized" ? "ready" : "pullback"
                    );
                  } finally {
                    if (mountedRef.current) setAutoStagingGuard(false);
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition shrink-0"
              >
                <Plus className="w-3.5 h-3.5" />
                {autoStagingGuard
                  ? "Staging..."
                  : onStageAndAutoPlan
                  ? "Stage & Auto-Plan"
                  : "Stage in Pre-Buy"}
              </button>
            )}
          </div>

          {((symbolGuard.triggers && symbolGuard.triggers.length > 0) ||
            symbolGuard.guard_reasons.length > 0) && (
            <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
              {(symbolGuard.triggers ?? []).map((tr) => (
                <span
                  key={tr.key}
                  title={tr.detail}
                  className={`px-1.5 py-0.5 rounded border font-medium ${
                    tr.tone === "bearish"
                      ? "bg-rose-500/10 border-rose-500/30 text-rose-300"
                      : tr.tone === "warning"
                      ? "bg-amber-500/10 border-amber-500/30 text-amber-300"
                      : "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                  }`}
                >
                  {tr.label}
                </span>
              ))}
              {symbolGuard.guard_reasons.map((reason, idx) => (
                <span key={idx} className="text-slate-400">
                  · {reason}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 1: Overview */}
      {detailTab === "overview" && (
        <div className="space-y-5">
          <CompanyProfileCard
            symbol={s.symbol}
            companyName={displayName}
            sector={s.sector}
            profile={catalysts?.company_profile}
            officialYouTubeUrl={officialYoutube?.channel_url}
            loading={catalystsLoading}
          />

          <CandlestickChart
            symbol={s.symbol}
            chart={detail.chart}
            period={period}
            onPeriodChange={setPeriod}
            loading={loading && !!detail}
            fairValuePrice={fairValuePrice}
            modelTargets={
              plotModelTargets && durability?.price_target
                ? {
                    bear: durability.price_target.bear_target,
                    base: durability.price_target.base_target,
                    bull: durability.price_target.bull_target,
                  }
                : null
            }
            avgCostPrice={holding?.avg_cost ?? null}
            hasModelTargets={Boolean(durability?.price_target)}
            showModelTargets={plotModelTargets}
            onToggleModelTargets={() => setPlotModelTargets((v) => !v)}
            prebuyItem={prebuyItem}
            supportResistance={detail.technical_overview?.support_resistance}
            earningsHistory={catalysts?.earnings_history}
            dividendEvents={catalysts?.dividend_events}
            refreshVersion={refreshVersion}
            defaultShowSubCharts={false}
          />

          <SectorPeersCard
            currentStock={s}
            peers={peerStocks}
            onSelectStock={(sym) => onSelectStock?.(sym)}
            onCompareSymbols={onCompareSymbols}
          />

          <div id="ai-stock-memo">
            <AiStockMemoCard
              symbol={s.symbol}
              onMemoLoaded={setCachedMemo}
              onMemoGenerated={() => {
                onWatchlistChanged();
              }}
            />
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-400 mb-2">
                  Valuation & Growth
                </h3>
                <MetricRow label="Market Cap" value={fmtCompact(s.market_cap, true)} />
                <MetricRow label="Forward P/E" value={fmtNum(s.pe_fwd, 2, "x")} />
                <MetricRow label="PEG Forward" value={fmtNum(s.peg_fwd, 2)} />
                <MetricRow label="Price / Cash Flow" value={fmtNum(s.price_to_cf, 2, "x")} />
                <MetricRow label="EPS Growth (FWD)" value={fmtPct(s.eps_growth_fwd)} />
                <MetricRow label="Revenue Growth (FWD)" value={fmtPct(s.revenue_fwd)} />
                <MetricRow label="EBITDA Growth (FWD)" value={fmtPct(s.ebitda_fwd)} />
                <MetricRow
                  label="EPS Actual vs Est"
                  value={
                    s.eps_actual !== null && s.eps_estimate !== null
                      ? `${fmtNum(s.eps_actual)} vs ${fmtNum(s.eps_estimate)}`
                      : "—"
                  }
                />
              </div>

              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-emerald-400 mb-2">
                  Balance Sheet & Dividends
                </h3>
                <MetricRow label="Total Cash" value={fmtCompact(s.total_cash, true)} />
                <MetricRow label="Debt / FCF" value={fmtNum(s.debt_to_fcf, 2, "x")} />
                <MetricRow label="LT Debt / Capital" value={fmtPct(s.lt_debt_to_cap)} />
                <MetricRow label="24M Beta" value={fmtNum(s.beta_24m, 2)} />
                <MetricRow label="Short Interest" value={fmtPct(s.short_interest)} />
                <MetricRow label="Insider Ownership" value={fmtPct(s.insider_pct)} />
                <MetricRow label="Div Yield (FWD / 4Y)" value={`${fmtPct(s.yield_fwd)} / ${fmtPct(s.yield_4y_avg)}`} />
                <MetricRow
                  label="Payout / Growth Yrs"
                  value={`${fmtPct(s.payout_ratio)} / ${s.div_years_growth ?? "—"} yrs`}
                />
              </div>
            </div>

            <div className="space-y-5">
              <AnalystTargetsCard
                targets={catalysts?.analyst_targets}
                currentPrice={s.price}
                fairValuePrice={fairValuePrice}
              />

              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                    Personal Thesis & Buy Notes
                  </h3>
                  <button
                    onClick={handleSaveNotes}
                    disabled={savingNotes}
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-md bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-300 text-xs font-medium"
                  >
                    <Save className="w-3.5 h-3.5" />
                    {notesSaved ? "Saved!" : savingNotes ? "Saving..." : "Save Notes"}
                  </button>
                </div>
                {notesError && (
                  <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-lg px-2.5 py-1.5">
                    {notesError}
                  </div>
                )}
                <textarea
                  rows={4}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Write your bull/bear thesis, target entry price, or catalysts..."
                  className="w-full rounded-lg bg-slate-950 border border-slate-800 p-3 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-cyan-500"
                />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Technicals */}
      {detailTab === "technicals" && (
        <div className="space-y-5">
          {/* Alpha Signals Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-1">
              <div className="text-[11px] text-slate-400">Relative Strength vs SPY (3M)</div>
              <div
                className={`text-lg font-bold tabular-nums ${
                  s.rs_vs_spy_3m == null
                    ? "text-slate-400"
                    : s.rs_vs_spy_3m >= 0
                    ? "text-emerald-400"
                    : "text-rose-400"
                }`}
              >
                {s.rs_vs_spy_3m != null ? fmtPct(s.rs_vs_spy_3m, true) : "—"}
              </div>
              <div className="text-[10px] text-slate-500">
                {s.rs_vs_spy_3m == null
                  ? "Refresh data to compute 3M alpha"
                  : s.rs_vs_spy_3m >= 0.05
                  ? "Strong market leader"
                  : s.rs_vs_spy_3m >= 0
                  ? "Outperforming S&P 500"
                  : "Lagging S&P 500"}
              </div>
            </div>

            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-1">
              <div className="text-[11px] text-slate-400">Relative Volume (vs 20D Avg)</div>
              <div
                className={`text-lg font-bold tabular-nums ${
                  s.rel_volume == null
                    ? "text-slate-400"
                    : s.rel_volume >= 1.5
                    ? (s.change_pct ?? 0) >= 0
                      ? "text-emerald-400"
                      : "text-rose-400"
                    : "text-slate-200"
                }`}
              >
                {s.rel_volume != null ? `${s.rel_volume.toFixed(2)}x` : "—"}
              </div>
              <div className="text-[10px] text-slate-500">
                {s.rel_volume == null
                  ? "Volume ratio unavailable"
                  : s.rel_volume >= 1.5
                  ? (s.change_pct ?? 0) >= 0
                    ? "Accumulation surge"
                    : "Distribution surge"
                  : "Normal institutional flow"}
              </div>
            </div>

            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-1">
              <div className="text-[11px] text-slate-400">Bollinger Volatility Squeeze</div>
              {(() => {
                const sq = detail.technical_overview?.bb_squeeze ?? s.bb_squeeze ?? 0;
                return (
                  <>
                    <div className={`text-lg font-bold ${sq === 1 ? "text-violet-400" : "text-slate-300"}`}>
                      {sq === 1 ? "Active Coil" : "Normal Range"}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      {sq === 1
                        ? "Bottom 20th pct width — breakout watch"
                        : "Standard Bollinger dispersion"}
                    </div>
                  </>
                );
              })()}
            </div>

            <button
              type="button"
              onClick={() => setDetailTab("catalysts")}
              className="text-left bg-slate-900/70 hover:bg-slate-800/70 border border-slate-800 hover:border-violet-500/40 rounded-xl p-3.5 space-y-1 transition"
            >
              <div className="text-[11px] text-slate-400">SEC EDGAR Form 4 Filings</div>
              <div className={`text-lg font-bold ${s.has_recent_form4 ? "text-violet-400" : "text-slate-400"}`}>
                {s.has_recent_form4 ? "Recent Filing" : "None in Feed"}
              </div>
              <div className="text-[10px] text-violet-300/80">
                View in Earnings &amp; News &rarr;
              </div>
            </button>
          </div>

          <TechnicalOverviewCard symbol={s.symbol} overview={detail.technical_overview} />
          <TechnicalLevelsGrid
            overview={detail.technical_overview}
            onStageLevel={
              onUpdatePreBuyPlan ? (patch) => onUpdatePreBuyPlan(s.symbol, patch) : undefined
            }
          />
          <CandlestickChart
            symbol={s.symbol}
            chart={detail.chart}
            period={period}
            onPeriodChange={setPeriod}
            loading={loading && !!detail}
            fairValuePrice={fairValuePrice}
            modelTargets={
              plotModelTargets && durability?.price_target
                ? {
                    bear: durability.price_target.bear_target,
                    base: durability.price_target.base_target,
                    bull: durability.price_target.bull_target,
                  }
                : null
            }
            avgCostPrice={holding?.avg_cost ?? null}
            hasModelTargets={Boolean(durability?.price_target)}
            showModelTargets={plotModelTargets}
            onToggleModelTargets={() => setPlotModelTargets((v) => !v)}
            prebuyItem={prebuyItem}
            supportResistance={detail.technical_overview?.support_resistance}
            earningsHistory={catalysts?.earnings_history}
            dividendEvents={catalysts?.dividend_events}
            refreshVersion={refreshVersion}
            defaultShowSubCharts={true}
          />
        </div>
      )}

      {/* TAB 3: Valuation & Score */}
      {detailTab === "valuation" && (
        <div className="space-y-5">
          <div id="model-price-target">
            <PriceTargetCard
              symbol={s.symbol}
              priceTarget={durability?.price_target}
              targetHistory={durability?.target_history}
              loading={durabilityLoading}
              wallStreetTargetFallback={catalysts?.analyst_targets?.target_mean}
              plottedOnChart={plotModelTargets}
              onTogglePlotOnChart={() => setPlotModelTargets((v) => !v)}
              onViewOnChart={() => setDetailTab("overview")}
              onStageFromModel={
                onUpdatePreBuyPlan ? (patch) => onUpdatePreBuyPlan(s.symbol, patch) : undefined
              }
            />
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            <div className="space-y-5">
              <ScoreBreakdown stock={s} />
              <ScoreHistoryCard history={detail.score_history ?? []} />
            </div>

            <div className="space-y-5">
              <FairValueCalculator
                stock={s}
                initialFairValue={fairValuePrice}
                onFairValueChange={setFairValuePrice}
                onSetPreBuyEntry={
                  onSetPreBuyTargetEntry ? (val) => onSetPreBuyTargetEntry(s.symbol, val) : undefined
                }
                currentPreBuyEntry={prebuyItem?.target_entry}
              />
            </div>
          </div>

          <DurabilityCycleCard
            durability={durability}
            loading={durabilityLoading}
            onRefresh={handleRefreshDurability}
            onSelectStock={onSelectStock}
          />

          <FinancialsTrendCard
            annual={catalysts?.financials_annual ?? []}
            quarterly={catalysts?.financials_quarterly ?? []}
            loading={catalystsLoading}
          />
        </div>
      )}

      {/* TAB 4: Earnings & News */}
      {detailTab === "catalysts" && (
        <div className="space-y-5">
          <CatalystsPanel catalysts={catalysts} loading={catalystsLoading} />

          <SecFilingsAndCallCard
            symbol={s.symbol}
            companyWebsite={catalysts?.company_profile?.website}
            officialYoutube={officialYoutube}
            onOfficialYoutubeUpdated={setOfficialYoutube}
          />

          <StockInsiderCard symbol={s.symbol} hasRecentForm4={s.has_recent_form4} />

          {ytMentions.length > 0 && (
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-center gap-2">
                <Youtube className="w-4 h-4 text-rose-400" />
                <div>
                  <h3 className="text-sm font-semibold text-slate-100">
                    Analyzed YouTube Commentary Mentioning {s.symbol}
                  </h3>
                  <p className="text-[11px] text-slate-400">
                    Gemini transcript theses saved from Analyst Video Zone
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {ytMentions.map((yt) => (
                  <div
                    key={yt.video_id}
                    className="bg-slate-950/70 border border-slate-800 rounded-lg p-3.5 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2 text-[11px]">
                      <div className="flex items-center gap-2">
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${
                            yt.stance === "Bullish"
                              ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                              : yt.stance === "Bearish"
                              ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                              : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                          }`}
                        >
                          {yt.stance}
                        </span>
                        <span className="font-semibold text-rose-300">{yt.channel_name}</span>
                      </div>
                      <a
                        href={yt.video_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-slate-400 hover:text-cyan-300"
                      >
                        Watch <ExternalLink className="w-3 h-3" />
                      </a>
                    </div>
                    <div className="text-xs font-semibold text-slate-100">{yt.title}</div>
                    <p className="text-xs text-slate-400 leading-relaxed">{yt.summary}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {holdingModalOpen && (
        <QuickHoldingModal
          symbol={s.symbol}
          currentPrice={s.price}
          holding={holding}
          onClose={() => setHoldingModalOpen(false)}
          onSaved={async () => {
            if (onPortfolioChanged) {
              await onPortfolioChanged();
            } else {
              onWatchlistChanged();
            }
          }}
        />
      )}
      </div>
    </div>
  );
};
