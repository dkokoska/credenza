import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowLeftRight,
  ArrowUp,
  ArrowUpDown,
  BarChart3,
  BookOpen,
  Calendar,
  Check,
  ChevronDown,
  ChevronUp,
  Compass,
  Cpu,
  Database,
  DollarSign,
  Download,
  GitCompare,
  History,
  Minus,
  Pencil,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Table2,
  Target,
  Trash2,
  Upload,
  Wrench,
  X,
} from "lucide-react";
import { api } from "../api";
import { folderTabClass } from "../../../core/components/FolderTabBar";
import { AiRatingBadge } from "../components/AiRatingBadge";
import { PriceSparkline1W } from "../components/PriceSparkline1W";
import { daysUntil } from "../components/CatalystsPanel";
import { ClosedTradesPanel } from "../components/ClosedTradesPanel";
import { PlaybookGuardrailsStrip, type PlaybookFilterMode } from "../components/PlaybookGuardrailsStrip";
import { PortfolioAnalyticsPanels } from "../components/PortfolioAnalyticsPanels";
import { PortfolioBrinsonPanel } from "../components/PortfolioBrinsonPanel";
import { PortfolioChartsPanel } from "../components/PortfolioChartsPanel";
import { PortfolioCsvModal } from "../components/PortfolioCsvModal";
import { PortfolioPerformanceCard } from "../components/PortfolioPerformanceCard";
import { PortfolioRebalancerModal } from "../components/PortfolioRebalancerModal";
import { PortfolioRiskXRayPanel } from "../components/PortfolioRiskXRayPanel";
import { PortfolioTradeModal } from "../components/PortfolioTradeModal";
import { ShadowAccountPanel } from "../components/ShadowAccountPanel";
import type { SwapSimulatorSeed } from "../components/SwapSimulatorModal";
import type {
  HoldingThesisStatus,
  MacroHorizonResponse,
  PortfolioAiReviewResponse,
  PortfolioHoldingItem,
  PortfolioSummaryResponse,
  PositionSleeve,
  StockSummary,
} from "../types";
import { fmtNum, fmtPct, fmtPrice, scoreTextColor, tierStyle } from "../utils/format";
import {
  evaluateHoldingStance,
  type HoldingStance,
  type StanceBucket,
} from "../utils/portfolioStance";

interface Props {
  watchlist: StockSummary[];
  refreshVersion?: number;
  portfolioVersion?: number;
  onSelectStock: (symbol: string) => void;
  onCompareSymbols?: (symbols: string[]) => void;
  onOpenPlaybook?: () => void;
  onOpenSwapSimulator?: (seed?: Partial<SwapSimulatorSeed>) => void;
  onOpenMacroHorizon?: () => void;
  onOpenPtBuilder?: (symbol: string) => void;
  onPortfolioChanged?: () => void;
}

type SortKey =
  | "symbol"
  | "market_value"
  | "weight_pct"
  | "day_pnl"
  | "total_pnl"
  | "total_pnl_pct"
  | "annual_dividend"
  | "composite_score"
  | "model_upside_pct"
  | "change_1w_pct"
  | "rsi_14"
  | "stance";

function shortTierLabel(tier?: string | null): string {
  if (!tier) return "";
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

function formatShortEarningsBadge(raw?: string | null, dEarn?: number | null): string | null {
  if (!raw) return null;
  if (dEarn != null && dEarn >= 0) return `E ${dEarn}d`;
  const iso = String(raw).trim().slice(0, 10);
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
    const dt = new Date(`${iso}T00:00:00`);
    if (!Number.isNaN(dt.getTime())) {
      return `E ${dt.toLocaleDateString("en-US", { month: "short", day: "numeric" })}`;
    }
  }
  return `E ${raw}`;
}

function stanceBadgeCls(tone: HoldingStance["tone"]): string {
  if (tone === "rose") return "bg-rose-500/15 border-rose-500/45 text-rose-300";
  if (tone === "amber") return "bg-amber-500/15 border-amber-500/45 text-amber-300";
  if (tone === "cyan") return "bg-cyan-500/15 border-cyan-500/45 text-cyan-300";
  if (tone === "emerald") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  return "bg-slate-800/80 border-slate-700 text-slate-300";
}

type PortfolioTab = "holdings" | "charts" | "sold" | "activity" | "dividends" | "ai";

function fmtCompactUsd(val: number): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(2).replace(/\.00$/, "")}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(1).replace(/\.0$/, "")}k`;
  return `${sign}$${Math.round(abs).toLocaleString("en-US")}`;
}

function fmtSignedCurrency(val: number): string {
  const sign = val >= 0 ? "+" : "-";
  return `${sign}$${Math.abs(val).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function fmtMoney(val: number): string {
  return `$${val.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatNextDivDate(
  exDivDate?: string | null,
  payoutDate?: string | null,
  freq?: string | null
): { label: string; tone: "amber" | "cyan" | "emerald" | "muted"; title: string } | null {
  const parseLocal = (raw?: string | null): Date | null => {
    if (!raw) return null;
    const iso = String(raw).trim().slice(0, 10);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return null;
    const d = new Date(`${iso}T00:00:00`);
    return Number.isNaN(d.getTime()) ? null : d;
  };
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const daysUntil = (d: Date) => Math.round((d.getTime() - today.getTime()) / 86_400_000);
  const shortFmt = (d: Date) =>
    d.toLocaleDateString("en-US", { month: "short", day: "numeric" });

  const exD = parseLocal(exDivDate);
  const payD = parseLocal(payoutDate);
  if (!exD && !payD) return null;

  const metaParts: string[] = [];
  if (exDivDate) metaParts.push(`Ex-Div: ${String(exDivDate).slice(0, 10)}`);
  if (payoutDate) metaParts.push(`Pay Date: ${String(payoutDate).slice(0, 10)}`);
  if (freq) metaParts.push(`Frequency: ${freq}`);
  const title = metaParts.join(" · ");

  const daysEx = exD ? daysUntil(exD) : null;
  const daysPay = payD ? daysUntil(payD) : null;

  if (exD && daysEx !== null && daysEx >= 0) {
    return {
      label: daysEx <= 14 ? `Ex ${shortFmt(exD)} · ${daysEx}d` : `Ex ${shortFmt(exD)}`,
      tone: daysEx <= 14 ? "amber" : "cyan",
      title,
    };
  }
  if (payD && daysPay !== null && daysPay >= 0) {
    return {
      label: `Pay ${shortFmt(payD)}`,
      tone: "emerald",
      title,
    };
  }
  if (exD) {
    return { label: `Ex ${shortFmt(exD)}`, tone: "muted", title };
  }
  if (payD) {
    return { label: `Pay ${shortFmt(payD)}`, tone: "muted", title };
  }
  return null;
}

function gradeBadgeStyle(grade: string): string {
  if (grade.startsWith("A")) return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (grade.startsWith("B")) return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
  if (grade.startsWith("C")) return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  return "bg-rose-500/15 border-rose-500/40 text-rose-300";
}

function sleeveBadge(sleeve?: string): { label: string; cls: string; title: string } {
  const s = String(sleeve || "core").toLowerCase();
  if (s === "swing") {
    return {
      label: "Swing",
      cls: "bg-amber-500/15 border-amber-500/40 text-amber-300",
      title: "Tactical Swing sleeve: strict stop & profit-target discipline",
    };
  }
  if (s === "turnaround") {
    return {
      label: "Turn",
      cls: "bg-violet-500/15 border-violet-500/40 text-violet-300",
      title: "Turnaround / Income sleeve: wider stop tolerance through thesis reset",
    };
  }
  return {
    label: "Core",
    cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
    title: "Core Compounder sleeve: tolerate normal pullbacks unless thesis or cap breaks",
  };
}

export const PortfolioPage: React.FC<Props> = ({
  watchlist,
  refreshVersion = 0,
  portfolioVersion = 0,
  onSelectStock,
  onCompareSymbols,
  onOpenPlaybook,
  onOpenSwapSimulator,
  onOpenMacroHorizon,
  onOpenPtBuilder,
  onPortfolioChanged,
}) => {
  const [data, setData] = useState<PortfolioSummaryResponse | null>(null);
  const [macroHorizon, setMacroHorizon] = useState<MacroHorizonResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<PortfolioTab>("holdings");
  const [chartsSubTab, setChartsSubTab] = useState<"performance" | "risk_xray" | "brinson" | "correlation">("performance");
  const [soldSubTab, setSoldSubTab] = useState<"closed" | "shadow">("closed");
  const [rebalancerOpen, setRebalancerOpen] = useState(false);
  const [thesisStatuses, setThesisStatuses] = useState<Record<string, HoldingThesisStatus>>({});
  const [showAddForm, setShowAddForm] = useState(false);

  // Cash form
  const [cashInput, setCashInput] = useState("0");
  const [cashApyInput, setCashApyInput] = useState("3.25");
  const [savingCash, setSavingCash] = useState(false);

  // Add holding form
  const [symbolInput, setSymbolInput] = useState("");
  const [sharesInput, setSharesInput] = useState("");
  const [costInput, setCostInput] = useState("");
  const [stopInput, setStopInput] = useState("");
  const [targetInput, setTargetInput] = useState("");
  const [targetWtInput, setTargetWtInput] = useState("");
  const [sleeveInput, setSleeveInput] = useState<PositionSleeve>("core");
  const [notesInput, setNotesInput] = useState("");
  const [addAdjustCash, setAddAdjustCash] = useState(true);
  const [adding, setAdding] = useState(false);

  // Inline row editing & delete confirmation
  const [editingSym, setEditingSym] = useState<string | null>(null);
  const [editShares, setEditShares] = useState("");
  const [editCost, setEditCost] = useState("");
  const [editStop, setEditStop] = useState("");
  const [editTarget, setEditTarget] = useState("");
  const [editTargetWt, setEditTargetWt] = useState("");
  const [editSleeve, setEditSleeve] = useState<PositionSleeve>("core");
  const [editNotes, setEditNotes] = useState("");
  const [editAdjustCash, setEditAdjustCash] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [confirmDeleteSym, setConfirmDeleteSym] = useState<string | null>(null);

  // Trade modal & quick cash flow
  const [tradeTarget, setTradeTarget] = useState<{
    holding: PortfolioHoldingItem;
    action: "buy" | "sell";
  } | null>(null);
  const [cashFlowMode, setCashFlowMode] = useState<"deposit" | "withdraw" | null>(null);
  const [cashPanelMode, setCashPanelMode] = useState<"edit" | "deposit" | "withdraw" | null>(null);
  const [cashFlowAmt, setCashFlowAmt] = useState("");
  const [cashFlowLoading, setCashFlowLoading] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [csvModalOpen, setCsvModalOpen] = useState(false);
  const [backupBusy, setBackupBusy] = useState(false);
  const toolsRef = useRef<HTMLDivElement | null>(null);

  // Sorting & Decision Filter
  const [sortKey, setSortKey] = useState<SortKey>("market_value");
  const [sortAsc, setSortAsc] = useState(false);
  const [stanceFilter, setStanceFilter] = useState<"all" | StanceBucket>("all");
  const [macroFilter, setMacroFilter] = useState<"all" | "tailwind" | "headwind">("all");
  const [playbookFilter, setPlaybookFilter] = useState<PlaybookFilterMode>("all");
  const [expandedSym, setExpandedSym] = useState<string | null>(null);

  // AI Portfolio Health Review
  const [review, setReview] = useState<PortfolioAiReviewResponse | null>(null);
  const [reviewStale, setReviewStale] = useState(false);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [valRefreshing, setValRefreshing] = useState(false);
  const [autoPlanningLevels, setAutoPlanningLevels] = useState(false);
  const [recalcSym, setRecalcSym] = useState<string | null>(null);
  const portfolioReqSeqRef = useRef(0);

  const syncCashFields = (res: PortfolioSummaryResponse) => {
    setData(res);
    setCashInput(String(res.cash));
    if (res.cash_apy_pct != null) {
      setCashApyInput(String(res.cash_apy_pct));
    }
  };

  const loadPortfolio = async () => {
    const seq = ++portfolioReqSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const [res, ts] = await Promise.all([
        api.getPortfolio(true).catch(() => api.getPortfolio(false)),
        api.getHoldingThesisStatuses().catch(() => null),
      ]);
      if (portfolioReqSeqRef.current !== seq) return;
      syncCashFields(res);
      if (ts) setThesisStatuses(ts);
    } catch (err) {
      if (portfolioReqSeqRef.current === seq) {
        setError(err instanceof Error ? err.message : "Failed to load portfolio");
      }
    } finally {
      if (portfolioReqSeqRef.current === seq) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    loadPortfolio();
  }, [refreshVersion, portfolioVersion]);

  useEffect(() => {
    api
      .getCachedPortfolioReview()
      .then((res) => {
        if (res) setReview(res);
      })
      .catch(() => {});
    api
      .getMacroHorizon(false)
      .then((mh) => {
        if (mh) setMacroHorizon(mh);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const onOpenCsv = () => setCsvModalOpen(true);
    window.addEventListener("alpha:open-csv-import", onOpenCsv);
    return () => window.removeEventListener("alpha:open-csv-import", onOpenCsv);
  }, []);

  useEffect(() => {
    if (!toolsOpen) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (toolsRef.current && !toolsRef.current.contains(ev.target as Node)) {
        setToolsOpen(false);
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setToolsOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [toolsOpen]);

  const handleRefreshValuations = async () => {
    const syms = (data?.holdings ?? []).map((h) => h.symbol);
    if (syms.length === 0 || valRefreshing) return;
    setValRefreshing(true);
    setError(null);
    try {
      await api.refreshValuations(syms, false);
      await loadPortfolio();
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compute model price targets");
    } finally {
      setValRefreshing(false);
    }
  };

  const handleAutoPlanLevels = async (opts?: { symbol?: string; overwrite?: boolean }) => {
    const targetSym = opts?.symbol;
    const overwrite = Boolean(opts?.overwrite);
    if (!targetSym && overwrite) {
      if (
        !window.confirm(
          "Recalculate 2× ATR Stop Loss and Price Target for all holdings? This will overwrite any manual stops and targets."
        )
      ) {
        return;
      }
    }
    if (targetSym) setRecalcSym(targetSym);
    else setAutoPlanningLevels(true);
    setError(null);
    try {
      const updated = await api.autoPlanPortfolioLevels({
        ...(targetSym ? { symbol: targetSym } : {}),
        atr_multiplier: 2.0,
        overwrite,
      });
      syncCashFields(updated);
      if (review) setReviewStale(true);
      if (targetSym && editingSym === targetSym) {
        const refRow = updated.holdings.find((x) => x.symbol === targetSym);
        if (refRow) {
          setEditStop(refRow.stop_loss != null ? String(refRow.stop_loss) : "");
          setEditTarget(refRow.price_target != null ? String(refRow.price_target) : "");
        }
      }
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to auto-plan stops & targets");
    } finally {
      if (targetSym) setRecalcSym(null);
      else setAutoPlanningLevels(false);
    }
  };

  const handleSaveCash = async (e: React.FormEvent) => {
    e.preventDefault();
    const num = Number(cashInput);
    const apy = Number(cashApyInput);
    if (!Number.isFinite(num) || num < 0) {
      setError("Cash balance must be a valid non-negative number.");
      return;
    }
    if (!Number.isFinite(apy) || apy < 0 || apy > 25) {
      setError("Cash APY % must be between 0 and 25.");
      return;
    }
    setSavingCash(true);
    setError(null);
    try {
      const res = await api.updatePortfolioCash(num, apy);
      syncCashFields(res);
      setCashPanelMode(null);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update cash balance");
    } finally {
      setSavingCash(false);
    }
  };

  const handleCashFlow = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cashFlowMode) return;
    const amt = Number(cashFlowAmt);
    if (!Number.isFinite(amt) || amt <= 0) {
      setError("Enter a positive dollar amount for cash flow.");
      return;
    }
    setCashFlowLoading(true);
    setError(null);
    try {
      const res = await api.applyPortfolioCashFlow({
        action: cashFlowMode,
        amount: amt,
      });
      syncCashFields(res);
      setCashFlowAmt("");
      setCashFlowMode(null);
      setCashPanelMode(null);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record cash flow");
    } finally {
      setCashFlowLoading(false);
    }
  };

  const addEstValue = useMemo(() => {
    const sh = Number(sharesInput);
    if (!Number.isFinite(sh) || sh <= 0) return null;
    const sym = symbolInput.trim().toUpperCase();
    const wlMatch = watchlist?.find((w) => w.symbol.toUpperCase() === sym);
    const holdingMatch = data?.holdings.find((h) => h.symbol.toUpperCase() === sym);
    const px =
      (Number(costInput) > 0 ? Number(costInput) : null) ??
      wlMatch?.price ??
      holdingMatch?.price ??
      null;
    if (!px || px <= 0) return null;
    return sh * px;
  }, [sharesInput, costInput, symbolInput, watchlist, data]);

  const applyPositionSizePct = (pct: number) => {
    if (!data || data.total_value <= 0) return;
    const sym = symbolInput.trim().toUpperCase();
    const wlMatch = watchlist?.find((w) => w.symbol.toUpperCase() === sym);
    const holdingMatch = data.holdings.find((h) => h.symbol.toUpperCase() === sym);
    const refPrice =
      (Number(costInput) > 0 ? Number(costInput) : null) ??
      wlMatch?.price ??
      holdingMatch?.price ??
      null;
    if (!refPrice || refPrice <= 0) {
      setError("Enter an Avg Cost ($) or select a ticker with a current price to size by %.");
      return;
    }
    const targetDollars = data.total_value * (pct / 100);
    const computedShares = Math.max(0.01, Math.floor((targetDollars / refPrice) * 100) / 100);
    setSharesInput(String(computedShares));
    if (!costInput.trim() && refPrice > 0) {
      setCostInput(refPrice.toFixed(2));
    }
    if (!targetWtInput.trim()) {
      setTargetWtInput(String(pct));
    }
    setError(null);
  };

  const handleAddHolding = async (e: React.FormEvent) => {
    e.preventDefault();
    const sym = symbolInput.trim().toUpperCase();
    const shares = Number(sharesInput);
    const avg_cost = Number(costInput);
    const stop_loss = stopInput.trim() ? Number(stopInput) : null;
    const price_target = targetInput.trim() ? Number(targetInput) : null;
    const target_weight_pct = targetWtInput.trim() ? Number(targetWtInput) : null;
    if (!sym || !Number.isFinite(shares) || shares <= 0 || !Number.isFinite(avg_cost) || avg_cost < 0) {
      setError("Enter a valid ticker symbol, positive share count, and non-negative cost basis.");
      return;
    }
    if (
      (stop_loss !== null && (!Number.isFinite(stop_loss) || stop_loss < 0)) ||
      (price_target !== null && (!Number.isFinite(price_target) || price_target < 0)) ||
      (target_weight_pct !== null && (!Number.isFinite(target_weight_pct) || target_weight_pct < 0 || target_weight_pct > 100))
    ) {
      setError("Stop loss, target price, and target weight % (0–100) must be valid numbers.");
      return;
    }
    setAdding(true);
    setError(null);
    try {
      const res = await api.addPortfolioHolding({
        symbol: sym,
        shares,
        avg_cost,
        stop_loss,
        price_target,
        target_weight_pct,
        sleeve: sleeveInput,
        notes: notesInput.trim(),
        adjust_cash: addAdjustCash,
      });
      syncCashFields(res);
      setSymbolInput("");
      setSharesInput("");
      setCostInput("");
      setStopInput("");
      setTargetInput("");
      setTargetWtInput("");
      setSleeveInput("core");
      setNotesInput("");
      setShowAddForm(false);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add holding");
    } finally {
      setAdding(false);
    }
  };

  const startEditing = (h: PortfolioHoldingItem) => {
    setConfirmDeleteSym(null);
    setExpandedSym(h.symbol);
    setEditingSym(h.symbol);
    setEditShares(String(h.shares));
    setEditCost(String(h.avg_cost));
    setEditStop(h.stop_loss != null ? String(h.stop_loss) : "");
    setEditTarget(h.price_target != null ? String(h.price_target) : "");
    setEditTargetWt(h.target_weight_pct != null ? String(h.target_weight_pct) : "");
    const sl = String(h.sleeve || "core").toLowerCase();
    setEditSleeve((sl === "swing" || sl === "turnaround" ? sl : "core") as PositionSleeve);
    setEditNotes(h.notes || "");
    setEditAdjustCash(false);
  };

  const handleQuickSleeveChange = async (sym: string, sleeve: PositionSleeve) => {
    setError(null);
    try {
      const res = await api.updateHoldingSleeve(sym, sleeve);
      syncCashFields(res);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update holding sleeve");
    }
  };

  const handleSaveEdit = async (sym: string) => {
    const shares = Number(editShares);
    const avg_cost = Number(editCost);
    const stop_loss = editStop.trim() ? Number(editStop) : null;
    const price_target = editTarget.trim() ? Number(editTarget) : null;
    const target_weight_pct = editTargetWt.trim() ? Number(editTargetWt) : null;
    if (!Number.isFinite(shares) || shares <= 0 || !Number.isFinite(avg_cost) || avg_cost < 0) {
      setError("Shares must be > 0 and Avg Cost must be ≥ 0.");
      return;
    }
    if (
      (stop_loss !== null && (!Number.isFinite(stop_loss) || stop_loss < 0)) ||
      (price_target !== null && (!Number.isFinite(price_target) || price_target < 0)) ||
      (target_weight_pct !== null && (!Number.isFinite(target_weight_pct) || target_weight_pct < 0 || target_weight_pct > 100))
    ) {
      setError("Stop loss, target price, and target weight % (0–100) must be valid numbers.");
      return;
    }
    setSavingEdit(true);
    setError(null);
    try {
      const res = await api.updatePortfolioHolding(sym, {
        shares,
        avg_cost,
        stop_loss,
        price_target,
        target_weight_pct,
        sleeve: editSleeve,
        notes: editNotes.trim(),
        adjust_cash: editAdjustCash,
      });
      syncCashFields(res);
      setEditingSym(null);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update holding");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDelete = async (sym: string, adjustCash = false) => {
    setError(null);
    try {
      const res = await api.deletePortfolioHolding(sym, adjustCash);
      syncCashFields(res);
      if (editingSym === sym) setEditingSym(null);
      setConfirmDeleteSym(null);
      if (review) setReviewStale(true);
      onPortfolioChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete holding");
    }
  };

  const handleRunReview = async (forceRefresh = false, localOnly = false) => {
    setReviewLoading(true);
    setReviewError(null);
    try {
      const res = await api.generatePortfolioReview(forceRefresh, localOnly);
      setReview(res);
      setReviewStale(false);
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : "Failed to run AI portfolio review");
    } finally {
      setReviewLoading(false);
    }
  };

  const stanceData = useMemo(() => {
    const map = new Map<string, HoldingStance>();
    const counts: Record<StanceBucket, number> = {
      action: 0,
      add: 0,
      working: 0,
      hold: 0,
    };
    const totalVal = data?.total_value ?? 0;
    for (const h of data?.holdings ?? []) {
      const st = evaluateHoldingStance(h, totalVal);
      map.set(h.symbol, st);
      counts[st.bucket] += 1;
    }
    return { map, counts };
  }, [data?.holdings, data?.total_value]);

  const macroCounts = useMemo(() => {
    let tailwind = 0;
    let headwind = 0;
    for (const h of data?.holdings ?? []) {
      if (h.macro_sector_stance === "tailwind") tailwind += 1;
      else if (h.macro_sector_stance === "headwind") headwind += 1;
    }
    return { tailwind, headwind };
  }, [data?.holdings]);

  const sortedHoldings = useMemo(() => {
    const capSet = new Set(data?.position_cap_breaches ?? []);
    const dustSet = new Set(data?.sub_floor_positions ?? []);
    const sectorBreaches = (data?.sector_cap_breaches ?? []).map((b) => b.toLowerCase());

    const base = (data?.holdings ?? []).filter((h) => {
      if (stanceFilter !== "all" && stanceData.map.get(h.symbol)?.bucket !== stanceFilter) {
        return false;
      }
      if (macroFilter !== "all" && h.macro_sector_stance !== macroFilter) {
        return false;
      }
      if (playbookFilter === "overweight") {
        const hasFlag = (h.risk_flags ?? []).some(
          (f) => f.toLowerCase().includes("cap") && !f.toLowerCase().includes("sector")
        );
        if (!capSet.has(h.symbol) && !hasFlag) return false;
      } else if (playbookFilter === "dust") {
        if (!dustSet.has(h.symbol)) return false;
      } else if (playbookFilter === "sector_cap") {
        const sec = (h.sector || "").toLowerCase();
        if (!sec || !sectorBreaches.some((b) => b.startsWith(sec))) return false;
      } else if (playbookFilter === "no_fly") {
        if (!h.no_fly_matches || h.no_fly_matches.length === 0) return false;
      }
      return true;
    });
    const list = [...base];
    list.sort((a, b) => {
      if (sortKey === "symbol") {
        return sortAsc ? a.symbol.localeCompare(b.symbol) : b.symbol.localeCompare(a.symbol);
      }
      if (sortKey === "stance") {
        const pa = stanceData.map.get(a.symbol)?.priority ?? 0;
        const pb = stanceData.map.get(b.symbol)?.priority ?? 0;
        if (pa !== pb) return sortAsc ? pa - pb : pb - pa;
        return b.market_value - a.market_value;
      }
      const va = (a[sortKey] as number | null | undefined) ?? -Infinity;
      const vb = (b[sortKey] as number | null | undefined) ?? -Infinity;
      return sortAsc ? va - vb : vb - va;
    });
    return list;
  }, [
    data?.holdings,
    data?.position_cap_breaches,
    data?.sub_floor_positions,
    data?.sector_cap_breaches,
    sortKey,
    sortAsc,
    stanceFilter,
    macroFilter,
    playbookFilter,
    stanceData,
  ]);

  const handleSort = (key: SortKey) => {
    if (sortKey === key) setSortAsc((a) => !a);
    else {
      setSortKey(key);
      setSortAsc(key === "symbol");
    }
  };

  const SortIcon: React.FC<{ col: SortKey }> = ({ col }) => {
    if (sortKey !== col) return <ArrowUpDown className="w-3 h-3 opacity-40" />;
    return sortAsc ? <ArrowUp className="w-3 h-3 text-cyan-400" /> : <ArrowDown className="w-3 h-3 text-cyan-400" />;
  };

  if (loading && !data) {
    return <div className="py-16 text-center text-sm text-slate-400">Loading portfolio...</div>;
  }

  const cashPct = data && data.total_value > 0 ? (data.cash / data.total_value) * 100 : 0;
  const missingRiskCount = (data?.holdings ?? []).filter(
    (h) => h.stop_loss == null || h.price_target == null
  ).length;

  return (
    <div className="space-y-3.5">
      {error && (
        <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="text-rose-400 hover:text-rose-200">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Sticky Unified KPI Strip + Folder-Style Tabular Navigation */}
      {data && (() => {
        const soonExDivCount = (data.upcoming_dividends ?? []).filter(
          (d) => d.days_until_ex != null && d.days_until_ex >= 0 && d.days_until_ex <= 14
        ).length;
        const txCount = data.recent_transactions?.length ?? 0;
        const divCount = data.upcoming_dividends?.length ?? 0;
        const addFormOpen = showAddForm || data.holdings.length === 0;
        const tabCls = folderTabClass;

        return (
          <>
            <div className="sticky top-14 z-[15] -mx-1 px-1 pt-1 pb-1 bg-[#0b1120]/95 backdrop-blur-md">
              <div className="bg-slate-900/95 border border-slate-800 rounded-xl shadow-lg shadow-black/40">
                {/* 1a: Unified 6-Column Divided Metric Strip */}
                <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 divide-y md:divide-y-0 xl:divide-x divide-slate-800/80 rounded-t-xl">
                  {/* 1. Total Value */}
                  <div className="px-3.5 py-2">
                    <div className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight">
                      Total Value
                    </div>
                    <div className="text-lg font-bold tabular-nums text-slate-100 leading-snug mt-0.5">
                      {fmtMoney(data.total_value)}
                    </div>
                    <div className="text-[10.5px] text-slate-500 tabular-nums truncate">
                      Equities {fmtMoney(data.equities_value)}
                    </div>
                  </div>

                  {/* 2. Day's Change */}
                  <div className="px-3.5 py-2">
                    <div className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight truncate">
                      {data.day_pnl_label || (data.prepre_rollover ? "Prior Close P&L" : "Day's Change")}
                    </div>
                    <div
                      className={`text-lg font-bold tabular-nums leading-snug mt-0.5 ${
                        data.day_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {fmtSignedCurrency(data.day_pnl)}
                    </div>
                    <div
                      className={`text-[10.5px] tabular-nums truncate ${
                        (data.day_pnl_pct ?? 0) >= 0 ? "text-emerald-400/80" : "text-rose-400/80"
                      }`}
                    >
                      {data.day_pnl_pct != null ? `${fmtPct(data.day_pnl_pct, true)} total` : "— today"}
                      {data.cash > 0 && data.equities_day_pnl_pct != null && (
                        <span className="text-slate-400"> · {fmtPct(data.equities_day_pnl_pct, true)} eq</span>
                      )}
                    </div>
                    {data.prepre_rollover ? (
                      <div className="text-[10px] text-amber-300/85 truncate">
                        PREPRE · {data.quote_date || "prior"} close
                      </div>
                    ) : (
                      data.extended_session &&
                      data.extended_pnl != null &&
                      (data.extended_quote_count ?? 0) > 0 && (
                        <div
                          className={`text-[10px] tabular-nums font-medium truncate ${
                            data.extended_pnl >= 0 ? "text-emerald-300" : "text-rose-300"
                          }`}
                          title={`Extended-hours quote coverage: ${data.extended_quote_count} of ${data.holdings.length} holdings`}
                        >
                          {data.extended_session === "pre" ? "Pre:" : "AH:"} {fmtSignedCurrency(data.extended_pnl)}
                          {data.extended_pnl_pct != null && ` (${fmtPct(data.extended_pnl_pct, true)})`}
                        </div>
                      )
                    )}
                  </div>

                  {/* 3. Unrealized P&L */}
                  <div className="px-3.5 py-2" title={`Cost basis: ${fmtMoney(data.total_cost)}`}>
                    <div className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight">
                      Unrealized P&amp;L
                    </div>
                    <div
                      className={`text-lg font-bold tabular-nums leading-snug mt-0.5 ${
                        data.total_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {fmtSignedCurrency(data.total_pnl)}
                    </div>
                    <div className="text-[10.5px] tabular-nums truncate text-slate-400">
                      <span className={(data.total_pnl_pct ?? 0) >= 0 ? "text-emerald-400/80" : "text-rose-400/80"}>
                        {data.total_pnl_pct != null ? fmtPct(data.total_pnl_pct, true) : "—"}
                      </span>
                      {" · Realized "}
                      <span className={(data.realized_pnl_total ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"}>
                        {fmtSignedCurrency(data.realized_pnl_total ?? 0)}
                      </span>
                    </div>
                  </div>

                  {/* 4. Cash (Interactive Cell) */}
                  <div className={`px-3.5 py-2 transition ${cashPanelMode ? "bg-cyan-500/[0.07]" : ""}`}>
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight">
                        Cash
                      </span>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            if (cashPanelMode === "deposit") {
                              setCashPanelMode(null);
                              setCashFlowMode(null);
                            } else {
                              setCashFlowMode("deposit");
                              setCashFlowAmt("");
                              setCashPanelMode("deposit");
                            }
                          }}
                          title="Deposit cash"
                          className={`p-0.5 rounded border text-[10px] transition ${
                            cashPanelMode === "deposit"
                              ? "bg-emerald-500/25 border-emerald-500/50 text-emerald-200"
                              : "bg-slate-800/80 border-slate-700 text-emerald-300 hover:bg-slate-700"
                          }`}
                        >
                          <Plus className="w-2.5 h-2.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (cashPanelMode === "withdraw") {
                              setCashPanelMode(null);
                              setCashFlowMode(null);
                            } else {
                              setCashFlowMode("withdraw");
                              setCashFlowAmt("");
                              setCashPanelMode("withdraw");
                            }
                          }}
                          title="Withdraw cash"
                          className={`p-0.5 rounded border text-[10px] transition ${
                            cashPanelMode === "withdraw"
                              ? "bg-amber-500/25 border-amber-500/50 text-amber-200"
                              : "bg-slate-800/80 border-slate-700 text-slate-300 hover:bg-slate-700"
                          }`}
                        >
                          <Minus className="w-2.5 h-2.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (cashPanelMode === "edit") {
                              setCashPanelMode(null);
                            } else {
                              setCashFlowMode(null);
                              setCashPanelMode("edit");
                            }
                          }}
                          title="Edit cash balance & APY %"
                          className={`p-0.5 rounded border text-[10px] transition ${
                            cashPanelMode === "edit"
                              ? "bg-cyan-500/25 border-cyan-500/50 text-cyan-200"
                              : "bg-slate-800/80 border-slate-700 text-slate-300 hover:bg-slate-700"
                          }`}
                        >
                          <Pencil className="w-2.5 h-2.5" />
                        </button>
                      </div>
                    </div>
                    <div className="text-lg font-bold tabular-nums text-slate-100 leading-snug mt-0.5">
                      {fmtMoney(data.cash)}
                    </div>
                    <div
                      className="text-[10.5px] text-slate-400 tabular-nums truncate"
                      title={`${cashPct.toFixed(1)}% cash · ${(data.cash_apy_pct ?? 3.25).toFixed(2)}% APY${
                        data.cash_buffer_flexible ? " · Soft target reserve (flexible for dislocations)" : ""
                      }`}
                    >
                      {(data.permanent_cash_buffer_usd ?? 0) > 0
                        ? `${fmtCompactUsd(data.deployable_cash_usd ?? 0)} deploy · ${fmtCompactUsd(
                            data.permanent_cash_buffer_usd ?? 0
                          )} ${data.cash_buffer_flexible ? "soft" : "res"} · ${cashPct.toFixed(0)}%`
                        : `${cashPct.toFixed(1)}% · ${(data.cash_apy_pct ?? 3.25).toFixed(2)}% APY`}
                    </div>
                  </div>

                  {/* 5. Annual Income */}
                  <div
                    className="px-3.5 py-2"
                    title={
                      (data.annual_cash_interest ?? 0) > 0
                        ? `Divs ${fmtMoney(data.annual_dividend)} + Cash ${fmtMoney(data.annual_cash_interest ?? 0)} (${(data.cash_apy_pct ?? 3.25).toFixed(2)}% APY)`
                        : undefined
                    }
                  >
                    <div className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight">
                      Annual Income
                    </div>
                    <div className="text-lg font-bold tabular-nums text-cyan-300 leading-snug mt-0.5">
                      {fmtMoney(data.total_annual_income ?? data.annual_dividend)}
                    </div>
                    <div className="text-[10.5px] text-slate-500 tabular-nums truncate">
                      {data.portfolio_yield != null ? `${(data.portfolio_yield * 100).toFixed(2)}%` : "—"} · Divs{" "}
                      {fmtMoney(data.annual_dividend)}
                    </div>
                  </div>

                  {/* 6. Score & Beta */}
                  <div
                    className="px-3.5 py-2"
                    title={
                      data.target_beta_min != null && data.target_beta_max != null
                        ? `Target beta band: ${data.target_beta_min.toFixed(2)}–${data.target_beta_max.toFixed(
                            2
                          )} · Max sector cap: ${(data.max_sector_weight_pct ?? 35).toFixed(0)}% · Core cap: ${(
                            data.max_core_weight_pct ?? 15
                          ).toFixed(0)}% · Swing/Turn cap: ${(data.max_swing_weight_pct ?? 6).toFixed(0)}% · Floor: ${(
                            data.min_position_weight_pct ?? 2
                          ).toFixed(1)}%`
                        : undefined
                    }
                  >
                    <div className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight flex items-center justify-between gap-1">
                      <span>Score &amp; Beta</span>
                      {(data.sector_cap_breaches?.length ?? 0) > 0 && (
                        <span className="px-1 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-[8.5px] text-amber-300 normal-case">
                          Cap: {data.sector_cap_breaches?.[0]}
                        </span>
                      )}
                    </div>
                    <div className="flex items-baseline gap-2 leading-snug mt-0.5">
                      <span className={`text-lg font-bold tabular-nums ${scoreTextColor(data.weighted_score)}`}>
                        {data.weighted_score != null ? data.weighted_score.toFixed(1) : "—"}
                      </span>
                      <span className="text-[11px] text-slate-400 tabular-nums">
                        β{" "}
                        <strong
                          className={
                            data.beta_band_status === "in_band"
                              ? "text-emerald-300"
                              : data.beta_band_status === "above"
                              ? "text-amber-300"
                              : data.beta_band_status === "below"
                              ? "text-sky-300"
                              : "text-slate-200"
                          }
                        >
                          {fmtNum(data.weighted_beta, 2)}
                        </strong>
                      </span>
                    </div>
                    <div
                      className={`text-[10.5px] truncate tabular-nums ${
                        data.holdings_cap_status === "at_or_over_cap"
                          ? "text-rose-300 font-semibold"
                          : data.holdings_cap_status === "near_cap"
                          ? "text-amber-300 font-semibold"
                          : "text-slate-500"
                      }`}
                    >
                      {data.holdings.length} / {data.max_holdings ?? 19} positions
                      {data.holdings_cap_status === "at_or_over_cap"
                        ? " (cap)"
                        : data.holdings_cap_status === "near_cap"
                        ? " (near cap)"
                        : ""}
                    </div>
                  </div>
                </div>

                {/* Folder-Style 6-Tab Workspace Bar */}
                <div
                  role="tablist"
                  aria-label="Portfolio sections"
                  className="px-3.5 pt-1.5 bg-slate-950/75 border-t border-slate-800/80 rounded-b-xl flex flex-wrap items-end justify-between gap-2"
                >
                  <div className="flex flex-wrap items-end gap-1">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "holdings"}
                      onClick={() => setActiveTab("holdings")}
                      className={tabCls(activeTab === "holdings")}
                    >
                      <Table2 className="w-3.5 h-3.5" />
                      Holdings
                      <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                        {data.holdings.length}
                      </span>
                    </button>

                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "charts"}
                      onClick={() => setActiveTab("charts")}
                      className={tabCls(activeTab === "charts")}
                    >
                      <BarChart3 className="w-3.5 h-3.5" />
                      Charts &amp; Risk
                    </button>

                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "sold"}
                      onClick={() => setActiveTab("sold")}
                      className={tabCls(activeTab === "sold")}
                    >
                      <DollarSign className="w-3.5 h-3.5" />
                      Closed / Sold
                      {Math.abs(data.realized_pnl_total ?? 0) >= 0.01 && (
                        <span
                          className={`px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] font-semibold tabular-nums ${
                            (data.realized_pnl_total ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {fmtSignedCurrency(data.realized_pnl_total ?? 0)}
                        </span>
                      )}
                    </button>

                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "activity"}
                      onClick={() => setActiveTab("activity")}
                      className={tabCls(activeTab === "activity")}
                    >
                      <History className="w-3.5 h-3.5" />
                      Activity
                      <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                        {txCount}
                      </span>
                    </button>

                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "dividends"}
                      onClick={() => setActiveTab("dividends")}
                      title={
                        soonExDivCount > 0
                          ? `${soonExDivCount} holding${soonExDivCount === 1 ? "" : "s"} ex-div within 14 days`
                          : "Upcoming dividend calendar"
                      }
                      className={tabCls(activeTab === "dividends")}
                    >
                      <Calendar className="w-3.5 h-3.5" />
                      Dividends
                      <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                        {divCount}
                      </span>
                      {soonExDivCount > 0 && (
                        <span
                          className="w-2 h-2 rounded-full bg-amber-400"
                          title={`${soonExDivCount} ex-div within 14d`}
                        />
                      )}
                    </button>

                    <button
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "ai"}
                      onClick={() => setActiveTab("ai")}
                      className={tabCls(activeTab === "ai")}
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      AI Audit
                      {review && !reviewStale && (
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${gradeBadgeStyle(
                            review.grade
                          )}`}
                        >
                          {review.grade}
                        </span>
                      )}
                      {reviewStale && (
                        <span
                          className="w-2 h-2 rounded-full bg-amber-400"
                          title="Holdings changed — regenerate audit"
                        />
                      )}
                    </button>
                  </div>

                  <div className="mb-1.5 flex items-center gap-2">
                      <div className="relative" ref={toolsRef}>
                        <button
                          type="button"
                          onClick={() => setToolsOpen((v) => !v)}
                          className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold border transition ${
                            toolsOpen
                              ? "bg-slate-800 border-cyan-500/45 text-cyan-200"
                              : "bg-slate-900/80 hover:bg-slate-800 border-slate-700 text-slate-200"
                          }`}
                        >
                          {valRefreshing || autoPlanningLevels || backupBusy ? (
                            <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400" />
                          ) : (
                            <Wrench className="w-3.5 h-3.5 text-slate-400" />
                          )}
                          Tools
                          <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                        </button>

                        {toolsOpen && (
                          <div className="absolute right-0 mt-1.5 w-60 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl p-1.5 z-40 space-y-1 text-xs">
                            {data.holdings.length >= 2 && onCompareSymbols && (
                              <button
                                type="button"
                                onClick={() => {
                                  setToolsOpen(false);
                                  onCompareSymbols(sortedHoldings.slice(0, 4).map((h) => h.symbol));
                                }}
                                className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80 font-medium"
                              >
                                <GitCompare className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                                <span>Compare Top Holdings</span>
                              </button>
                            )}
                            {data.holdings.length > 0 && (
                              <>
                                <button
                                  type="button"
                                  disabled={valRefreshing}
                                  onClick={() => {
                                    setToolsOpen(false);
                                    void handleRefreshValuations();
                                  }}
                                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-indigo-200 hover:bg-indigo-500/15 disabled:opacity-50 font-medium"
                                >
                                  <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${valRefreshing ? "animate-spin" : ""}`} />
                                  <span>{valRefreshing ? "Computing Model PTs..." : "Refresh Model PTs"}</span>
                                </button>
                                {missingRiskCount > 0 && (
                                  <button
                                    type="button"
                                    disabled={autoPlanningLevels || Boolean(recalcSym)}
                                    onClick={() => {
                                      setToolsOpen(false);
                                      void handleAutoPlanLevels({ overwrite: false });
                                    }}
                                    className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-emerald-200 hover:bg-emerald-500/15 disabled:opacity-50 font-medium"
                                  >
                                    <Sparkles className="w-3.5 h-3.5 shrink-0" />
                                    <span>Auto-Plan Missing SL/TP ({missingRiskCount})</span>
                                  </button>
                                )}
                                <button
                                  type="button"
                                  disabled={autoPlanningLevels || Boolean(recalcSym)}
                                  onClick={() => {
                                    setToolsOpen(false);
                                    void handleAutoPlanLevels({ overwrite: true });
                                  }}
                                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80 disabled:opacity-50 font-medium"
                                >
                                  <RefreshCw className={`w-3.5 h-3.5 shrink-0 ${autoPlanningLevels ? "animate-spin" : ""}`} />
                                  <span>{autoPlanningLevels ? "Recalculating..." : "Recalc All SL/TP (2× ATR)"}</span>
                                </button>
                              </>
                            )}
                            {onOpenPlaybook && (
                              <button
                                type="button"
                                onClick={() => {
                                  setToolsOpen(false);
                                  onOpenPlaybook();
                                }}
                                className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-cyan-200 hover:bg-cyan-500/15 font-medium"
                              >
                                <BookOpen className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                                <span>Investor Playbook &amp; Rules</span>
                              </button>
                            )}
                            {data.holdings.length > 0 && (
                              <button
                                type="button"
                                onClick={() => {
                                  setToolsOpen(false);
                                  setRebalancerOpen(true);
                                }}
                                className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-left text-emerald-200 hover:bg-emerald-500/15 font-medium"
                              >
                                <span className="flex items-center gap-2">
                                  <BarChart3 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                                  <span>Target-Weight Rebalancer</span>
                                </span>
                                {(() => {
                                  const drifted = data.holdings.filter(
                                    (h) => h.target_weight_pct != null && h.target_weight_pct > 0 && Math.abs((h.weight_pct ?? 0) - h.target_weight_pct) >= 3
                                  ).length;
                                  return drifted > 0 ? (
                                    <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 text-[9px] font-bold">
                                      {drifted} drift
                                    </span>
                                  ) : null;
                                })()}
                              </button>
                            )}
                            <div className="my-1 border-t border-slate-800" />
                            <button
                              type="button"
                              onClick={() => {
                                setToolsOpen(false);
                                setCsvModalOpen(true);
                              }}
                              className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80 font-medium"
                            >
                              <Upload className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                              <span>Import Portfolio CSV</span>
                            </button>
                            <button
                              type="button"
                              disabled={data.holdings.length === 0}
                              onClick={() => {
                                setToolsOpen(false);
                                void api.downloadPortfolioCsv().catch((err) => {
                                  setError(err instanceof Error ? err.message : "CSV export failed");
                                });
                              }}
                              className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80 disabled:opacity-45 font-medium"
                            >
                              <Download className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                              <span>Export Portfolio CSV</span>
                            </button>
                            <button
                              type="button"
                              disabled={backupBusy}
                              onClick={() => {
                                setToolsOpen(false);
                                setBackupBusy(true);
                                void api
                                  .downloadAlphaBackupDb()
                                  .catch((err) => {
                                    setError(err instanceof Error ? err.message : "Backup download failed");
                                  })
                                  .finally(() => setBackupBusy(false));
                              }}
                              className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-slate-200 hover:bg-slate-800/80 disabled:opacity-50 font-medium"
                            >
                              <Database className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                              <span>{backupBusy ? "Preparing Backup..." : "Download SQLite Backup (.db)"}</span>
                            </button>
                          </div>
                        )}
                      </div>

                      {activeTab === "holdings" && (
                        <button
                          type="button"
                          onClick={() => setShowAddForm((v) => !v)}
                          className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold transition ${
                            addFormOpen
                              ? "bg-slate-800 border border-slate-700 text-slate-200"
                              : "bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200"
                          }`}
                        >
                          <Plus className="w-3.5 h-3.5" />
                          Add Position
                          {addFormOpen ? (
                            <ChevronUp className="w-3.5 h-3.5 text-slate-400" />
                          ) : (
                            <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                          )}
                        </button>
                      )}
                    </div>
                </div>
              </div>
            </div>

            {/* Scrollable & Isolated Workspace Content */}
            <div className="relative isolate space-y-3.5">
              {/* Expandable Inline Cash Control Bar */}
              {cashPanelMode && (
                <div className="bg-slate-900/80 border border-cyan-500/35 rounded-xl px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                  {cashPanelMode === "edit" ? (
                    <form onSubmit={handleSaveCash} className="flex flex-wrap items-center gap-2">
                      <span className="text-slate-300 font-semibold">Edit Cash &amp; Sweep APY:</span>
                      <div className="relative">
                        <DollarSign className="w-3.5 h-3.5 text-slate-500 absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                        <input
                          type="number"
                          step="any"
                          min={0}
                          autoFocus
                          value={cashInput}
                          onChange={(e) => setCashInput(e.target.value)}
                          className="w-28 pl-6 pr-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
                        />
                      </div>
                      <span className="text-slate-400">APY %:</span>
                      <input
                        type="number"
                        step="0.05"
                        min={0}
                        max={25}
                        value={cashApyInput}
                        onChange={(e) => setCashApyInput(e.target.value)}
                        title="Brokerage cash sweep annual percentage yield"
                        className="w-20 px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
                      />
                      <button
                        type="submit"
                        disabled={savingCash}
                        className="px-3 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 font-semibold disabled:opacity-50"
                      >
                        {savingCash ? "Saving..." : "Save Cash"}
                      </button>
                    </form>
                  ) : (
                    <form onSubmit={handleCashFlow} className="flex flex-wrap items-center gap-2">
                      <span className="text-slate-300 font-semibold">
                        {cashPanelMode === "deposit" ? "Deposit Cash:" : "Withdraw Cash:"}
                      </span>
                      <div className="relative">
                        <DollarSign className="w-3 h-3 text-slate-500 absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                        <input
                          type="number"
                          step="any"
                          min="0.01"
                          autoFocus
                          value={cashFlowAmt}
                          onChange={(e) => setCashFlowAmt(e.target.value)}
                          placeholder={cashPanelMode === "deposit" ? "Deposit $" : "Withdraw $"}
                          className="w-28 pl-6 pr-2 py-1 rounded-lg bg-slate-950 border border-cyan-500/60 text-slate-100 tabular-nums focus:outline-none"
                        />
                      </div>
                      <button
                        type="submit"
                        disabled={cashFlowLoading}
                        className={`px-3 py-1 rounded-lg font-semibold ${
                          cashPanelMode === "deposit"
                            ? "bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/50 text-emerald-200"
                            : "bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/50 text-amber-200"
                        }`}
                      >
                        {cashFlowLoading ? "..." : cashPanelMode === "deposit" ? "Deposit" : "Withdraw"}
                      </button>
                    </form>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setCashPanelMode(null);
                      setCashFlowMode(null);
                      setCashFlowAmt("");
                    }}
                    className="p-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-slate-200"
                    title="Close cash controls"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}

            {activeTab === "holdings" && (
              <>
                {/* Collapsible Add Position Form */}
                {addFormOpen && (
                  <form
                    onSubmit={handleAddHolding}
                    className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 flex flex-wrap items-end gap-3 text-xs relative"
                  >
                    {data.holdings.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setShowAddForm(false)}
                        className="absolute top-2.5 right-2.5 p-1 rounded text-slate-500 hover:text-slate-200 hover:bg-slate-800"
                        title="Collapse Add Position form"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Ticker (or ETF)</label>
          <input
            type="text"
            list="portfolio-ticker-options"
            value={symbolInput}
            onChange={(e) => setSymbolInput(e.target.value)}
            placeholder="e.g. NVDA, VOO"
            className="w-36 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 uppercase focus:outline-none focus:border-cyan-500"
          />
          <datalist id="portfolio-ticker-options">
            {watchlist.map((w) => (
              <option key={w.symbol} value={w.symbol}>
                {w.name ?? w.symbol}
              </option>
            ))}
          </datalist>
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Shares</label>
          <input
            type="number"
            step="any"
            min="0.000001"
            value={sharesInput}
            onChange={(e) => setSharesInput(e.target.value)}
            placeholder="e.g. 25"
            className="w-28 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
          />
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Avg Cost ($)</label>
          <input
            type="number"
            step="any"
            min="0"
            value={costInput}
            onChange={(e) => setCostInput(e.target.value)}
            placeholder="e.g. 120.50"
            className="w-28 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
          />
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Stop Loss ($)</label>
          <input
            type="number"
            step="any"
            min="0"
            value={stopInput}
            onChange={(e) => setStopInput(e.target.value)}
            placeholder="Optional"
            className="w-24 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-rose-400"
          />
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Target ($)</label>
          <input
            type="number"
            step="any"
            min="0"
            value={targetInput}
            onChange={(e) => setTargetInput(e.target.value)}
            placeholder="Optional"
            className="w-24 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-emerald-400"
          />
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Target Wt %</label>
          <input
            type="number"
            step="any"
            min="0"
            max="100"
            value={targetWtInput}
            onChange={(e) => setTargetWtInput(e.target.value)}
            placeholder="e.g. 5"
            className="w-20 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
          />
        </div>

        <div className="space-y-1">
          <label className="text-[11px] text-slate-400 block">Sleeve</label>
          <div className="inline-flex items-center rounded-lg bg-slate-950 border border-slate-700 p-0.5">
            {(["core", "swing", "turnaround"] as const).map((slKey) => {
              const active = sleeveInput === slKey;
              const label = slKey === "core" ? "Core" : slKey === "swing" ? "Swing" : "Turn";
              return (
                <button
                  key={slKey}
                  type="button"
                  onClick={() => setSleeveInput(slKey)}
                  className={`px-2 py-1 rounded-md text-[11px] font-semibold transition ${
                    active
                      ? "bg-cyan-500/25 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>
        </div>

        {data && data.total_value > 0 && (
          <div className="space-y-1">
            <span className="text-[11px] text-slate-400 block">
              Size by %{" "}
              {addEstValue != null && (
                <span className="text-cyan-300 tabular-nums">
                  ({fmtMoney(addEstValue)} ·{" "}
                  {(
                    (addEstValue /
                      Math.max(
                        1,
                        addAdjustCash ? data.total_value : data.total_value + addEstValue
                      )) *
                    100
                  ).toFixed(1)}
                  %)
                </span>
              )}
            </span>
            <div className="flex items-center gap-1">
              {[2, 5, 10].map((pct) => (
                <button
                  key={pct}
                  type="button"
                  onClick={() => applyPositionSizePct(pct)}
                  className="px-2 py-1.5 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-700 text-[11px] font-medium text-slate-300 tabular-nums"
                  title={`Size shares to ${pct}% of ${fmtMoney(data.total_value)}`}
                >
                  {pct}%
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="space-y-1 flex-1 min-w-[160px]">
          <label className="text-[11px] text-slate-400 block">Notes (optional)</label>
          <input
            type="text"
            value={notesInput}
            onChange={(e) => setNotesInput(e.target.value)}
            placeholder="Long-term core hold, IRA, etc."
            className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
          />
        </div>

        <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 py-1.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={addAdjustCash}
            onChange={(e) => setAddAdjustCash(e.target.checked)}
            className="rounded border-slate-600 bg-slate-950 text-cyan-500 focus:ring-cyan-500"
          />
          Deduct from cash
        </label>

        <button
          type="submit"
          disabled={adding}
          className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold disabled:opacity-50 transition"
        >
          <Plus className="w-4 h-4" />
          {adding ? "Adding..." : "Add / Update Position"}
        </button>
      </form>
                )}

      {/* Live Playbook Guardrails & Macro Posture Ribbon */}
      <PlaybookGuardrailsStrip
        mode="portfolio"
        holdingsCount={data.holdings.length}
        maxHoldings={data.max_holdings ?? 19}
        holdingsCapStatus={data.holdings_cap_status}
        positionCapBreaches={data.position_cap_breaches ?? []}
        subFloorPositions={data.sub_floor_positions ?? []}
        sectorCapBreaches={data.sector_cap_breaches ?? []}
        noFlyBreaches={data.no_fly_breaches ?? []}
        cash={data.cash}
        permanentCashBufferUsd={data.permanent_cash_buffer_usd ?? 0}
        cashBufferFlexible={data.cash_buffer_flexible ?? true}
        macroPosture={
          macroHorizon &&
          (macroHorizon.divergences.length > 0 || macroHorizon.composite_score <= -20)
            ? {
                quadrant: macroHorizon.quadrant,
                compositeScore: macroHorizon.composite_score,
                divergenceTitle: macroHorizon.divergences[0]?.title ?? null,
                exitRule: macroHorizon.action_posture?.exit_rule ?? null,
              }
            : null
        }
        onOpenMacroHorizon={onOpenMacroHorizon}
        activeFilter={playbookFilter}
        onChangeFilter={setPlaybookFilter}
        onOpenSwapSimulator={onOpenSwapSimulator ? () => onOpenSwapSimulator() : undefined}
        onOpenPlaybook={onOpenPlaybook}
      />

      {/* Compact Stance Filter & Action Priority Bar */}
      {data.holdings.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 bg-[#0d1424]/70 border border-slate-800 rounded-xl px-3 py-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "all", label: "All", count: data.holdings.length, activeCls: "bg-cyan-500/20 border-cyan-500/50 text-cyan-200" },
                {
                  id: "action",
                  label: "Needs Action",
                  count: stanceData.counts.action,
                  activeCls: "bg-rose-500/20 border-rose-500/50 text-rose-200",
                  dotCls: stanceData.counts.action > 0 ? "text-rose-300" : undefined,
                },
                {
                  id: "add",
                  label: "Add / Dip",
                  count: stanceData.counts.add,
                  activeCls: "bg-cyan-500/20 border-cyan-500/50 text-cyan-200",
                  dotCls: stanceData.counts.add > 0 ? "text-cyan-300" : undefined,
                },
                {
                  id: "working",
                  label: "Working",
                  count: stanceData.counts.working,
                  activeCls: "bg-emerald-500/20 border-emerald-500/50 text-emerald-200",
                },
                {
                  id: "hold",
                  label: "Hold",
                  count: stanceData.counts.hold,
                  activeCls: "bg-slate-700/60 border-slate-500 text-slate-100",
                },
              ] as const
            ).map((pill) => {
              const isActive = stanceFilter === pill.id;
              return (
                <button
                  key={pill.id}
                  type="button"
                  onClick={() => setStanceFilter(pill.id)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border font-semibold transition ${
                    isActive
                      ? pill.activeCls
                      : `bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700${
                          pill.count === 0 ? " opacity-55" : ""
                        }`
                  }`}
                >
                  <span>{pill.label}</span>
                  <span
                    className={`px-1 rounded bg-slate-950/70 text-[10px] tabular-nums ${
                      !isActive && "dotCls" in pill && pill.dotCls ? pill.dotCls : ""
                    }`}
                  >
                    {pill.count}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {data.macro_alignment && (macroCounts.tailwind > 0 || macroCounts.headwind > 0) && (
              <div className="inline-flex items-center rounded-lg border border-slate-800 bg-slate-900/80 p-0.5 text-[10.5px]">
                <span className="px-1.5 text-[10px] text-slate-500 font-semibold">Macro:</span>
                {(
                  [
                    { id: "all", label: "All", count: data.holdings.length, activeCls: "bg-slate-700 text-slate-100" },
                    {
                      id: "tailwind",
                      label: `Tailwind (${macroCounts.tailwind})`,
                      count: macroCounts.tailwind,
                      activeCls: "bg-emerald-500/20 text-emerald-200",
                    },
                    {
                      id: "headwind",
                      label: `Headwind (${macroCounts.headwind})`,
                      count: macroCounts.headwind,
                      activeCls: "bg-rose-500/20 text-rose-200",
                    },
                  ] as const
                ).map((mBtn) => (
                  <button
                    key={mBtn.id}
                    type="button"
                    onClick={() => setMacroFilter(mBtn.id)}
                    className={`px-2 py-0.5 rounded-md font-semibold transition ${
                      macroFilter === mBtn.id
                        ? mBtn.activeCls
                        : `text-slate-400 hover:text-slate-200${mBtn.count === 0 ? " opacity-55" : ""}`
                    }`}
                  >
                    {mBtn.label}
                  </button>
                ))}
              </div>
            )}
            <span className="text-[10.5px] text-slate-400 tabular-nums px-1">
              {sortedHoldings.length !== data.holdings.length
                ? `${sortedHoldings.length} / ${data.holdings.length}`
                : `${data.holdings.length} shown`}
            </span>
            <div className="inline-flex items-center rounded-lg border border-slate-800 bg-slate-900/80 p-0.5 text-[10.5px]">
              <span className="px-1.5 text-[10px] text-slate-500 font-semibold">Sort:</span>
              <button
                type="button"
                onClick={() => {
                  setSortKey("market_value");
                  setSortAsc(false);
                }}
                className={`px-2 py-0.5 rounded-md font-semibold transition ${
                  sortKey === "market_value" && !sortAsc
                    ? "bg-cyan-500/20 text-cyan-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
                title="Sort by position market value (largest first)"
              >
                Value
              </button>
              <button
                type="button"
                onClick={() => {
                  setSortKey("stance");
                  setSortAsc(false);
                }}
                className={`px-2 py-0.5 rounded-md font-semibold transition ${
                  sortKey === "stance" && !sortAsc
                    ? "bg-amber-500/20 text-amber-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
                title="Sort positions by most urgent action first"
              >
                Action
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Compact 10-Column Holdings Table */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400 bg-slate-900/60">
                <th className="py-2 px-3 text-left">
                  <button onClick={() => handleSort("symbol")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Holding <SortIcon col="symbol" />
                  </button>
                </th>
                <th className="py-2 px-2 text-right">Price</th>
                <th className="py-2 px-2 text-right whitespace-nowrap">
                  <button onClick={() => handleSort("change_1w_pct")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    1W Trend <SortIcon col="change_1w_pct" />
                  </button>
                </th>
                <th className="py-2 px-2.5 text-right">
                  <button onClick={() => handleSort("market_value")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Value / Wt <SortIcon col="market_value" />
                  </button>
                </th>
                <th className="py-2 px-2.5 text-right">
                  <button onClick={() => handleSort("day_pnl")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    {data?.prepre_rollover ? "Prior Day" : "Day P&L"} <SortIcon col="day_pnl" />
                  </button>
                </th>
                <th className="py-2 px-2.5 text-right">
                  <button onClick={() => handleSort("total_pnl")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Total P&amp;L <SortIcon col="total_pnl" />
                  </button>
                </th>
                <th className="py-2 px-2.5 text-right">Stop / Target</th>
                <th className="py-2 px-2 text-right whitespace-nowrap">
                  <button onClick={() => handleSort("composite_score")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Quant/AI <SortIcon col="composite_score" />
                  </button>
                </th>
                <th className="py-2 px-2.5 text-right">
                  <button onClick={() => handleSort("model_upside_pct")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Model PT <SortIcon col="model_upside_pct" />
                  </button>
                </th>
                <th className="py-2 px-3 text-right">
                  <button onClick={() => handleSort("stance")} className="inline-flex items-center gap-1 hover:text-slate-200">
                    Stance <SortIcon col="stance" />
                  </button>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {sortedHoldings.map((h) => {
                const isEditing = editingSym === h.symbol;
                const isExpanded = expandedSym === h.symbol || isEditing;
                const stance = stanceData.map.get(h.symbol) ?? evaluateHoldingStance(h, data.total_value);
                const dEarn = daysUntil(h.next_earnings_date);
                const earnSoon = dEarn !== null && dEarn >= 0 && dEarn <= 14;
                const earnBadge = formatShortEarningsBadge(h.next_earnings_date, dEarn);
                const nextDiv = formatNextDivDate(h.ex_div_date, h.payout_date, h.div_frequency);
                const divSoon = nextDiv?.tone === "amber";
                const rsiHigh = (h.rsi_14 ?? 0) > 70;
                const rsiLow = h.rsi_14 !== null && h.rsi_14 !== undefined && h.rsi_14 < 35;
                const cautionTier = h.signal_tier === "Caution";
                const dayPct = h.day_pnl_pct ?? h.change_pct;

                return (
                  <React.Fragment key={h.symbol}>
                    <tr
                      onClick={() => {
                        if (isEditing) return;
                        setExpandedSym((prev) => (prev === h.symbol ? null : h.symbol));
                        setConfirmDeleteSym(null);
                      }}
                      className={`cursor-pointer transition ${
                        isExpanded
                          ? "bg-slate-800/50 border-l-2 border-l-cyan-400"
                          : "hover:bg-slate-800/35"
                      }`}
                    >
                      {/* 1. Holding: Ticker + Earnings/Div badges + Name + Shares @ Avg */}
                      <td className="py-1.5 px-3">
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectStock(h.symbol);
                            }}
                            className="font-bold text-slate-100 hover:text-cyan-300 transition text-left"
                          >
                            {h.symbol}
                          </button>
                          {(() => {
                            const sb = sleeveBadge(h.sleeve);
                            return (
                              <span
                                title={sb.title}
                                className={`px-1 py-0.5 rounded border text-[8.5px] font-semibold whitespace-nowrap ${sb.cls}`}
                              >
                                {sb.label}
                              </span>
                            );
                          })()}
                          {h.macro_sector_stance === "tailwind" && (
                            <span
                              title={`${data.macro_alignment?.quadrant || "Macro"} tailwind (${h.sector || "sector"})`}
                              className="px-1 py-0.5 rounded border border-emerald-500/35 bg-emerald-500/12 text-[8.5px] font-semibold text-emerald-300 whitespace-nowrap"
                            >
                              Tailwind
                            </span>
                          )}
                          {h.macro_sector_stance === "headwind" && (
                            <span
                              title={`${data.macro_alignment?.quadrant || "Macro"} headwind (${h.sector || "sector"})`}
                              className="px-1 py-0.5 rounded border border-rose-500/35 bg-rose-500/12 text-[8.5px] font-semibold text-rose-300 whitespace-nowrap"
                            >
                              Headwind
                            </span>
                          )}
                          {thesisStatuses[h.symbol]?.review_due && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onSelectStock(h.symbol);
                              }}
                              title={`${h.symbol} ${thesisStatuses[h.symbol]?.next_due_checkpoint} thesis review due — click to open`}
                              className="px-1 py-0.5 rounded border border-amber-500/40 bg-amber-500/15 text-[8.5px] font-bold text-amber-200 hover:bg-amber-500/25 whitespace-nowrap"
                            >
                              {thesisStatuses[h.symbol]?.next_due_checkpoint} Due
                            </button>
                          )}
                          {earnBadge && (
                            <span
                              title={`Next earnings: ${h.next_earnings_date}${dEarn !== null && dEarn >= 0 ? ` (${dEarn}d)` : ""}`}
                              className={`px-1 py-0.5 rounded border text-[9px] tabular-nums whitespace-nowrap ${
                                earnSoon
                                  ? "bg-amber-500/15 border-amber-500/45 text-amber-300 font-semibold"
                                  : "bg-slate-900 border-slate-700/80 text-slate-400"
                              }`}
                            >
                              {earnBadge}
                            </span>
                          )}
                          {divSoon && nextDiv && (
                            <span
                              title={nextDiv.title}
                              className="px-1 py-0.5 rounded border border-amber-500/40 bg-amber-500/15 text-[9px] font-semibold text-amber-300 whitespace-nowrap"
                            >
                              {nextDiv.label}
                            </span>
                          )}
                          {h.notes && (
                            <span
                              title={h.notes}
                              className="w-1.5 h-1.5 rounded-full bg-cyan-400/80 shrink-0"
                            />
                          )}
                        </div>
                        <div className="text-[10px] text-slate-400 flex items-center gap-1 tabular-nums leading-tight mt-0.5">
                          <span className="truncate max-w-[105px] text-slate-500">
                            {h.name ?? "Custom"}
                          </span>
                          <span>·</span>
                          <span className="whitespace-nowrap">
                            {h.shares.toLocaleString("en-US", { maximumFractionDigits: 3 })} @ {fmtPrice(h.avg_cost)}
                          </span>
                        </div>
                      </td>

                      {/* 2. Price */}
                      <td className="py-1.5 px-2 text-right tabular-nums text-slate-200 leading-tight">
                        <div className="font-medium">{fmtPrice(h.price)}</div>
                        {h.ext_session && h.ext_price != null ? (
                          <div
                            className={`text-[10px] font-medium whitespace-nowrap ${
                              (h.ext_change_pct ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"
                            }`}
                            title={
                              h.ext_pnl != null
                                ? `${h.ext_session === "pre" ? "Pre-market" : "After-hours"} P&L: ${fmtSignedCurrency(h.ext_pnl)}`
                                : undefined
                            }
                          >
                            {h.ext_session.toUpperCase()} {fmtPrice(h.ext_price)}
                          </div>
                        ) : h.intraday_basis && h.change_pct != null ? (
                          <div
                            className={`text-[10px] whitespace-nowrap ${
                              h.change_pct >= 0 ? "text-emerald-400/80" : "text-rose-400/80"
                            }`}
                            title="Full-session stock move"
                          >
                            Stk {fmtPct(h.change_pct, true)}
                          </div>
                        ) : null}
                      </td>

                      {/* 3. 1W Trend */}
                      <td className="py-1.5 px-2 text-right tabular-nums leading-tight whitespace-nowrap">
                        <div className="flex flex-col items-end gap-0.5">
                          <PriceSparkline1W
                            points={h.sparkline_1w}
                            changePct={h.change_1w_pct}
                            width={54}
                            height={18}
                          />
                          {h.change_1w_pct != null ? (
                            <span
                              className={`text-[10px] font-medium ${
                                h.change_1w_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                              }`}
                            >
                              {fmtPct(h.change_1w_pct, true)}
                            </span>
                          ) : (
                            <span className="text-[10px] text-slate-600">—</span>
                          )}
                        </div>
                      </td>

                      {/* 4. Value / Wt */}
                      <td
                        className="py-1.5 px-2.5 text-right tabular-nums leading-tight"
                        title={
                          stance.rebalanceDeltaUsd != null
                            ? stance.rebalanceDeltaUsd < 0
                              ? `Overweight: Trim ${fmtMoney(Math.abs(stance.rebalanceDeltaUsd))}`
                              : `Underweight: Buy ${fmtMoney(stance.rebalanceDeltaUsd)}`
                            : undefined
                        }
                      >
                        <div className="font-semibold text-slate-100">{fmtMoney(h.market_value)}</div>
                        <div className="text-[10px] text-slate-400 whitespace-nowrap flex items-center justify-end gap-1">
                          <span
                            className={
                              data.position_cap_breaches?.includes(h.symbol)
                                ? "text-rose-300 font-semibold"
                                : data.sub_floor_positions?.includes(h.symbol)
                                ? "text-amber-300/80"
                                : undefined
                            }
                            title={
                              data.position_cap_breaches?.includes(h.symbol)
                                ? `Exceeds single-stock ${h.sleeve || "core"} cap (${(
                                    (h.sleeve || "core") === "core"
                                      ? data.max_core_weight_pct ?? 15
                                      : data.max_swing_weight_pct ?? 6
                                  ).toFixed(0)}%)`
                                : data.sub_floor_positions?.includes(h.symbol)
                                ? `Sub-floor (<${(data.min_position_weight_pct ?? 2).toFixed(
                                    1
                                  )}%): scale up or consolidate`
                                : undefined
                            }
                          >
                            {h.weight_pct.toFixed(1)}%
                          </span>
                          {data.position_cap_breaches?.includes(h.symbol) && (
                            <span className="px-1 rounded bg-rose-500/20 border border-rose-500/40 text-[8.5px] text-rose-300 font-semibold">
                              Cap
                            </span>
                          )}
                          {data.sub_floor_positions?.includes(h.symbol) && (
                            <span
                              title={`Below ${(data.min_position_weight_pct ?? 2).toFixed(
                                1
                              )}% floor — scale up or consolidate`}
                              className="px-1 rounded bg-amber-500/12 border border-amber-500/30 text-[8.5px] text-amber-300/90"
                            >
                              &lt;{(data.min_position_weight_pct ?? 2).toFixed(0)}%
                            </span>
                          )}
                          {h.target_weight_pct != null && (
                            <span
                              className={
                                stance.rebalanceDriftPct != null && stance.rebalanceDriftPct >= 1.5
                                  ? "text-amber-300 font-medium"
                                  : stance.rebalanceDriftPct != null && stance.rebalanceDriftPct <= -1.5
                                  ? "text-cyan-300 font-medium"
                                  : "text-slate-500"
                              }
                            >
                              / {h.target_weight_pct.toFixed(0)}%
                            </span>
                          )}
                        </div>
                      </td>

                      {/* 4. Day P&L */}
                      <td
                        className="py-1.5 px-2.5 text-right tabular-nums leading-tight"
                        title={
                          h.intraday_basis
                            ? `P&L vs session execution price; stock 1D: ${
                                h.change_pct != null ? fmtPct(h.change_pct, true) : "—"
                              }`
                            : undefined
                        }
                      >
                        <div className={h.day_pnl >= 0 ? "text-emerald-400 font-medium" : "text-rose-400 font-medium"}>
                          {fmtSignedCurrency(h.day_pnl)}
                        </div>
                        <div className="text-[10px] text-slate-400 flex items-center justify-end gap-1">
                          <span>{dayPct != null ? fmtPct(dayPct, true) : "—"}</span>
                          {h.intraday_basis && (
                            <span className="px-1 rounded bg-cyan-500/15 border border-cyan-500/30 text-[8.5px] text-cyan-300">
                              ID
                            </span>
                          )}
                        </div>
                      </td>

                      {/* 5. Total P&L */}
                      <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                        <div className={h.total_pnl >= 0 ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                          {fmtSignedCurrency(h.total_pnl)}
                        </div>
                        <div className={`text-[10px] ${h.total_pnl >= 0 ? "text-emerald-400/80" : "text-rose-400/80"}`}>
                          {h.total_pnl_pct != null ? fmtPct(h.total_pnl_pct, true) : "—"}
                        </div>
                      </td>

                      {/* 6. Stop / Target */}
                      <td className="py-1.5 px-2.5 text-right tabular-nums text-[11px] leading-tight">
                        {(() => {
                          const slDist = h.stop_distance_pct;
                          const tpDist = h.target_distance_pct;
                          const stopHit = slDist != null && slDist <= 0;
                          const stopCrit = slDist != null && slDist > 0 && slDist <= 0.03;
                          const stopWarn = slDist != null && slDist > 0.03 && slDist <= 0.06;
                          const tpHit = tpDist != null && tpDist <= 0;
                          const tpNear = tpDist != null && tpDist > 0 && tpDist <= 0.05;
                          const showBar =
                            h.stop_loss != null &&
                            h.price_target != null &&
                            h.price != null &&
                            h.price_target > h.stop_loss;
                          const posPct = showBar
                            ? Math.max(
                                0,
                                Math.min(
                                  100,
                                  ((h.price! - h.stop_loss!) / (h.price_target! - h.stop_loss!)) * 100
                                )
                              )
                            : 0;
                          const dotCls =
                            posPct <= 20
                              ? "bg-rose-400"
                              : posPct >= 80
                              ? "bg-emerald-400"
                              : "bg-cyan-400";
                          const fillCls =
                            posPct <= 20
                              ? "bg-rose-500/45"
                              : posPct >= 80
                              ? "bg-emerald-500/45"
                              : "bg-cyan-500/35";
                          return (
                            <>
                              <div className={h.stop_loss != null ? "text-rose-300/90 whitespace-nowrap" : "text-slate-600"}>
                                {h.stop_loss != null ? (
                                  <>
                                    SL {fmtPrice(h.stop_loss)}
                                    {slDist != null && (
                                      <span
                                        className={`ml-1 text-[9.5px] ${
                                          stopHit || stopCrit
                                            ? "px-1 rounded bg-rose-500/20 border border-rose-500/45 text-rose-200 font-bold"
                                            : stopWarn
                                            ? "text-amber-300 font-semibold"
                                            : "text-slate-500"
                                        }`}
                                      >
                                        {fmtPct(slDist, true)}
                                      </span>
                                    )}
                                  </>
                                ) : (
                                  "SL —"
                                )}
                              </div>
                              <div className={h.price_target != null ? "text-emerald-300/90 whitespace-nowrap" : "text-slate-600"}>
                                {h.price_target != null ? (
                                  <>
                                    TP {fmtPrice(h.price_target)}
                                    {tpDist != null && (
                                      <span
                                        className={`ml-1 text-[9.5px] ${
                                          tpHit || tpNear
                                            ? "px-1 rounded bg-emerald-500/20 border border-emerald-500/45 text-emerald-200 font-bold"
                                            : "text-slate-500"
                                        }`}
                                      >
                                        {fmtPct(tpDist, true)}
                                      </span>
                                    )}
                                  </>
                                ) : (
                                  "TP —"
                                )}
                              </div>
                              {showBar && (
                                <div
                                  className="w-[104px] ml-auto mt-1 h-1 rounded-full bg-slate-800 relative"
                                  title={`Stop ${fmtPrice(h.stop_loss)} → Spot ${fmtPrice(h.price)} (${Math.round(
                                    posPct
                                  )}%) → TP ${fmtPrice(h.price_target)}`}
                                >
                                  <div
                                    className={`h-full rounded-full ${fillCls}`}
                                    style={{ width: `${posPct}%` }}
                                  />
                                  <span
                                    className={`absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-2 h-2 rounded-full ring-1 ring-slate-950 ${dotCls}`}
                                    style={{ left: `${posPct}%` }}
                                  />
                                </div>
                              )}
                            </>
                          );
                        })()}
                      </td>

                      {/* 8. Quant/AI (Score + Tier + compact AiRatingBadge + RSI) */}
                      <td className="py-1.5 px-2 text-right leading-tight">
                        {h.composite_score != null ? (
                          <div className="inline-flex flex-col items-end gap-0.5">
                            <div className="flex items-center gap-1 whitespace-nowrap">
                              <span className={`font-bold tabular-nums ${scoreTextColor(h.composite_score)}`}>
                                {h.composite_score.toFixed(1)}
                              </span>
                              {h.score_delta_7d != null && Math.abs(h.score_delta_7d) >= 0.5 && (
                                <span
                                  className={`text-[9.5px] tabular-nums ${
                                    h.score_delta_7d >= 0 ? "text-emerald-400" : "text-rose-400"
                                  }`}
                                >
                                  {h.score_delta_7d >= 0 ? "+" : ""}
                                  {h.score_delta_7d.toFixed(1)}
                                </span>
                              )}
                              {h.signal_tier && (
                                <span
                                  title={h.signal_tier}
                                  className={`px-1 py-0.5 rounded border text-[9px] font-semibold ${tierStyle(
                                    h.signal_tier
                                  )} ${cautionTier ? "ring-1 ring-rose-500/40" : ""}`}
                                >
                                  {shortTierLabel(h.signal_tier)}
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-1 whitespace-nowrap">
                              {h.ai_verdict && (
                                <AiRatingBadge
                                  compact
                                  shortLabel
                                  verdict={h.ai_verdict}
                                  conviction={h.ai_conviction}
                                  generatedAt={h.ai_memo_at}
                                />
                              )}
                              {h.rsi_14 != null && (
                                <span
                                  className={`text-[9.5px] tabular-nums whitespace-nowrap ${
                                    rsiHigh
                                      ? "text-amber-400 font-semibold"
                                      : rsiLow
                                      ? "text-emerald-400 font-semibold"
                                      : "text-slate-400"
                                  }`}
                                  title={
                                    rsiHigh
                                      ? "Overbought (RSI > 70)"
                                      : rsiLow
                                      ? "Oversold (RSI < 35)"
                                      : "14-day RSI"
                                  }
                                >
                                  RSI {fmtNum(h.rsi_14, 0)}
                                </span>
                              )}
                            </div>
                          </div>
                        ) : (
                          <span className="text-slate-500">—</span>
                        )}
                      </td>

                      {/* 8. Model PT */}
                      <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                        {h.model_base_target != null ? (
                          onOpenPtBuilder ? (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onOpenPtBuilder(h.symbol);
                              }}
                              className="group inline-flex flex-col items-end gap-0.5 text-right cursor-pointer"
                              title={`Open in Target Lock · ${
                                h.model_pt_summary ??
                                (h.model_bear_target != null || h.model_bull_target != null
                                  ? `Bear ${fmtPrice(h.model_bear_target)} · Bull ${fmtPrice(h.model_bull_target)}`
                                  : h.symbol)
                              }`}
                            >
                              <div className="font-semibold text-slate-100 group-hover:text-cyan-300 transition whitespace-nowrap flex items-center justify-end gap-1">
                                {h.model_pt_is_custom && (
                                  <span
                                    className="px-1 py-0.5 rounded text-[9px] font-semibold bg-indigo-500/20 border border-indigo-500/40 text-indigo-300"
                                    title="Custom published PT"
                                  >
                                    Custom
                                  </span>
                                )}
                                {fmtPrice(h.model_base_target)}
                              </div>
                              <div className="flex items-center gap-1">
                                {h.model_upside_pct != null && (
                                  <span
                                    className={`text-[10px] font-semibold ${
                                      h.model_upside_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                                    }`}
                                  >
                                    {fmtPct(h.model_upside_pct, true)}
                                  </span>
                                )}
                                <span
                                  className={`px-1 py-0.5 rounded text-[9px] font-semibold border ${
                                    h.cycle_risk_level === "Low"
                                      ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                      : h.cycle_risk_level === "Moderate"
                                      ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                                      : h.cycle_risk_level === "Elevated"
                                      ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                                      : h.cycle_risk_level
                                      ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                      : "bg-slate-800 border-slate-700 text-slate-400"
                                  }`}
                                >
                                  {shortCycleLabel(h.cycle_risk_level)}
                                </span>
                              </div>
                            </button>
                          ) : (
                            <div
                              className="inline-flex flex-col items-end gap-0.5"
                              title={
                                h.model_pt_summary ??
                                (h.model_bear_target != null || h.model_bull_target != null
                                  ? `Bear ${fmtPrice(h.model_bear_target)} · Bull ${fmtPrice(h.model_bull_target)}`
                                  : undefined)
                              }
                            >
                              <div className="font-semibold text-slate-100 whitespace-nowrap flex items-center justify-end gap-1">
                                {h.model_pt_is_custom && (
                                  <span
                                    className="px-1 py-0.5 rounded text-[9px] font-semibold bg-indigo-500/20 border border-indigo-500/40 text-indigo-300"
                                    title="Custom published PT"
                                  >
                                    Custom
                                  </span>
                                )}
                                {fmtPrice(h.model_base_target)}
                              </div>
                              <div className="flex items-center gap-1">
                                {h.model_upside_pct != null && (
                                  <span
                                    className={`text-[10px] font-semibold ${
                                      h.model_upside_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                                    }`}
                                  >
                                    {fmtPct(h.model_upside_pct, true)}
                                  </span>
                                )}
                                <span
                                  className={`px-1 py-0.5 rounded text-[9px] font-semibold border ${
                                    h.cycle_risk_level === "Low"
                                      ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                      : h.cycle_risk_level === "Moderate"
                                      ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                                      : h.cycle_risk_level === "Elevated"
                                      ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                                      : h.cycle_risk_level
                                      ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                      : "bg-slate-800 border-slate-700 text-slate-400"
                                  }`}
                                >
                                  {shortCycleLabel(h.cycle_risk_level)}
                                </span>
                              </div>
                            </div>
                          )
                        ) : (
                          <span className="text-slate-600">—</span>
                        )}
                      </td>

                      {/* 9. Stance (Decision & Expand Chevron) */}
                      <td
                        className="py-1.5 px-3 text-right leading-tight"
                        title={stance.reasons.join(" · ")}
                      >
                        <div className="inline-flex flex-col items-end gap-0.5">
                          <div className="inline-flex items-center gap-1">
                            <span
                              className={`px-1.5 py-0.5 rounded border text-[10px] font-bold whitespace-nowrap ${stanceBadgeCls(
                                stance.tone
                              )}`}
                            >
                              {stance.label}
                            </span>
                            {isExpanded ? (
                              <ChevronUp className="w-3.5 h-3.5 text-cyan-300 shrink-0" />
                            ) : (
                              <ChevronDown className="w-3.5 h-3.5 text-slate-500 shrink-0" />
                            )}
                          </div>
                          {stance.tags.length > 0 && (
                            <div className="text-[9.5px] text-slate-400 truncate max-w-[135px]">
                              {stance.tags.join(" · ")}
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>

                    {/* Expanded Inline Action & Detail Drawer */}
                    {isExpanded && (
                      <tr className="bg-slate-950/85 border-l-2 border-l-cyan-400">
                        <td colSpan={10} className="px-4 py-2.5">
                          {isEditing ? (
                            <div
                              className="flex flex-wrap items-end gap-2.5 text-[11px]"
                              onClick={(e) => e.stopPropagation()}
                            >
                              <label className="space-y-1">
                                <span className="text-slate-400 block">Shares</span>
                                <input
                                  type="number"
                                  step="any"
                                  value={editShares}
                                  onChange={(e) => setEditShares(e.target.value)}
                                  className="w-20 px-2 py-1 rounded bg-slate-900 border border-cyan-500/60 text-right text-slate-100 tabular-nums"
                                />
                              </label>
                              <label className="space-y-1">
                                <span className="text-slate-400 block">Avg Cost ($)</span>
                                <input
                                  type="number"
                                  step="any"
                                  value={editCost}
                                  onChange={(e) => setEditCost(e.target.value)}
                                  className="w-24 px-2 py-1 rounded bg-slate-900 border border-cyan-500/60 text-right text-slate-100 tabular-nums"
                                />
                              </label>
                              <label className="space-y-1">
                                <span className="text-rose-300/90 block">Stop ($)</span>
                                <input
                                  type="number"
                                  step="any"
                                  min="0"
                                  value={editStop}
                                  onChange={(e) => setEditStop(e.target.value)}
                                  placeholder="Optional"
                                  className="w-20 px-2 py-1 rounded bg-slate-900 border border-rose-500/50 text-right text-slate-100 tabular-nums"
                                />
                              </label>
                              <label className="space-y-1">
                                <span className="text-emerald-300/90 block">Target ($)</span>
                                <input
                                  type="number"
                                  step="any"
                                  min="0"
                                  value={editTarget}
                                  onChange={(e) => setEditTarget(e.target.value)}
                                  placeholder="Optional"
                                  className="w-20 px-2 py-1 rounded bg-slate-900 border border-emerald-500/50 text-right text-slate-100 tabular-nums"
                                />
                              </label>
                              <label className="space-y-1">
                                <span className="text-slate-400 block">Target Wt (%)</span>
                                <input
                                  type="number"
                                  step="any"
                                  min="0"
                                  max="100"
                                  value={editTargetWt}
                                  onChange={(e) => setEditTargetWt(e.target.value)}
                                  placeholder="Wt %"
                                  className="w-16 px-2 py-1 rounded bg-slate-900 border border-cyan-500/50 text-right text-slate-100 tabular-nums"
                                />
                              </label>
                              <div className="space-y-1">
                                <span className="text-slate-400 block">Sleeve</span>
                                <div className="inline-flex items-center rounded bg-slate-900 border border-slate-700 p-0.5">
                                  {(["core", "swing", "turnaround"] as const).map((slKey) => {
                                    const active = editSleeve === slKey;
                                    const label =
                                      slKey === "core" ? "Core" : slKey === "swing" ? "Swing" : "Turn";
                                    return (
                                      <button
                                        key={slKey}
                                        type="button"
                                        onClick={() => setEditSleeve(slKey)}
                                        className={`px-2 py-0.5 rounded text-[10.5px] font-semibold transition ${
                                          active
                                            ? "bg-cyan-500/25 text-cyan-200"
                                            : "text-slate-400 hover:text-slate-200"
                                        }`}
                                      >
                                        {label}
                                      </button>
                                    );
                                  })}
                                </div>
                              </div>
                              <label className="space-y-1 flex-1 min-w-[160px]">
                                <span className="text-slate-400 block">Notes</span>
                                <input
                                  type="text"
                                  value={editNotes}
                                  onChange={(e) => setEditNotes(e.target.value)}
                                  placeholder="Notes..."
                                  className="w-full px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
                                />
                              </label>
                              <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 py-1.5 cursor-pointer select-none">
                                <input
                                  type="checkbox"
                                  checked={editAdjustCash}
                                  onChange={(e) => setEditAdjustCash(e.target.checked)}
                                  className="rounded border-slate-600 bg-slate-950 text-cyan-500"
                                />
                                Adjust cash
                              </label>
                              <div className="flex items-center gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => handleSaveEdit(h.symbol)}
                                  disabled={savingEdit}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/50 text-emerald-200 font-semibold"
                                >
                                  <Check className="w-3.5 h-3.5" />
                                  {savingEdit ? "Saving..." : "Save"}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setEditingSym(null)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300"
                                >
                                  <X className="w-3.5 h-3.5" />
                                  Cancel
                                </button>
                              </div>
                            </div>
                          ) : (
                            <div
                              className="flex flex-wrap items-center justify-between gap-3 text-[11px]"
                              onClick={(e) => e.stopPropagation()}
                            >
                              {/* Left: Action Buttons */}
                              <div className="flex flex-wrap items-center gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => setTradeTarget({ holding: h, action: "buy" })}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold"
                                >
                                  <Plus className="w-3 h-3" /> Buy / Add
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setTradeTarget({ holding: h, action: "sell" })}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 font-semibold"
                                >
                                  <Minus className="w-3 h-3" /> Trim / Sell
                                </button>
                                {onOpenSwapSimulator && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      onOpenSwapSimulator({
                                        sellSymbol: h.symbol,
                                        plannedAmount: Math.max(500, Math.round(h.market_value)),
                                      })
                                    }
                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/40 text-indigo-200 font-semibold"
                                    title={`Simulate selling or trimming ${h.symbol} into an Antechamber candidate`}
                                  >
                                    <ArrowLeftRight className="w-3 h-3" /> Swap
                                  </button>
                                )}
                                {onOpenPtBuilder && (
                                  <button
                                    type="button"
                                    onClick={() => onOpenPtBuilder(h.symbol)}
                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold"
                                    title={`Open ${h.symbol} in Target Lock to inspect or override Model PT`}
                                  >
                                    <Target className="w-3 h-3" /> Target Lock
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => startEditing(h)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium"
                                >
                                  <Pencil className="w-3 h-3 text-cyan-300" /> Edit
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void handleAutoPlanLevels({ symbol: h.symbol, overwrite: true })}
                                  disabled={autoPlanningLevels || recalcSym === h.symbol}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium disabled:opacity-50"
                                  title={`Recalculate 2× ATR Stop Loss & Price Target for ${h.symbol}`}
                                >
                                  <RefreshCw
                                    className={`w-3 h-3 text-emerald-300 ${recalcSym === h.symbol ? "animate-spin" : ""}`}
                                  />
                                  Recalc 2× ATR
                                </button>
                                <div className="inline-flex items-center rounded-lg bg-slate-900 border border-slate-700 p-0.5 ml-1">
                                  {(["core", "swing", "turnaround"] as const).map((slKey) => {
                                    const active = (h.sleeve || "core").toLowerCase() === slKey;
                                    const label =
                                      slKey === "core" ? "Core" : slKey === "swing" ? "Swing" : "Turn";
                                    return (
                                      <button
                                        key={slKey}
                                        type="button"
                                        onClick={() => void handleQuickSleeveChange(h.symbol, slKey)}
                                        className={`px-1.5 py-0.5 rounded text-[10px] font-semibold transition ${
                                          active
                                            ? "bg-cyan-500/25 text-cyan-200"
                                            : "text-slate-400 hover:text-slate-200"
                                        }`}
                                      >
                                        {label}
                                      </button>
                                    );
                                  })}
                                </div>
                                {confirmDeleteSym === h.symbol ? (
                                  <div className="inline-flex items-center gap-1 ml-1">
                                    <button
                                      type="button"
                                      onClick={() => handleDelete(h.symbol, true)}
                                      className="px-2 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/35 border border-emerald-500/50 text-[10px] font-bold text-emerald-200"
                                    >
                                      Sell &amp; Credit
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => handleDelete(h.symbol, false)}
                                      className="px-2 py-1 rounded bg-rose-500/25 hover:bg-rose-500/40 border border-rose-500/50 text-[10px] font-bold text-rose-200"
                                    >
                                      Remove
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => setConfirmDeleteSym(null)}
                                      className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300"
                                    >
                                      Cancel
                                    </button>
                                  </div>
                                ) : (
                                  <button
                                    type="button"
                                    onClick={() => setConfirmDeleteSym(h.symbol)}
                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-rose-500/15 border border-slate-800 hover:border-rose-500/40 text-slate-400 hover:text-rose-300"
                                  >
                                    <Trash2 className="w-3 h-3" /> Remove
                                  </button>
                                )}
                              </div>

                              {/* Right: Compact Secondary Context */}
                              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] text-slate-400 tabular-nums">
                                {(h.model_bear_target != null || h.model_bull_target != null) && (
                                  <span>
                                    Model: Bear <strong className="text-slate-200">{fmtPrice(h.model_bear_target)}</strong> · Bull{" "}
                                    <strong className="text-slate-200">{fmtPrice(h.model_bull_target)}</strong>
                                  </span>
                                )}
                                {(h.annual_dividend > 0 || nextDiv) && (
                                  <span>
                                    Div: <strong className="text-cyan-300">{h.annual_dividend > 0 ? fmtMoney(h.annual_dividend) : "—"}/yr</strong>
                                    {nextDiv ? ` (${nextDiv.label})` : ""}
                                  </span>
                                )}
                                {stance.rebalanceDeltaUsd != null && stance.rebalanceDriftPct != null && (
                                  <span
                                    className={
                                      Math.abs(stance.rebalanceDriftPct) < 0.25 &&
                                      Math.abs(stance.rebalanceDeltaUsd) < 25
                                        ? "text-emerald-300"
                                        : stance.rebalanceDeltaUsd < 0
                                        ? "text-amber-300 font-medium"
                                        : "text-cyan-300 font-medium"
                                    }
                                  >
                                    {Math.abs(stance.rebalanceDriftPct) < 0.25 &&
                                    Math.abs(stance.rebalanceDeltaUsd) < 25
                                      ? "Weight: On target"
                                      : stance.rebalanceDeltaUsd < 0
                                      ? `Rebal: Trim ${fmtMoney(Math.abs(stance.rebalanceDeltaUsd))}`
                                      : `Rebal: Buy ${fmtMoney(stance.rebalanceDeltaUsd)}`}
                                  </span>
                                )}
                                {h.next_earnings_date && (
                                  <span>
                                    Earnings: <strong className="text-slate-200">{h.next_earnings_date}</strong>
                                    {dEarn != null && dEarn >= 0 ? ` (${dEarn}d)` : ""}
                                  </span>
                                )}
                                {h.notes && (
                                  <span className="text-slate-300 italic truncate max-w-[220px]" title={h.notes}>
                                    &ldquo;{h.notes}&rdquo;
                                  </span>
                                )}
                                {stance.reasons.length > 0 && (
                                  <span className="text-slate-300">
                                    Signal: {stance.reasons.slice(0, 2).join(" · ")}
                                  </span>
                                )}
                              </div>
                            </div>
                          )}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}

              {sortedHoldings.length === 0 && (
                <tr>
                  <td colSpan={10} className="py-10 text-center text-xs text-slate-500">
                    {data.holdings.length > 0 && (stanceFilter !== "all" || macroFilter !== "all" || playbookFilter !== "all") ? (
                      <span>
                        No holdings match the active filters.{" "}
                        <button
                          type="button"
                          onClick={() => {
                            setStanceFilter("all");
                            setMacroFilter("all");
                            setPlaybookFilter("all");
                          }}
                          className="text-cyan-300 font-semibold hover:underline"
                        >
                          Show all {data.holdings.length} positions
                        </button>
                      </span>
                    ) : (
                      "No holdings yet. Add any stock or ETF above to track live P&L, dividends, and quant risk signals."
                    )}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
              </>
            )}

            {activeTab === "charts" && (
              <div className="space-y-4">
                {data.holdings.length === 0 && data.cash === 0 ? (
                  <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-400">
                    No portfolio positions or cash yet. Add a holding on the{" "}
                    <button
                      type="button"
                      onClick={() => setActiveTab("holdings")}
                      className="text-cyan-300 font-semibold hover:underline"
                    >
                      Holdings
                    </button>{" "}
                    tab to view performance curves, allocation charts, risk stress tests, and return correlations.
                  </div>
                ) : (
                  <>
                    <div className="flex flex-wrap items-center gap-1.5 pb-1">
                      <div className="inline-flex flex-wrap rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
                        {(
                          [
                            { id: "performance", label: "Performance & Allocation" },
                            { id: "risk_xray", label: "Risk X-Ray" },
                            { id: "brinson", label: "Brinson Attribution" },
                            { id: "correlation", label: "Correlation" },
                          ] as const
                        ).map((st) => (
                          <button
                            key={st.id}
                            type="button"
                            onClick={() => setChartsSubTab(st.id)}
                            className={`px-3 py-1 rounded-md font-semibold transition ${
                              chartsSubTab === st.id
                                ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                                : "text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            {st.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    {chartsSubTab === "risk_xray" && (
                      <PortfolioRiskXRayPanel onSelectStock={onSelectStock} />
                    )}

                    {chartsSubTab === "brinson" && <PortfolioBrinsonPanel />}

                    {chartsSubTab === "correlation" && (
                      <PortfolioAnalyticsPanels
                        forcedTab="correlation"
                        transactions={data.recent_transactions ?? []}
                        dividends={data.upcoming_dividends ?? []}
                        realizedPnlTotal={data.realized_pnl_total ?? 0}
                        holdingCount={data.holdings.length}
                        onSelectStock={onSelectStock}
                        onSummaryUpdated={(next) => {
                          syncCashFields(next);
                          if (review) setReviewStale(true);
                          onPortfolioChanged?.();
                        }}
                      />
                    )}

                    {chartsSubTab === "performance" && (
                      <div className="space-y-5">
                    {data.macro_alignment && (() => {
                      const ma = data.macro_alignment;
                      const scoreVal = ma.composite_score ?? 0;
                      const expBadgeCls =
                        ma.exposure_status === "above_band"
                          ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                          : ma.exposure_status === "below_band"
                          ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                          : "bg-emerald-500/15 border-emerald-500/40 text-emerald-200";
                      const expLabel =
                        ma.exposure_status === "above_band"
                          ? "Above Band"
                          : ma.exposure_status === "below_band"
                          ? "Under-Invested"
                          : "In Band";
                      return (
                        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex flex-wrap items-center gap-2.5 tabular-nums">
                            <span className="inline-flex items-center gap-1.5 font-bold text-slate-100">
                              <Compass className="w-3.5 h-3.5 text-cyan-400" />
                              Macro Alignment:
                            </span>
                            <span className="px-2 py-0.5 rounded-full border border-cyan-500/40 bg-cyan-500/12 text-[11px] font-bold text-cyan-200">
                              {ma.quadrant} {scoreVal >= 0 ? `+${scoreVal}` : scoreVal}
                            </span>
                            <span className="text-[11px] text-emerald-300 font-semibold">
                              Tailwind {ma.tailwind_weight_pct.toFixed(1)}%
                            </span>
                            <span className="text-slate-600">·</span>
                            <span className="text-[11px] text-rose-300 font-semibold">
                              Headwind {ma.headwind_weight_pct.toFixed(1)}%
                            </span>
                            <span className="text-slate-600">·</span>
                            <span className="text-[11px] text-slate-300">
                              Invested <strong>{ma.invested_pct.toFixed(1)}%</strong> vs {ma.equity_exposure_band}
                            </span>
                            <span className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${expBadgeCls}`}>
                              {expLabel}
                            </span>
                            <span className="text-[11px] text-slate-400">
                              Cash {ma.cash_weight_pct.toFixed(1)}%
                            </span>
                          </div>
                          {onOpenMacroHorizon && (
                            <button
                              type="button"
                              onClick={onOpenMacroHorizon}
                              className="text-[11px] font-semibold text-cyan-300 hover:text-cyan-200 whitespace-nowrap"
                            >
                              Macro Horizon →
                            </button>
                          )}
                        </div>
                      );
                    })()}

                    <PortfolioPerformanceCard
                      refreshVersion={refreshVersion}
                      portfolioVersion={portfolioVersion}
                    />

                    {data.holdings.length > 0 && (
                      <>
                        <PortfolioChartsPanel data={data} onSelectStock={onSelectStock} />

                        {/* Risk & Stress Analytics Panel */}
                        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-300">
                                <ShieldAlert className="w-4 h-4 text-cyan-400" />
                                Sector &amp; Concentration Breakdown
                              </div>
                              <div className="flex items-center gap-2 text-[11px]">
                                <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 tabular-nums">
                                  HHI: <strong>{Math.round(data.concentration_hhi ?? 0)}</strong>
                                </span>
                                {(data.max_position_weight_pct ?? 0) > 25 && (
                                  <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-amber-300 font-semibold tabular-nums">
                                    Top Pos {(data.max_position_weight_pct ?? 0).toFixed(1)}% (&gt;25%)
                                  </span>
                                )}
                              </div>
                            </div>
                            <div className="space-y-2">
                              {(data.sector_weights ?? []).map((sw) => {
                                const normAlias: Record<string, string> = {
                                  "information technology": "technology",
                                  "consumer discretionary": "consumer cyclical",
                                  "consumer staples": "consumer defensive",
                                  financials: "financial services",
                                  "health care": "healthcare",
                                  materials: "basic materials",
                                };
                                const normSec = (s: string) => {
                                  const k = s.trim().toLowerCase();
                                  return normAlias[k] ?? k;
                                };
                                const sKey = normSec(sw.sector);
                                const isFav = (macroHorizon?.action_posture?.favored_sectors ?? []).some(
                                  (fs) => normSec(fs) === sKey
                                );
                                const isHw = (macroHorizon?.action_posture?.headwind_sectors ?? []).some(
                                  (hs) => normSec(hs) === sKey
                                );
                                return (
                                <div key={sw.sector} className="space-y-1">
                                  <div className="flex items-center justify-between text-[11px]">
                                    <span className="inline-flex items-center gap-1.5 text-slate-200 font-medium">
                                      {isFav && (
                                        <span
                                          className="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0"
                                          title={`${macroHorizon?.quadrant || "Macro"} tailwind sector`}
                                        />
                                      )}
                                      {isHw && (
                                        <span
                                          className="w-1.5 h-1.5 rounded-full bg-rose-400 shrink-0"
                                          title={`${macroHorizon?.quadrant || "Macro"} headwind sector`}
                                        />
                                      )}
                                      {sw.sector}
                                      {sw.count > 0 ? ` (${sw.count})` : ""}
                                    </span>
                                    <span className="text-slate-400 tabular-nums">
                                      {fmtMoney(sw.value)} · <strong className="text-slate-200">{sw.weight_pct.toFixed(1)}%</strong>
                                    </span>
                                  </div>
                                  <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden">
                                    <div
                                      className={`h-full rounded-full ${
                                        sw.sector === "Cash" ? "bg-emerald-400" : "bg-cyan-400"
                                      }`}
                                      style={{ width: `${Math.min(100, Math.max(2, sw.weight_pct))}%` }}
                                    />
                                  </div>
                                </div>
                                );
                              })}
                            </div>
                          </div>

                          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
                            <div className="flex items-center justify-between">
                              <div className="text-xs font-bold uppercase tracking-wider text-slate-300">
                                Downside &amp; Upside Scenario Stress
                              </div>
                              <span className="text-[11px] text-slate-500">Bear PT · Beta Shock · Base PT</span>
                            </div>
                            <div className="grid grid-cols-3 gap-3">
                              <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                                <div className="text-[11px] text-slate-400">Model Bear Case</div>
                                <div className="text-sm font-bold text-rose-300 tabular-nums mt-1">
                                  {fmtMoney(data.bear_case_value ?? data.total_value)}
                                </div>
                                <div className="text-[11px] text-rose-400/90 tabular-nums mt-0.5">
                                  {data.bear_case_drawdown_pct != null ? fmtPct(data.bear_case_drawdown_pct, true) : "—"} vs now
                                </div>
                              </div>

                              <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                                <div className="text-[11px] text-slate-400">SPY -15% Shock</div>
                                <div className="text-sm font-bold text-amber-300 tabular-nums mt-1">
                                  {fmtSignedCurrency(data.stress_spy_down_15_pnl ?? 0)}
                                </div>
                                <div className="text-[11px] text-slate-400 tabular-nums mt-0.5">
                                  Beta-weighted equity impact
                                </div>
                              </div>

                              <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                                <div className="text-[11px] text-slate-400">Model Base Case</div>
                                <div className="text-sm font-bold text-emerald-300 tabular-nums mt-1">
                                  {fmtMoney(data.base_case_value ?? data.total_value)}
                                </div>
                                <div className="text-[11px] text-emerald-400/90 tabular-nums mt-0.5">
                                  {data.base_case_upside_pct != null ? fmtPct(data.base_case_upside_pct, true) : "—"} vs now
                                </div>
                              </div>
                            </div>
                          </div>
                        </div>
                      </>
                    )}
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            {activeTab === "sold" && (
              <div className="space-y-4">
                <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => setSoldSubTab("closed")}
                    className={`px-3 py-1 rounded-md font-semibold transition ${
                      soldSubTab === "closed"
                        ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Closed Trades
                  </button>
                  <button
                    type="button"
                    onClick={() => setSoldSubTab("shadow")}
                    className={`px-3 py-1 rounded-md font-semibold transition ${
                      soldSubTab === "shadow"
                        ? "bg-purple-500/20 text-purple-200 border border-purple-500/40"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Shadow Account (vs. Playbook)
                  </button>
                </div>

                {soldSubTab === "shadow" ? (
                  <ShadowAccountPanel
                    refreshKey={portfolioVersion + refreshVersion + (data.recent_transactions?.length ?? 0)}
                    onSelectStock={onSelectStock}
                  />
                ) : (
                  <ClosedTradesPanel
                    refreshKey={portfolioVersion + refreshVersion + (data.recent_transactions?.length ?? 0)}
                    onSelectStock={onSelectStock}
                  />
                )}
              </div>
            )}

            {activeTab === "activity" && (
              <PortfolioAnalyticsPanels
                forcedTab="activity"
                transactions={data.recent_transactions ?? []}
                dividends={data.upcoming_dividends ?? []}
                realizedPnlTotal={data.realized_pnl_total ?? 0}
                holdingCount={data.holdings.length}
                cash={data.cash}
                cashApyPct={data.cash_apy_pct ?? 3.25}
                annualCashInterest={data.annual_cash_interest ?? 0}
                onSelectStock={onSelectStock}
                onSummaryUpdated={(next) => {
                  syncCashFields(next);
                  if (review) setReviewStale(true);
                  onPortfolioChanged?.();
                }}
              />
            )}

            {activeTab === "dividends" && (
              <PortfolioAnalyticsPanels
                forcedTab="dividends"
                transactions={data.recent_transactions ?? []}
                dividends={data.upcoming_dividends ?? []}
                realizedPnlTotal={data.realized_pnl_total ?? 0}
                holdingCount={data.holdings.length}
                cash={data.cash}
                cashApyPct={data.cash_apy_pct ?? 3.25}
                annualCashInterest={data.annual_cash_interest ?? 0}
                onSelectStock={onSelectStock}
                onSummaryUpdated={(next) => {
                  syncCashFields(next);
                  if (review) setReviewStale(true);
                  onPortfolioChanged?.();
                }}
              />
            )}

            {activeTab === "ai" && (
              data.holdings.length === 0 ? (
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-400">
                  Add holdings on the{" "}
                  <button
                    type="button"
                    onClick={() => setActiveTab("holdings")}
                    className="text-cyan-300 font-semibold hover:underline"
                  >
                    Holdings
                  </button>{" "}
                  tab before running an AI Portfolio Health Check.
                </div>
              ) : review ? (
                <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Sparkles className="w-4 h-4 text-cyan-400" />
                      <span className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                        AI Portfolio Health Check
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded border text-xs font-bold ${gradeBadgeStyle(
                          review.grade
                        )}`}
                      >
                        Grade: {review.grade}
                      </span>
                      {review.model_used?.startsWith("local:") && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-[10px] font-mono text-emerald-300">
                          <Cpu className="w-3 h-3" />
                          Local · Zero Cloud ({review.model_used.replace(/^local:/, "")})
                        </span>
                      )}
                      <span className="text-[11px] text-slate-500">
                        {new Date(review.generated_at).toLocaleString()}
                      </span>
                      {reviewStale && (
                        <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-[10px] font-semibold text-amber-300">
                          Holdings changed — click Regenerate
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-2">
                      {reviewError && <span className="text-xs text-rose-400">{reviewError}</span>}
                      <button
                        type="button"
                        onClick={() => handleRunReview(true, true)}
                        disabled={reviewLoading}
                        title="Run audit strictly on your loaded local model (holdings never leave your LAN)"
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-[11px] font-semibold text-emerald-300 disabled:opacity-50"
                      >
                        <Cpu className={`w-3 h-3 ${reviewLoading ? "animate-spin" : ""}`} />
                        Private Local Audit
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRunReview(true, false)}
                        disabled={reviewLoading}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50"
                      >
                        <RefreshCw className={`w-3 h-3 ${reviewLoading ? "animate-spin" : ""}`} />
                        {reviewLoading ? "Analyzing..." : "Regenerate"}
                      </button>
                    </div>
                  </div>

                  <p className="text-xs text-slate-200 leading-relaxed">{review.summary}</p>

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                      <div className="text-[11px] font-bold uppercase tracking-wider text-rose-400">
                        Concentration &amp; Risks
                      </div>
                      <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                        {review.risks.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                      <div className="text-[11px] font-bold uppercase tracking-wider text-amber-400">
                        Watch / Trim Candidates
                      </div>
                      <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                        {review.trim_candidates.map((t, i) => (
                          <li key={i}>{t}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                      <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
                        Diversification Ideas
                      </div>
                      <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                        {review.add_ideas.map((a, i) => (
                          <li key={i}>{a}</li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  {review.action_tickers.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">
                        Mentioned Tickers:
                      </span>
                      {review.action_tickers.map((sym) => (
                        <button
                          key={sym}
                          type="button"
                          onClick={() => onSelectStock(sym)}
                          className="px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-300 text-[11px] font-semibold transition"
                        >
                          {sym}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <div className="bg-slate-900/70 border border-slate-800 rounded-xl px-4 py-4 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
                    <div>
                      <div className="text-xs font-semibold text-slate-100">
                        AI Portfolio Health Check
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Audit portfolio concentration, weighted buy quality, beta exposure, and Strong Buy diversification ideas
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2.5">
                    {reviewError && <span className="text-xs text-rose-400">{reviewError}</span>}
                    <button
                      type="button"
                      onClick={() => handleRunReview(true, true)}
                      disabled={reviewLoading}
                      title="Audit your portfolio strictly on your loaded local model (zero cloud calls)"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 text-xs font-semibold disabled:opacity-50 transition"
                    >
                      <Cpu className={`w-3.5 h-3.5 ${reviewLoading ? "animate-spin" : ""}`} />
                      Private Local Audit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleRunReview(false, false)}
                      disabled={reviewLoading}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition"
                    >
                      <Sparkles className={`w-3.5 h-3.5 ${reviewLoading ? "animate-spin" : ""}`} />
                      {reviewLoading ? "Analyzing Portfolio..." : "Run AI Portfolio Review"}
                    </button>
                  </div>
                </div>
              )
            )}
            </div>
          </>
        );
      })()}

      <PortfolioTradeModal
        holding={tradeTarget?.holding ?? null}
        initialAction={tradeTarget?.action ?? "buy"}
        portfolioCash={data?.cash ?? 0}
        totalPortfolioValue={data?.total_value ?? 0}
        onClose={() => setTradeTarget(null)}
        onExecuted={(next) => {
          syncCashFields(next);
          setTradeTarget(null);
          if (review) setReviewStale(true);
          onPortfolioChanged?.();
        }}
      />

      <PortfolioRebalancerModal
        open={rebalancerOpen}
        holdings={data?.holdings ?? []}
        totalValue={data?.total_value ?? 0}
        cash={data?.cash ?? 0}
        onClose={() => setRebalancerOpen(false)}
        onApplied={() => {
          void loadPortfolio();
          onPortfolioChanged?.();
        }}
      />

      <PortfolioCsvModal
        open={csvModalOpen}
        existingCount={data?.holdings.length ?? 0}
        onClose={() => setCsvModalOpen(false)}
        onImported={(res) => {
          syncCashFields(res.summary);
          if (review) setReviewStale(true);
          onPortfolioChanged?.();
        }}
      />
    </div>
  );
};
