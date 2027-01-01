import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Award,
  BarChart3,
  Briefcase,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  FileText,
  GraduationCap,
  HelpCircle,
  Pencil,
  Plus,
  Printer,
  Radar,
  RefreshCw,
  Save,
  Scale,
  ShieldAlert,
  Sparkles,
  Target,
  TrendingUp,
  X,
  Youtube,
} from "lucide-react";
import { api } from "../api";
import { InfoTooltip } from "../components/InfoTooltip";
import type { AcademyMetricContext } from "../components/AcademyMetricDrawer";
import { sitroomApi } from "../../sitroom/api";
import type { SymbolGeoExposureResponse } from "../../sitroom/types";
import { AiRatingBadge, hasQuantAiDivergence } from "../components/AiRatingBadge";
import { AiStockMemoCard } from "../components/AiStockMemoCard";
import { AlexandriaAltDataCard } from "../components/AlexandriaAltDataCard";
import { FederalContractsCard } from "../components/FederalContractsCard";
import { FinnhubPulseCard } from "../components/FinnhubPulseCard";
import { FinraShortFlowCard } from "../components/FinraShortFlowCard";
import { InvestmentThesisCard } from "../components/InvestmentThesisCard";
import { AnalystTargetsCard } from "../components/AnalystTargetsCard";
import { CandlestickChart } from "../components/CandlestickChart";
import { CatalystsPanel, daysUntil } from "../components/CatalystsPanel";
import { CompanyProfileCard } from "../components/CompanyProfileCard";
import { DurabilityCycleCard } from "../components/DurabilityCycleCard";
import { FundamentalChartWorkbench } from "../components/FundamentalChartWorkbench";
import { QuickHoldingModal } from "../components/QuickHoldingModal";
import { ScoreBreakdown } from "../components/ScoreBreakdown";
import { ScoreHistoryCard } from "../components/ScoreHistoryCard";
import { SecFilingsAndCallCard } from "../components/SecFilingsAndCallCard";
import { SectorPeersCard } from "../components/SectorPeersCard";
import { StockInsiderCard } from "../components/StockInsiderCard";
import { StockValuationStudio } from "../components/StockValuationStudio";
import { StockYouTubeMentionsCard } from "../components/StockYouTubeMentionsCard";
import { TechnicalLevelsGrid } from "../components/TechnicalLevelsGrid";
import { TechnicalOverviewCard } from "../components/TechnicalOverviewCard";
import type {
  CatalystsResponse,
  FinraShortFlowResponse,
  OfficialYouTubeChannelResponse,
  PortfolioHoldingItem,
  PreBuyItem,
  PreBuyStage,
  StockDetailResponse,
  StockDurabilityResponse,
  StockMemoResponse,
  StockSummary,
  SymbolEntryGuard,
  SymbolRetailBuzzResponse,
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
import {
  buildStockDetailMarkdown,
  copyTextToClipboard,
  downloadTextFile,
  openPrintableBrief,
} from "../utils/researchBriefExport";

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
  onExplainMetric?: (ctx: AcademyMetricContext) => void;
  onOpenTickerLab?: (symbol: string) => void;
  initialTab?: DetailTab;
  tabNonce?: number;
  onOpenBookLedger?: () => void;
  onPtPublished?: () => Promise<void> | void;
}

export type DetailTab =
  | "overview"
  | "technicals"
  | "valuation"
  | "quality"
  | "fundamentals"
  | "catalysts"
  | "intel";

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
  onUpdatePreBuyPlan,
  onOpenPreBuyPad,
  onPortfolioChanged,
  onExplainMetric,
  onOpenTickerLab,
  initialTab,
  tabNonce = 0,
  onOpenBookLedger,
  onPtPublished,
}) => {
  const mountedRef = useRef(true);
  const detailReqIdRef = useRef(0);
  const prevRefreshVerRef = useRef(refreshVersion);
  const prevPriceRefreshVerRef = useRef(priceRefreshVersion);
  const [guardExpanded, setGuardExpanded] = useState(true);
  const [detailTab, setDetailTab] = useState<DetailTab>(initialTab ?? "overview");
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
  const [geoExposure, setGeoExposure] = useState<SymbolGeoExposureResponse | null>(null);
  const [finraShort, setFinraShort] = useState<FinraShortFlowResponse | null>(null);
  const [retailBuzz, setRetailBuzz] = useState<SymbolRetailBuzzResponse | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [exportCopied, setExportCopied] = useState(false);
  const [synthesizingPt, setSynthesizingPt] = useState(false);
  const exportRef = useRef<HTMLDivElement | null>(null);
  const guardReqIdRef = useRef(0);

  useEffect(() => {
    if (!exportOpen) return;
    const onDown = (ev: MouseEvent) => {
      if (exportRef.current && !exportRef.current.contains(ev.target as Node)) {
        setExportOpen(false);
      }
    };
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setExportOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [exportOpen]);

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
    setDetailTab(initialTab ?? "overview");
    setCachedMemo(null);
    setEditingPreBuy(false);
    setOfficialYoutube(null);
    setSymbolGuard(null);
    setFinraShort(null);
    setRetailBuzz(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol]);

  useEffect(() => {
    if (tabNonce > 0 && initialTab) {
      setDetailTab(initialTab);
    }
  }, [tabNonce, initialTab]);

  useEffect(() => {
    if (detail?.stock?.is_benchmark === 1) {
      setFinraShort(null);
      return;
    }
    let active = true;
    api
      .getFinraShortFlow(symbol, false)
      .then((res) => {
        if (active && mountedRef.current) setFinraShort(res);
      })
      .catch(() => {
        if (active && mountedRef.current) setFinraShort(null);
      });
    return () => {
      active = false;
    };
  }, [symbol, detail?.stock?.is_benchmark]);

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
    if (!catalystsSettled && !detail?.company_profile?.website) return;
    let active = true;
    api
      .getOfficialYouTube(
        symbol,
        catalysts?.company_profile?.website ?? detail?.company_profile?.website ?? null
      )
      .then((res) => {
        if (active && mountedRef.current) setOfficialYoutube(res);
      })
      .catch(() => {
        if (active && mountedRef.current) setOfficialYoutube(null);
      });
    return () => {
      active = false;
    };
  }, [symbol, catalystsSettled, catalysts?.company_profile?.website, detail?.company_profile?.website]);

  useEffect(() => {
    if (detail?.stock?.is_benchmark === 1) {
      setRetailBuzz(null);
      return;
    }
    let active = true;
    api
      .getSymbolRetailBuzz(symbol)
      .then((res) => {
        if (active && mountedRef.current) setRetailBuzz(res);
      })
      .catch(() => {
        if (active && mountedRef.current) setRetailBuzz(null);
      });
    return () => {
      active = false;
    };
  }, [symbol, detail?.stock?.is_benchmark]);

  useEffect(() => {
    let active = true;
    setGeoExposure(null);
    sitroomApi
      .getSymbolExposure(symbol)
      .then((res) => {
        if (active && res?.exposed) setGeoExposure(res);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [symbol]);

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

  const recent7dVideoCount = useMemo(() => {
    const cutoff = Date.now() - 7 * 86400 * 1000;
    return ytMentions.filter((yt) => {
      const ts = Date.parse(yt.published_at || yt.analyzed_at || "");
      return Number.isFinite(ts) && ts >= cutoff;
    }).length;
  }, [ytMentions]);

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
  const effectiveProfile = catalysts?.company_profile ?? detail.company_profile ?? null;
  const displayName = effectiveProfile?.company_name || s.name;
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

  const MetricRow: React.FC<{
    label: string;
    value: string;
    highlight?: string;
    metricKey?: string;
  }> = ({ label, value, highlight, metricKey }) => (
    <div className="flex items-center justify-between py-1.5 border-b border-slate-800/60 text-xs last:border-b-0">
      <span className="inline-flex items-center gap-1 text-slate-400">
        <span>{label}</span>
        {metricKey && onExplainMetric && (
          <button
            type="button"
            onClick={() =>
              onExplainMetric({
                metricKey,
                symbol: s?.symbol || symbol,
                metricLabel: label,
                metricValue: value,
              })
            }
            className="text-slate-600 hover:text-cyan-300 transition p-0.5"
            title={`Learn ${label} in Alpha Academy`}
            aria-label={`Explain ${label}`}
          >
            <HelpCircle className="w-3 h-3" />
          </button>
        )}
      </span>
      <span className={`tabular-nums font-medium ${highlight || "text-slate-200"}`}>{value}</span>
    </div>
  );

  return (
    <div className="space-y-4">
      {/* Sticky Compact Header + Tabular Sub-Navigation */}
      <div className="sticky top-14 z-[15] -mx-1 px-1 pt-1 pb-1 bg-[#0b1120]/95 backdrop-blur-md">
        <div className="bg-slate-900/95 border border-slate-800 rounded-xl shadow-lg shadow-black/40 overflow-hidden">
          {/* Top Utility Bar: Back Navigation (left) + Action Buttons (right) */}
          <div className="px-4 py-1.5 border-b border-slate-800/70 flex flex-wrap items-center justify-between gap-2">
            <button
              onClick={onBack}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-400 hover:text-cyan-300 transition shrink-0"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> {backLabel}
            </button>

            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setHoldingModalOpen(true)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs font-semibold transition ${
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
                onClick={() => {
                  window.location.hash = `#/metis?tab=debate&mode=stock&symbol=${encodeURIComponent(
                    s.symbol
                  )}&name=${encodeURIComponent(s.name || s.symbol)}`;
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-amber-500/40 bg-amber-500/10 hover:bg-amber-500/20 text-amber-200 text-xs font-semibold transition"
                title={`Open a two-voice Metis Debate on ${s.symbol}`}
              >
                <Scale className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Debate</span>
              </button>

              <div className="relative" ref={exportRef}>
                <button
                  type="button"
                  onClick={() => setExportOpen((v) => !v)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-900/90 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-semibold transition"
                  title="Ticker actions & export"
                >
                  {refreshing ? (
                    <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400" />
                  ) : (
                    <FileText className="w-3.5 h-3.5 text-cyan-400" />
                  )}
                  <span className="hidden sm:inline">{exportCopied ? "Copied!" : "Actions"}</span>
                  <ChevronDown className="w-3 h-3 text-slate-400" />
                </button>
                {exportOpen && (
                  <div className="absolute right-0 mt-1.5 w-52 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl p-1.5 z-40 space-y-0.5 text-xs">
                    <button
                      type="button"
                      disabled={refreshing}
                      onClick={() => {
                        setExportOpen(false);
                        handleRefreshTicker();
                      }}
                      className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium disabled:opacity-50"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 text-cyan-400 shrink-0 ${refreshing ? "animate-spin" : ""}`} />
                      Refresh Ticker
                    </button>
                    {!s.is_benchmark && (
                      <button
                        type="button"
                        disabled={togglingWatchlist}
                        onClick={() => {
                          setExportOpen(false);
                          void handleToggleWatchlist();
                        }}
                        className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium disabled:opacity-50"
                      >
                        {s.in_watchlist === 1 ? (
                          <EyeOff className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                        ) : (
                          <Eye className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                        )}
                        {s.in_watchlist === 1 ? "Remove from Watchlist" : "Add to Watchlist"}
                      </button>
                    )}
                    {onStagePreBuy && onRemovePreBuy && (
                      <button
                        type="button"
                        onClick={() => {
                          setExportOpen(false);
                          if (prebuyItem) {
                            void onRemovePreBuy(s.symbol);
                          } else {
                            void onStagePreBuy(s.symbol, "researching");
                          }
                        }}
                        className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium"
                      >
                        <Plus className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
                        {prebuyItem ? "Remove from Pre-Buy" : "Stage in Pre-Buy"}
                      </button>
                    )}
                    <div className="my-1 border-t border-slate-800" />
                    <button
                      type="button"
                      onClick={() => {
                        setExportOpen(false);
                        const md = buildStockDetailMarkdown({
                          detail,
                          holding,
                          prebuyItem,
                          cachedMemo,
                          notes,
                          fairValuePrice: durability?.price_target?.base_target ?? null,
                          durability,
                          catalysts,
                        });
                        downloadTextFile(`${s.symbol}-research-brief.md`, md);
                      }}
                      className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium"
                    >
                      <Download className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                      Download Brief (.md)
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setExportOpen(false);
                        const md = buildStockDetailMarkdown({
                          detail,
                          holding,
                          prebuyItem,
                          cachedMemo,
                          notes,
                          fairValuePrice: durability?.price_target?.base_target ?? null,
                          durability,
                          catalysts,
                        });
                        void copyTextToClipboard(md).then((ok) => {
                          if (ok) {
                            setExportCopied(true);
                            window.setTimeout(() => setExportCopied(false), 1800);
                          }
                        });
                      }}
                      className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium"
                    >
                      <Copy className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                      Copy Markdown
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setExportOpen(false);
                        const md = buildStockDetailMarkdown({
                          detail,
                          holding,
                          prebuyItem,
                          cachedMemo,
                          notes,
                          fairValuePrice: durability?.price_target?.base_target ?? null,
                          durability,
                          catalysts,
                        });
                        openPrintableBrief(`${s.symbol} — Alpha Research Tearsheet`, md);
                      }}
                      className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium"
                    >
                      <Printer className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                      Print / Save PDF
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Compact Identity (left) | Unified KPI Metric Strip (right) */}
          <div className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5 min-w-0">
              <h1 className="text-xl font-bold tracking-tight text-slate-100">{s.symbol}</h1>
              {displayName && displayName !== s.symbol && (
                <span className="text-sm font-medium text-slate-400 truncate max-w-[260px]">
                  {displayName}
                </span>
              )}
              <span className={`px-2 py-0.5 rounded-md border text-xs font-semibold ${tierStyle(s.signal_tier)}`}>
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

            <div className="flex flex-wrap items-stretch rounded-xl bg-slate-950/90 border border-slate-800 divide-y sm:divide-y-0 sm:divide-x divide-slate-800">
              <div className="px-3.5 py-1.5 flex flex-col justify-center text-right min-w-[118px]">
                <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">Price</div>
                <div className="text-lg font-bold tabular-nums text-slate-100 leading-tight">
                  {fmtPrice(s.price)}
                </div>
                <div className={`text-[10.5px] tabular-nums font-medium ${up ? "text-emerald-400" : "text-rose-400"}`}>
                  {s.change !== null && s.change !== undefined ? `${s.change >= 0 ? "+" : ""}${s.change.toFixed(2)} ` : ""}
                  ({fmtPct(s.change_pct, true)})
                </div>
              </div>

              <div className="px-3.5 py-1.5 flex flex-col justify-center items-center text-center min-w-[96px]">
                <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                  <InfoTooltip term="detail_buy_score" showIcon>
                    <span>Buy Score</span>
                  </InfoTooltip>
                </div>
                <div className={`text-lg font-bold tabular-nums leading-tight ${scoreTextColor(s.composite_score)}`}>
                  {s.composite_score?.toFixed(1) ?? "—"}
                </div>
                {s.score_delta_7d != null ? (
                  <div
                    className={`text-[10px] font-semibold tabular-nums ${
                      s.score_delta_7d >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    {s.score_delta_7d >= 0 ? "▲ +" : "▼ "}
                    {s.score_delta_7d.toFixed(1)} (7D)
                  </div>
                ) : (
                  <div className="text-[10px] text-slate-500">/ 100</div>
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
                    className={`px-3.5 py-1.5 flex flex-col justify-center items-center text-center hover:bg-indigo-500/10 transition min-w-[106px] ${
                      !aiVerdict ? "rounded-r-xl" : ""
                    }`}
                    title={`Cycle-adjusted Base Target (Bear ${fmtPrice(
                      durability.price_target.bear_target
                    )} – Bull ${fmtPrice(durability.price_target.bull_target)}) · Click for breakdown`}
                  >
                    <div className="flex items-center justify-center gap-1 text-[10px] uppercase tracking-wider text-indigo-300 font-semibold">
                      <Target className="w-2.5 h-2.5" />
                      <InfoTooltip term="detail_model_pt">Model PT</InfoTooltip>
                      {(durability.price_target.is_custom || s.model_pt_is_custom) && (
                        <span className="px-1 py-0.5 rounded text-[8.5px] bg-indigo-500/25 border border-indigo-400/45 text-indigo-200 normal-case tracking-normal">
                          Custom
                        </span>
                      )}
                    </div>
                    <div
                      className={`text-lg font-bold tabular-nums leading-tight ${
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
                      className={`text-[10px] font-semibold tabular-nums ${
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
                    className={`px-3.5 py-1.5 flex flex-col justify-center items-center text-center min-w-[106px] ${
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
                  className="px-3.5 py-1.5 flex flex-col justify-center items-center text-center hover:bg-cyan-500/10 rounded-r-xl transition min-w-[112px]"
                  title="Jump to AI Investment Memo"
                >
                  <div className="flex items-center justify-center gap-1 text-[10px] uppercase tracking-wider text-cyan-300 font-semibold">
                    <Sparkles className="w-2.5 h-2.5" />
                    AI Memo
                  </div>
                  <div className="mt-1">
                    <AiRatingBadge verdict={aiVerdict} conviction={aiConviction} generatedAt={cachedMemo?.generated_at ?? s.ai_memo_at} />
                  </div>
                </button>
              )}
            </div>
          </div>

          {/* Folder-Style Tabular Sub-Navigation */}
          <div
            role="tablist"
            aria-label="Stock detail views"
            className="px-4 pt-1.5 bg-slate-950/75 border-t border-slate-800/80 flex flex-wrap items-end gap-1"
          >
            {(
              [
                { id: "overview", label: "Overview", icon: <BarChart3 className="w-3.5 h-3.5" /> },
                { id: "technicals", label: "Technicals", icon: <Activity className="w-3.5 h-3.5" /> },
                { id: "valuation", label: "Valuation", icon: <Target className="w-3.5 h-3.5" /> },
                { id: "quality", label: "Quality & Score", icon: <Award className="w-3.5 h-3.5" /> },
                { id: "fundamentals", label: "Fundamentals", icon: <TrendingUp className="w-3.5 h-3.5" /> },
                { id: "catalysts", label: "Earnings & News", icon: <Calendar className="w-3.5 h-3.5" /> },
                { id: "intel", label: "Intel & Flow", icon: <Radar className="w-3.5 h-3.5" /> },
              ] as const
            ).map((tab) => {
              const active = detailTab === tab.id;
              return (
                <button
                  key={tab.id}
                  role="tab"
                  aria-selected={active}
                  onClick={() => setDetailTab(tab.id)}
                  className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-t-lg text-xs font-semibold border-t border-x border-b-2 -mb-px transition ${
                    active
                      ? "bg-slate-900 border-t-slate-700/90 border-x-slate-700/90 border-b-cyan-400 text-cyan-300 shadow-sm"
                      : "bg-transparent border-t-transparent border-x-transparent border-b-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/45"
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
                  {tab.id === "catalysts" && recent7dVideoCount > 0 && (
                    <span
                      title={`${recent7dVideoCount} analyzed video(s) in last 7 days (${ytMentions.length} total)`}
                      className="px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-500/35 text-rose-300 text-[10px] font-bold leading-none tabular-nums"
                    >
                      {recent7dVideoCount} video{recent7dVideoCount > 1 ? "s" : ""} (7d)
                    </span>
                  )}
                  {tab.id === "intel" && s.has_recent_form4 && (
                    <span className="px-1.5 py-0.5 rounded bg-violet-500/20 border border-violet-500/35 text-violet-300 text-[10px] font-bold leading-none">
                      Form 4
                    </span>
                  )}
                </button>
              );
            })}
            {onOpenTickerLab && (
              <button
                type="button"
                onClick={() => onOpenTickerLab(s.symbol)}
                className="ml-auto mb-1.5 inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold border border-indigo-500/35 bg-indigo-500/10 text-indigo-200 hover:bg-indigo-500/20 transition"
                title={`Inspect ${s.symbol} metrics in Alpha Academy Live Ticker Lab`}
              >
                <GraduationCap className="w-3.5 h-3.5" />
                <span>Ticker Lab</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Scrollable Pre-Buy Status Strip & 52-Week Price Range Card */}
      {(prebuyItem || has52wRange) && (
        <div className="bg-slate-900/65 border border-slate-800 rounded-xl px-4 py-2.5 space-y-2.5">
          {prebuyItem && (
            <div className="space-y-2.5 text-xs">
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
                    Open Antechamber &rarr;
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
            <div className={`${prebuyItem ? "pt-2.5 border-t border-slate-800/70 " : ""}flex flex-wrap items-center gap-3 text-xs`}>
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
      )}

      {/* Unified Signals & Tactical Entry Guard Strip */}
      {((!s.is_benchmark && symbolGuard) ||
        watchouts.length > 0 ||
        Boolean(geoExposure?.exposed) ||
        headerBubbles.length > 0) && (() => {
        const seenLabels = new Set<string>();
        for (const w of watchouts) seenLabels.add(w.label.trim().toLowerCase());
        for (const b of headerBubbles) seenLabels.add(b.label.trim().toLowerCase());
        const guardTriggers = (!s.is_benchmark && symbolGuard?.triggers ? symbolGuard.triggers : []).filter(
          (tr) => !seenLabels.has(tr.label.trim().toLowerCase())
        );
        const hasGuardDetails = Boolean(
          !s.is_benchmark &&
            symbolGuard &&
            (symbolGuard.guard_headline || symbolGuard.guard_reasons.length > 0)
        );
        const guardCardTone =
          !s.is_benchmark && symbolGuard
            ? symbolGuard.knife_status === "stabilized"
              ? "bg-emerald-500/[0.05] border-emerald-500/35"
              : symbolGuard.knife_status === "falling_knife"
              ? "bg-rose-500/[0.06] border-rose-500/35"
              : "bg-slate-900/75 border-slate-800"
            : "bg-slate-900/75 border-slate-800";

        const riskBubbles = headerBubbles.filter(
          (b) => b.cls.includes("rose") || b.cls.includes("amber")
        );
        const bullBubbles = headerBubbles.filter(
          (b) => !b.cls.includes("rose") && !b.cls.includes("amber")
        );
        const riskTriggers = guardTriggers.filter(
          (tr) => tr.tone === "bearish" || tr.tone === "warning"
        );
        const bullTriggers = guardTriggers.filter(
          (tr) => tr.tone !== "bearish" && tr.tone !== "warning"
        );
        const hasShortFlow = Boolean(
          finraShort?.available && (finraShort.tone === "bearish" || finraShort.tone === "warning")
        );
        const hasBuzz = Boolean(
          retailBuzz?.trending &&
            retailBuzz.item &&
            (retailBuzz.item.crowding_level === "Surging Buzz" || retailBuzz.item.rank <= 30)
        );
        const riskCount = watchouts.length + riskBubbles.length + riskTriggers.length;
        const flowCount = (hasShortFlow ? 1 : 0) + (hasBuzz ? 1 : 0) + (geoExposure?.exposed ? 1 : 0);
        const bullCount = bullBubbles.length + bullTriggers.length;
        const laneCount = (riskCount > 0 ? 1 : 0) + (flowCount > 0 ? 1 : 0) + (bullCount > 0 ? 1 : 0);

        return (
          <div className={`rounded-xl border px-4 py-2.5 space-y-2.5 ${guardCardTone}`}>
            {/* Single-line Header */}
            <div className="flex flex-wrap items-center justify-between gap-2.5">
              <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                <Radar className="w-4 h-4 text-emerald-400 shrink-0" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-slate-200 mr-0.5">
                  <InfoTooltip term="detail_signals_guards" showIcon>
                    <span>Signals &amp; Guard</span>
                  </InfoTooltip>
                </span>

                {!s.is_benchmark && symbolGuard && (
                  <>
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10.5px] font-bold ${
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
                    <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[10.5px] font-extrabold text-emerald-300 tabular-nums">
                      Bargain {symbolGuard.bargain_score ?? 0}/100
                    </span>
                  </>
                )}

                {laneCount > 0 && (
                  <span className="px-2 py-0.5 rounded bg-slate-950/80 border border-slate-800 text-[10px] font-semibold tabular-nums flex items-center gap-1.5">
                    {riskCount > 0 && <span className="text-rose-300">{riskCount} Risk{riskCount > 1 ? "s" : ""}</span>}
                    {flowCount > 0 && <span className="text-amber-300">{flowCount} Flow</span>}
                    {bullCount > 0 && <span className="text-emerald-300">{bullCount} Bullish</span>}
                  </span>
                )}
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {hasGuardDetails && (
                  <button
                    type="button"
                    onClick={() => setGuardExpanded((prev) => !prev)}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-700/80 bg-slate-900/70 hover:bg-slate-800 text-[11px] font-semibold text-slate-300 hover:text-white transition"
                    title={guardExpanded ? "Collapse Entry Guard details" : "Expand Entry Guard details"}
                  >
                    <span>{guardExpanded ? "Hide" : "Details"}</span>
                    {guardExpanded ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                  </button>
                )}

                {!s.is_benchmark && symbolGuard && !holding && !prebuyItem && (onStageAndAutoPlan || onStagePreBuy) && (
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
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition"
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
            </div>

            {/* 3-Lane Decision Grid */}
            {guardExpanded && laneCount > 0 && (
              <div
                className={`grid grid-cols-1 gap-2.5 pt-2 border-t border-slate-800/70 ${
                  laneCount >= 3 ? "md:grid-cols-3" : laneCount === 2 ? "md:grid-cols-2" : ""
                }`}
              >
                {riskCount > 0 && (
                  <div className="rounded-lg bg-rose-500/[0.05] border border-rose-500/20 px-2.5 py-2 space-y-1.5">
                    <div className="text-[9.5px] font-bold uppercase tracking-wider text-rose-300">
                      Risks &amp; Guardrails ({riskCount})
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {watchouts.map((w) => (
                        <span
                          key={w.id}
                          title={w.title}
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${
                            w.tone === "rose"
                              ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                              : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                          }`}
                        >
                          {w.label}
                        </span>
                      ))}
                      {riskBubbles.map((b) => (
                        <span
                          key={b.id}
                          title={b.title}
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-bold whitespace-nowrap ${b.cls}`}
                        >
                          {b.label}
                        </span>
                      ))}
                      {riskTriggers.map((tr) => (
                        <span
                          key={tr.key}
                          title={tr.detail}
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${
                            tr.tone === "bearish"
                              ? "bg-rose-500/10 border-rose-500/30 text-rose-300"
                              : "bg-amber-500/10 border-amber-500/30 text-amber-300"
                          }`}
                        >
                          {tr.label}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {flowCount > 0 && (
                  <div className="rounded-lg bg-slate-950/60 border border-slate-800 px-2.5 py-2 space-y-1.5">
                    <div className="text-[9.5px] font-bold uppercase tracking-wider text-cyan-300">
                      Flow &amp; Positioning ({flowCount})
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {hasShortFlow && finraShort && (
                        <span
                          title={finraShort.summary || finraShort.regime}
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold tabular-nums ${
                            finraShort.tone === "bearish"
                              ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                              : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                          }`}
                        >
                          Short Flow {finraShort.avg_5d_pct != null ? `${finraShort.avg_5d_pct.toFixed(1)}%` : finraShort.regime}
                        </span>
                      )}
                      {hasBuzz && retailBuzz?.item && (
                        <span
                          title={retailBuzz.summary || `${retailBuzz.item.crowding_level} (contrarian crowding context)`}
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold tabular-nums ${
                            retailBuzz.item.crowding_level === "Surging Buzz"
                              ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                              : "bg-violet-500/15 border-violet-500/40 text-violet-200"
                          }`}
                        >
                          Buzz #{retailBuzz.item.rank} · {retailBuzz.item.mentions}
                          {retailBuzz.item.mention_ratio_24h != null && retailBuzz.item.mention_ratio_24h >= 1.5
                            ? ` (${retailBuzz.item.mention_ratio_24h.toFixed(1)}x)`
                            : ""}
                        </span>
                      )}
                      {geoExposure?.exposed && (
                        <button
                          type="button"
                          onClick={() => {
                            window.location.hash = `#/sitroom/theaters${
                              geoExposure.highest_theater
                                ? `?theater=${encodeURIComponent(geoExposure.highest_theater)}`
                                : ""
                            }`;
                          }}
                          title={geoExposure.summary || `${geoExposure.channel} (${geoExposure.sensitivity})`}
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-cyan-500/40 bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 text-[10px] font-semibold transition"
                        >
                          <ShieldAlert className="w-3 h-3" />
                          Geo: {geoExposure.channel}
                          {geoExposure.highest_score > 0 && (
                            <span className="text-[9.5px] text-cyan-300 tabular-nums">
                              · {geoExposure.highest_score}
                            </span>
                          )}
                        </button>
                      )}
                    </div>
                  </div>
                )}

                {bullCount > 0 && (
                  <div className="rounded-lg bg-emerald-500/[0.04] border border-emerald-500/20 px-2.5 py-2 space-y-1.5">
                    <div className="text-[9.5px] font-bold uppercase tracking-wider text-emerald-300">
                      Momentum &amp; Catalysts ({bullCount})
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {bullBubbles.map((b) => (
                        <span
                          key={b.id}
                          title={b.title}
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-bold whitespace-nowrap ${b.cls}`}
                        >
                          {b.label}
                        </span>
                      ))}
                      {bullTriggers.map((tr) => (
                        <span
                          key={tr.key}
                          title={tr.detail}
                          className="px-1.5 py-0.5 rounded border text-[10px] font-semibold bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                        >
                          {tr.label}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {guardExpanded && hasGuardDetails && symbolGuard && (
              <div className="pt-2 border-t border-slate-800/70 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
                {symbolGuard.guard_headline && (
                  <span className="text-slate-200 font-medium">{symbolGuard.guard_headline}</span>
                )}
                {symbolGuard.guard_reasons.map((reason, idx) => (
                  <span key={idx} className="text-[11px] text-slate-400">
                    · {reason}
                  </span>
                ))}
              </div>
            )}
          </div>
        );
      })()}

      {/* TAB 1: Overview */}
      {detailTab === "overview" && (
        <div className="space-y-5">
          <CompanyProfileCard
            symbol={s.symbol}
            companyName={displayName}
            sector={s.sector}
            profile={effectiveProfile}
            officialYouTubeUrl={officialYoutube?.channel_url}
            loading={catalystsLoading && !effectiveProfile}
          />

          <CandlestickChart
            symbol={s.symbol}
            chart={detail.chart}
            period={period}
            onPeriodChange={setPeriod}
            loading={loading && !!detail}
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

          <InvestmentThesisCard symbol={s.symbol} />

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-400 mb-2">
                  Valuation & Growth
                </h3>
                <MetricRow label="Market Cap" value={fmtCompact(s.market_cap, true)} metricKey="market_cap" />
                <MetricRow label="Forward P/E" value={fmtNum(s.pe_fwd, 2, "x")} metricKey="pe_fwd" />
                <MetricRow label="PEG Forward" value={fmtNum(s.peg_fwd, 2)} metricKey="peg_fwd" />
                <MetricRow label="Price / Cash Flow" value={fmtNum(s.price_to_cf, 2, "x")} metricKey="price_to_cf" />
                <MetricRow label="EPS Growth (FWD)" value={fmtPct(s.eps_growth_fwd)} metricKey="eps_growth_fwd" />
                <MetricRow label="Revenue Growth (FWD)" value={fmtPct(s.revenue_fwd)} metricKey="revenue_fwd" />
                <MetricRow label="EBITDA Growth (FWD)" value={fmtPct(s.ebitda_fwd)} metricKey="ebitda_fwd" />
                <MetricRow
                  label="EPS Actual vs Est"
                  metricKey="eps_actual"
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
                <MetricRow label="Total Cash" value={fmtCompact(s.total_cash, true)} metricKey="total_cash" />
                <MetricRow label="Debt / FCF" value={fmtNum(s.debt_to_fcf, 2, "x")} metricKey="debt_to_fcf" />
                <MetricRow label="LT Debt / Capital" value={fmtPct(s.lt_debt_to_cap)} metricKey="lt_debt_to_cap" />
                <MetricRow label="24M Beta" value={fmtNum(s.beta_24m, 2)} metricKey="beta_24m" />
                <MetricRow label="Short Interest" value={fmtPct(s.short_interest)} metricKey="short_interest" />
                <MetricRow label="Insider Ownership" value={fmtPct(s.insider_pct)} metricKey="insider_pct" />
                <MetricRow label="Div Yield (FWD / 4Y)" value={`${fmtPct(s.yield_fwd)} / ${fmtPct(s.yield_4y_avg)}`} metricKey="yield_fwd" />
                <MetricRow
                  label="Payout / Growth Yrs"
                  metricKey="payout_ratio"
                  value={`${fmtPct(s.payout_ratio)} / ${s.div_years_growth ?? "—"} yrs`}
                />
              </div>
            </div>

            <div className="space-y-5">
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3 h-full">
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
                  rows={8}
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
              onClick={() => setDetailTab("intel")}
              className="text-left bg-slate-900/70 hover:bg-slate-800/70 border border-slate-800 hover:border-violet-500/40 rounded-xl p-3.5 space-y-1 transition"
            >
              <div className="text-[11px] text-slate-400">SEC EDGAR Form 4 Filings</div>
              <div className={`text-lg font-bold ${s.has_recent_form4 ? "text-violet-400" : "text-slate-400"}`}>
                {s.has_recent_form4 ? "Recent Filing" : "None in Feed"}
              </div>
              <div className="text-[10px] text-violet-300/80">
                View in Intel &amp; Flow &rarr;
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

      {/* TAB 3: Valuation (Unified Single-Stock Studio) */}
      {detailTab === "valuation" && (
        <div className="space-y-5">
          <div id="model-price-target">
            <StockValuationStudio
              symbol={s.symbol}
              stock={s}
              priceTarget={durability?.price_target}
              targetHistory={durability?.target_history}
              durabilityLoading={durabilityLoading}
              wallStreetTargetFallback={catalysts?.analyst_targets?.target_mean}
              plottedOnChart={plotModelTargets}
              onTogglePlotOnChart={() => setPlotModelTargets((v) => !v)}
              onViewOnChart={() => setDetailTab("overview")}
              onOpenBookLedger={onOpenBookLedger}
              synthesizing={synthesizingPt}
              onSynthesizeEvidence={async (force = false) => {
                setSynthesizingPt(true);
                try {
                  const res = await api.synthesizePtEvidence(s.symbol, force);
                  if (res.price_target) {
                    setDurability((prev) =>
                      prev ? { ...prev, price_target: res.price_target } : prev
                    );
                  }
                } catch (err) {
                  setError(err instanceof Error ? err.message : "AI Valuation Synthesis failed.");
                } finally {
                  setSynthesizingPt(false);
                }
              }}
              onClearSynthesis={async () => {
                setSynthesizingPt(true);
                try {
                  const res = await api.clearPtSynthesis(s.symbol);
                  if (res.price_target) {
                    setDurability((prev) =>
                      prev ? { ...prev, price_target: res.price_target } : prev
                    );
                  }
                } finally {
                  setSynthesizingPt(false);
                }
              }}
              onStageFromModel={
                onUpdatePreBuyPlan ? (patch) => onUpdatePreBuyPlan(s.symbol, patch) : undefined
              }
              onPtPublished={async () => {
                await handleRefreshDurability();
                if (onPtPublished) await onPtPublished();
              }}
            />
          </div>

          <AnalystTargetsCard
            targets={catalysts?.analyst_targets}
            currentPrice={s.price}
            fairValuePrice={durability?.price_target?.base_target ?? null}
          />
        </div>
      )}

      {/* TAB 4: Quality & Score */}
      {detailTab === "quality" && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            <ScoreBreakdown stock={s} />
            <ScoreHistoryCard history={detail.score_history ?? []} />
          </div>

          <DurabilityCycleCard
            durability={durability}
            loading={durabilityLoading}
            onRefresh={handleRefreshDurability}
            onSelectStock={onSelectStock}
          />
        </div>
      )}

      {/* TAB 5: Fundamentals */}
      {detailTab === "fundamentals" && (
        <div className="space-y-4">
          <FundamentalChartWorkbench
            initialSymbols={[s.symbol]}
            availableSymbols={watchlist.map((w) => w.symbol)}
          />
        </div>
      )}

      {/* TAB 6: Earnings & News (Primary Sources) */}
      {detailTab === "catalysts" && (
        <div className="space-y-5">
          <SecFilingsAndCallCard
            symbol={s.symbol}
            companyWebsite={catalysts?.company_profile?.website}
            officialYoutube={officialYoutube}
            onOfficialYoutubeUpdated={setOfficialYoutube}
          />

          <StockYouTubeMentionsCard symbol={s.symbol} mentions={ytMentions} />

          <CatalystsPanel catalysts={catalysts} loading={catalystsLoading} />
        </div>
      )}

      {/* TAB 7: Intel & Flow */}
      {detailTab === "intel" && (
        <div className="space-y-5">
          <StockInsiderCard symbol={s.symbol} hasRecentForm4={s.has_recent_form4} />

          <AlexandriaAltDataCard symbol={s.symbol} />

          <FederalContractsCard symbol={s.symbol} />

          <FinraShortFlowCard
            symbol={s.symbol}
            isBenchmark={s.is_benchmark === 1}
            onLoaded={setFinraShort}
          />

          <FinnhubPulseCard symbol={s.symbol} isBenchmark={s.is_benchmark === 1} />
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
  );
};
