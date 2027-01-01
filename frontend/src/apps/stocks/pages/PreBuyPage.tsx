import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRightCircle,
  BarChart3,
  Bookmark,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cloud,
  Compass,
  Cpu,
  GitCompare,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  Search,
  Sparkles,
  Table2,
  Target,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { api } from "../api";
import { AiRatingBadge } from "../components/AiRatingBadge";
import { InfoTooltip } from "../components/InfoTooltip";
import { PriceSparkline1W } from "../components/PriceSparkline1W";
import { PlaybookGuardrailsStrip, type PlaybookFilterMode } from "../components/PlaybookGuardrailsStrip";
import { PromoteToPortfolioModal } from "../components/PromoteToPortfolioModal";
import { SignalBacktestPanel } from "../components/SignalBacktestPanel";
import type { SwapSimulatorSeed } from "../components/SwapSimulatorModal";
import {
  PREBUY_RANKER_EVENT,
  RankerDeltaBadges,
  RankerFreshnessBadges,
  rankerActionBadgeCls,
} from "../components/RankerBadges";
import { BargainRadarPanel } from "../components/TacticalSignalsPanel";
import type {
  IpoLockupBadgeInfo,
  PortfolioHoldingItem,
  PositionSleeve,
  PreBuyAiRankResponse,
  PreBuyItem,
  PreBuyPromoteResponse,
  PreBuyScorecardResponse,
  PreBuyStage,
  PreBuySummaryResponse,
  QuiverBadgeInfo,
  TacticalSignalsResponse,
} from "../types";
import { fmtPct, fmtPrice, scoreTextColor, tierStyle } from "../utils/format";

interface Props {
  prebuy: PreBuySummaryResponse | null;
  ownedMap: Record<string, PortfolioHoldingItem>;
  prebuyMap?: Record<string, PreBuyItem>;
  initialTabSeed?: { tab: PreBuyTab; nonce: number };
  onSelectStock: (symbol: string) => void;
  onCompareSymbols: (symbols: string[]) => void;
  onOpenPlaybook?: () => void;
  onOpenSwapSimulator?: (seed?: Partial<SwapSimulatorSeed>) => void;
  onOpenMacroHorizon?: () => void;
  onOpenPtBuilder?: (symbol: string) => void;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onStageAndAutoPlan?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onPreBuyUpdated: (next: PreBuySummaryResponse) => void;
  onPromoted: (res: PreBuyPromoteResponse) => void;
}

type PreBuyTab = "queue" | "ranker" | "discovery" | "scorecard";
type StageFilter = "all" | "buy_zone" | "near_zone" | PreBuyStage;
type SortKey = "priority" | "entry_dist" | "day_chg" | "week_chg" | "score" | "model_upside" | "planned" | "rsi";

const SORT_OPTIONS: Array<{ id: SortKey; label: string }> = [
  { id: "priority", label: "Zone & Stage" },
  { id: "entry_dist", label: "Closest Entry" },
  { id: "day_chg", label: "Today %" },
  { id: "week_chg", label: "1W Trend" },
  { id: "score", label: "Buy Score" },
  { id: "model_upside", label: "Model Upside" },
  { id: "planned", label: "Planned $" },
  { id: "rsi", label: "Lowest RSI" },
];

function formatRiskReward(val?: number | null): { text: string; title?: string } {
  if (val == null || val <= 0) return { text: "—" };
  if (val > 15) {
    return {
      text: "15R+",
      title: `Exact R:R ${val.toFixed(1)}R (very tight downside denominator)`,
    };
  }
  return { text: `${val >= 10 ? val.toFixed(1) : Number(val.toFixed(2))}R` };
}

function stageBadgeCls(stage: string): string {
  if (stage === "ready") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (stage === "pullback") return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
}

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

function shortStageLabel(stage: string): string {
  if (stage === "ready") return "Ready";
  if (stage === "pullback") return "Pullback";
  return "Research";
}

function shortKnifeLabel(status?: string | null): string | null {
  if (status === "stabilized") return "Stabilized";
  if (status === "falling_knife") return "Knife";
  if (status === "stretched_high") return "Extended";
  if (status === "pullback_watch") return "Pullback";
  return null;
}

export const PreBuyPage: React.FC<Props> = ({
  prebuy,
  ownedMap,
  prebuyMap: prebuyMapProp,
  initialTabSeed,
  onSelectStock,
  onCompareSymbols,
  onOpenPlaybook,
  onOpenSwapSimulator,
  onOpenMacroHorizon,
  onOpenPtBuilder,
  onStagePreBuy,
  onStageAndAutoPlan,
  onPreBuyUpdated,
  onPromoted,
}) => {
  const [activeTab, setActiveTab] = useState<PreBuyTab>(initialTabSeed?.tab ?? "queue");
  const [stageFilter, setStageFilter] = useState<StageFilter>("all");
  const [playbookFilter, setPlaybookFilter] = useState<PlaybookFilterMode>("all");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<SortKey>("priority");
  const [selectedCompare, setSelectedCompare] = useState<string[]>([]);
  const [showStageForm, setShowStageForm] = useState(false);
  const [expandedSym, setExpandedSym] = useState<string | null>(null);
  const [lockupMap, setLockupMap] = useState<Record<string, IpoLockupBadgeInfo>>({});
  const [quiverBadges, setQuiverBadges] = useState<Record<string, QuiverBadgeInfo>>({});
  const [toolsOpen, setToolsOpen] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .getIpoLockupsBySymbol()
      .then((res) => {
        if (active && res?.lockups) setLockupMap(res.lockups);
      })
      .catch(() => {
        // silent optional enrichment
      });
    api
      .getQuiverBadges()
      .then((res) => {
        if (active && res?.badges) setQuiverBadges(res.badges);
      })
      .catch(() => {
        // silent optional enrichment
      });
    return () => {
      active = false;
    };
  }, []);
  const [sortOpen, setSortOpen] = useState(false);
  const toolsRef = useRef<HTMLDivElement | null>(null);
  const sortRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!toolsOpen && !sortOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (toolsOpen && toolsRef.current && !toolsRef.current.contains(target)) {
        setToolsOpen(false);
      }
      if (sortOpen && sortRef.current && !sortRef.current.contains(target)) {
        setSortOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setToolsOpen(false);
        setSortOpen(false);
      }
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [toolsOpen, sortOpen]);

  // Stage New Stock form
  const [symInput, setSymInput] = useState("");
  const [stageInput, setStageInput] = useState<PreBuyStage>("ready");
  const [sleeveInput, setSleeveInput] = useState<PositionSleeve>("core");
  const [entryInput, setEntryInput] = useState("");
  const [stopInput, setStopInput] = useState("");
  const [targetInput, setTargetInput] = useState("");
  const [plannedInput, setPlannedInput] = useState("");
  const [notesInput, setNotesInput] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Inline edit state
  const [editingSym, setEditingSym] = useState<string | null>(null);
  const [editEntry, setEditEntry] = useState("");
  const [editStop, setEditStop] = useState("");
  const [editTarget, setEditTarget] = useState("");
  const [editPlanned, setEditPlanned] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  // Promote modal
  const [promoteItem, setPromoteItem] = useState<PreBuyItem | null>(null);

  // AI Pre-Buy Ranker & Automation
  const [rankerLocalOnly, setRankerLocalOnly] = useState(false);
  const [ranker, setRanker] = useState<PreBuyAiRankResponse | null>(null);
  const [rankerLoading, setRankerLoading] = useState(false);
  const [rankerError, setRankerError] = useState<string | null>(null);
  const [autoPlanning, setAutoPlanning] = useState(false);
  const [scorecard, setScorecard] = useState<PreBuyScorecardResponse | null>(null);
  const [scorecardLoading, setScorecardLoading] = useState(false);
  const [scorecardError, setScorecardError] = useState<string | null>(null);
  const [scorecardView, setScorecardView] = useState<"execution" | "signals">("execution");
  const [tacticalSignals, setTacticalSignals] = useState<TacticalSignalsResponse | null>(null);
  const scorecardLoadedRef = useRef(false);
  const extLoadedKeyRef = useRef<string>("");

  useEffect(() => {
    if (initialTabSeed?.tab) {
      setActiveTab(initialTabSeed.tab);
    }
  }, [initialTabSeed?.nonce]);

  useEffect(() => {
    const onRankerEvent = (ev: Event) => {
      const detail = (ev as CustomEvent<PreBuyAiRankResponse | null>).detail;
      if (detail && typeof detail === "object" && "ranked_picks" in detail) {
        if (Boolean(detail.include_portfolio ?? true)) {
          setRanker(detail);
          setRankerError(null);
        }
      }
    };
    window.addEventListener(PREBUY_RANKER_EVENT, onRankerEvent);
    return () => window.removeEventListener(PREBUY_RANKER_EVENT, onRankerEvent);
  }, []);

  useEffect(() => {
    if (!prebuy) return;
    let active = true;
    api
      .getCachedPreBuyRanker(true)
      .then((res) => {
        if (!active) return;
        setRanker(res ?? null);
      })
      .catch(() => {
        // non-fatal
      });
    return () => {
      active = false;
    };
  }, [prebuy?.total_count]);

  useEffect(() => {
    if (!prebuy || prebuy.total_count === 0) return;
    const key = prebuy.items.map((it) => it.symbol).join(",");
    if (!key || extLoadedKeyRef.current === key) return;
    extLoadedKeyRef.current = key;
    let active = true;
    api
      .getPreBuy(true)
      .then((extRes) => {
        if (active) {
          onPreBuyUpdated(extRes);
        }
      })
      .catch(() => {
        // Non-fatal extended-hours enrichment
      });
    return () => {
      active = false;
    };
  }, [prebuy, onPreBuyUpdated]);

  useEffect(() => {
    let active = true;
    api
      .getTacticalSignals({ limit: 40 })
      .then((res) => {
        if (active) setTacticalSignals(res);
      })
      .catch(() => {
        // non-fatal
      });
    return () => {
      active = false;
    };
  }, [prebuy?.total_count]);

  useEffect(() => {
    if (activeTab !== "scorecard" || scorecardLoadedRef.current) return;
    let active = true;
    setScorecardLoading(true);
    setScorecardError(null);
    api
      .getPreBuyScorecard()
      .then((sc) => {
        if (!active) return;
        scorecardLoadedRef.current = true;
        setScorecard(sc);
      })
      .catch((err) => {
        if (active) {
          setScorecardError(err instanceof Error ? err.message : "Failed to load execution scorecard");
        }
      })
      .finally(() => {
        if (active) setScorecardLoading(false);
      });
    return () => {
      active = false;
    };
  }, [activeTab]);

  const parseOptNum = (raw: string): number | null => {
    const t = raw.trim();
    if (!t) return null;
    const n = Number(t);
    return Number.isFinite(n) ? n : null;
  };

  const handleStageSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const sym = symInput.trim().toUpperCase();
    if (!sym) return;
    setSubmitting(true);
    setError(null);
    try {
      const next = await api.upsertPreBuy({
        symbol: sym,
        stage: stageInput,
        sleeve: sleeveInput,
        target_entry: parseOptNum(entryInput),
        stop_loss: parseOptNum(stopInput),
        price_target: parseOptNum(targetInput),
        planned_amount: parseOptNum(plannedInput),
        notes: notesInput.trim(),
      });
      onPreBuyUpdated(next);
      setSymInput("");
      setSleeveInput("core");
      setEntryInput("");
      setStopInput("");
      setTargetInput("");
      setPlannedInput("");
      setNotesInput("");
      setShowStageForm(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stage stock");
    } finally {
      setSubmitting(false);
    }
  };

  const handleQuickStageChange = async (symbol: string, stage: PreBuyStage) => {
    setError(null);
    try {
      const next = await api.updatePreBuy(symbol, { stage });
      onPreBuyUpdated(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update stage");
    }
  };

  const handleRemove = async (symbol: string) => {
    setError(null);
    try {
      const next = await api.deletePreBuy(symbol);
      onPreBuyUpdated(next);
      setSelectedCompare((prev) => prev.filter((s) => s !== symbol));
      if (editingSym === symbol) setEditingSym(null);
      if (expandedSym === symbol) setExpandedSym(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove item");
    }
  };

  const openEditor = (it: PreBuyItem) => {
    if (editingSym === it.symbol) {
      setEditingSym(null);
      return;
    }
    setExpandedSym(it.symbol);
    setEditingSym(it.symbol);
    setEditEntry(it.target_entry !== null && it.target_entry !== undefined ? String(it.target_entry) : "");
    setEditStop(it.stop_loss !== null && it.stop_loss !== undefined ? String(it.stop_loss) : "");
    setEditTarget(it.price_target !== null && it.price_target !== undefined ? String(it.price_target) : "");
    setEditPlanned(it.planned_amount !== null && it.planned_amount !== undefined ? String(it.planned_amount) : "");
    setEditNotes(it.notes || "");
  };

  const handleSaveEdit = async (symbol: string) => {
    setSavingEdit(true);
    setError(null);
    try {
      const next = await api.updatePreBuy(symbol, {
        target_entry: parseOptNum(editEntry),
        stop_loss: parseOptNum(editStop),
        price_target: parseOptNum(editTarget),
        planned_amount: parseOptNum(editPlanned),
        notes: editNotes.trim(),
      });
      onPreBuyUpdated(next);
      setEditingSym(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save plan");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleRunRanker = async (force = false, localOnly = false) => {
    setRankerLoading(true);
    setRankerError(null);
    try {
      const res = await api.generatePreBuyRanker(force, localOnly, true);
      setRanker(res);
      window.dispatchEvent(new CustomEvent(PREBUY_RANKER_EVENT, { detail: res }));
    } catch (err) {
      setRankerError(err instanceof Error ? err.message : "AI Pre-Buy Ranker failed");
    } finally {
      setRankerLoading(false);
    }
  };

  const handleAutoPlanAll = async (symbol?: string, overwrite = false) => {
    setAutoPlanning(true);
    setError(null);
    try {
      const updated = await api.autoPlanPreBuy({
        ...(symbol ? { symbol } : {}),
        sizing_mode: "portfolio_pct",
        portfolio_pct: 2.0,
        overwrite,
      });
      onPreBuyUpdated(updated);
      if (symbol && editingSym === symbol) {
        const refRow = updated.items.find((x) => x.symbol === symbol);
        if (refRow) {
          setEditEntry(refRow.target_entry != null ? String(refRow.target_entry) : "");
          setEditStop(refRow.stop_loss != null ? String(refRow.stop_loss) : "");
          setEditTarget(refRow.price_target != null ? String(refRow.price_target) : "");
          setEditPlanned(refRow.planned_amount != null ? String(refRow.planned_amount) : "");
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to auto-plan trade");
    } finally {
      setAutoPlanning(false);
    }
  };

  const handleApplySuggestedSize = async (symbol: string, amount: number) => {
    setError(null);
    try {
      const next = await api.updatePreBuy(symbol, { planned_amount: Math.round(amount * 100) / 100 });
      onPreBuyUpdated(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply suggested allocation");
    }
  };

  const handleStageAddFromRanker = async (symbol: string, amount: number) => {
    setError(null);
    try {
      const next = await api.upsertPreBuy({
        symbol,
        stage: "ready",
        planned_amount: Math.round(amount * 100) / 100,
      });
      onPreBuyUpdated(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to stage add-on for ${symbol}`);
    }
  };

  const handleStageDiscovery = async (symbol: string) => {
    setError(null);
    try {
      await api.upsertPreBuy({ symbol, stage: "pullback" });
      const planned = await api.autoPlanPreBuy({
        symbol,
        sizing_mode: "portfolio_pct",
        portfolio_pct: 2.0,
        overwrite: true,
      });
      onPreBuyUpdated(planned);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to stage ${symbol}`);
    }
  };

  const handleRefreshScorecard = async () => {
    setScorecardLoading(true);
    setScorecardError(null);
    try {
      const sc = await api.getPreBuyScorecard();
      scorecardLoadedRef.current = true;
      setScorecard(sc);
    } catch (err) {
      setScorecardError(err instanceof Error ? err.message : "Failed to load execution scorecard");
    } finally {
      setScorecardLoading(false);
    }
  };

  const toggleCompareSym = (sym: string) => {
    setSelectedCompare((prev) => {
      if (prev.includes(sym)) return prev.filter((s) => s !== sym);
      if (prev.length >= 4) return [...prev.slice(1), sym];
      return [...prev, sym];
    });
  };

  const rankerPickMap = useMemo(() => {
    const map = new Map<string, PreBuyAiRankResponse["ranked_picks"][number]>();
    for (const p of ranker?.ranked_picks ?? []) {
      map.set(p.symbol, p);
    }
    return map;
  }, [ranker?.ranked_picks]);

  const displayedItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = (prebuy?.items ?? []).filter((it) => {
      if (stageFilter === "buy_zone" && !it.in_buy_zone) return false;
      if (stageFilter === "near_zone" && !(it.near_buy_zone && !it.in_buy_zone)) return false;
      if (
        (stageFilter === "ready" || stageFilter === "pullback" || stageFilter === "researching") &&
        it.stage !== stageFilter
      ) {
        return false;
      }
      if (playbookFilter === "no_fly" && !(it.no_fly_matches && it.no_fly_matches.length > 0)) {
        return false;
      }
      if (q) {
        return (
          it.symbol.toLowerCase().includes(q) ||
          (it.name || "").toLowerCase().includes(q) ||
          (it.sector || "").toLowerCase().includes(q) ||
          (it.notes || "").toLowerCase().includes(q)
        );
      }
      return true;
    });

    if (sortBy === "priority") return list;
    return [...list].sort((a, b) => {
      if (sortBy === "entry_dist") {
        const av = a.pct_to_entry ?? 9999;
        const bv = b.pct_to_entry ?? 9999;
        return av - bv;
      }
      if (sortBy === "day_chg") {
        return (b.change_pct ?? -999) - (a.change_pct ?? -999);
      }
      if (sortBy === "week_chg") {
        return (b.change_1w_pct ?? -999) - (a.change_1w_pct ?? -999);
      }
      if (sortBy === "score") {
        return (b.composite_score ?? -1) - (a.composite_score ?? -1);
      }
      if (sortBy === "model_upside") {
        return (b.model_upside_pct ?? -999) - (a.model_upside_pct ?? -999);
      }
      if (sortBy === "planned") {
        return (b.planned_amount ?? -1) - (a.planned_amount ?? -1);
      }
      if (sortBy === "rsi") {
        return (a.rsi_14 ?? 999) - (b.rsi_14 ?? 999);
      }
      return 0;
    });
  }, [prebuy, stageFilter, playbookFilter, search, sortBy]);

  const compareTargets =
    selectedCompare.length >= 2
      ? selectedCompare
      : (prebuy?.items ?? []).slice(0, 4).map((i) => i.symbol);

  const holdingsCount = Object.keys(ownedMap).length;
  const prebuySymSet = useMemo(
    () => new Set((prebuy?.items ?? []).map((it) => it.symbol)),
    [prebuy?.items]
  );
  const effectivePrebuyMap = useMemo(() => {
    if (prebuyMapProp && Object.keys(prebuyMapProp).length > 0) return prebuyMapProp;
    const out: Record<string, PreBuyItem> = {};
    for (const it of prebuy?.items ?? []) out[it.symbol] = it;
    return out;
  }, [prebuyMapProp, prebuy?.items]);
  const canRunRanker = (prebuy?.total_count ?? 0) > 0 || holdingsCount > 0;
  const discoveryCount =
    tacticalSignals?.summary?.unstaged_count ?? prebuy?.discovery_candidates?.length ?? 0;
  const queueTotal = prebuy?.total_count ?? 0;
  const missingPlanCount = (prebuy?.items ?? []).filter(
    (it) =>
      it.target_entry == null ||
      it.stop_loss == null ||
      it.price_target == null ||
      it.planned_amount == null
  ).length;
  const stageFormOpen = showStageForm || queueTotal === 0;
  const deployableCash = prebuy?.deployable_cash_usd ?? prebuy?.portfolio_cash ?? 0;
  const fmtUsdInt = (v?: number | null) =>
    v != null && Number.isFinite(v) ? `$${Math.round(v).toLocaleString("en-US")}` : "—";

  return (
    <div className="space-y-3.5">
      {error && (
        <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300 flex items-center justify-between">
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)} className="text-rose-400 hover:text-rose-200">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Sticky Unified Antechamber KPI Strip + Folder-Tab Workspace Bar */}
      <FolderTabShell
        sticky
        ariaLabel="Antechamber sections"
        activeTab={activeTab}
        onTabChange={(id) => setActiveTab(id as PreBuyTab)}
        topContent={
          <div className="grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-slate-800/80 rounded-t-xl">
            <div className="px-3.5 py-2">
              <div className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight">
                <InfoTooltip term="antechamber_stages" showIcon>
                  <span>Staged Queue</span>
                </InfoTooltip>
              </div>
              <div className="text-lg font-bold tabular-nums text-slate-100 leading-snug mt-0.5">
                {queueTotal}
              </div>
              <div className="text-[10.5px] text-slate-500 tabular-nums truncate">
                {prebuy?.ready_count ?? 0} ready · {prebuy?.pullback_count ?? 0} pullback
              </div>
            </div>

            <div className="px-3.5 py-2">
              <div className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight">
                <InfoTooltip term="prebuy_buy_hurdle" showIcon>
                  <span>In Buy Zone</span>
                </InfoTooltip>
              </div>
              <div
                className={`text-lg font-bold tabular-nums leading-snug mt-0.5 ${
                  (prebuy?.in_buy_zone_count ?? 0) > 0 ? "text-emerald-400" : "text-slate-200"
                }`}
              >
                {prebuy?.in_buy_zone_count ?? 0}
              </div>
              <div className="text-[10.5px] text-slate-500 tabular-nums truncate">
                {prebuy?.near_buy_zone_count ?? 0} near · {prebuy?.earnings_warning_count ?? 0} earn warn
              </div>
            </div>

            <div className="px-3.5 py-2">
              <div className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight">
                <InfoTooltip
                  title="Planned Capital Budget"
                  summary="Total dollar size allocated across all active staged Pre-Buy entries compared against your deployable cash."
                  showIcon
                >
                  <span>Planned Budget</span>
                </InfoTooltip>
              </div>
              <div className="text-lg font-bold tabular-nums text-cyan-300 leading-snug mt-0.5">
                {fmtUsdInt(prebuy?.total_planned_amount ?? 0)}
              </div>
              <div className="text-[10.5px] text-slate-500 tabular-nums truncate">
                {deployableCash > 0
                  ? `${Math.round(((prebuy?.total_planned_amount ?? 0) / deployableCash) * 100)}% of deployable`
                  : "Set portfolio cash"}
              </div>
            </div>

            <div className="px-3.5 py-2">
              <div className="text-[10.5px] uppercase tracking-wider text-slate-400 font-semibold leading-tight">
                <InfoTooltip
                  title="Deployable Cash"
                  summary="Available portfolio cash after subtracting your safety buffer / barbell reserve, ready to fund Buy-Zone entries."
                  showIcon
                >
                  <span>Deployable Cash</span>
                </InfoTooltip>
              </div>
              <div className="text-lg font-bold tabular-nums text-slate-100 leading-snug mt-0.5">
                {fmtUsdInt(deployableCash)}
              </div>
              <div className="text-[10.5px] text-slate-500 tabular-nums truncate">
                Portfolio {fmtUsdInt(prebuy?.portfolio_cash ?? 0)}
              </div>
            </div>
          </div>
        }
        tabs={[
          {
            id: "queue",
            label: "Queue",
            icon: <Table2 className="w-3.5 h-3.5" />,
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {queueTotal}
              </span>
            ),
            dotColor: (prebuy?.in_buy_zone_count ?? 0) > 0 ? "emerald" : undefined,
            dotTitle:
              (prebuy?.in_buy_zone_count ?? 0) > 0
                ? `${prebuy?.in_buy_zone_count} in Buy Zone`
                : undefined,
          },
          {
            id: "ranker",
            label: "AI Ranker",
            icon: <Sparkles className="w-3.5 h-3.5" />,
            badge: ranker?.ranked_picks?.[0] ? (
              <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/30 text-[10px] text-cyan-300 font-bold">
                #1 {ranker.ranked_picks[0].symbol}
              </span>
            ) : undefined,
          },
          {
            id: "discovery",
            label: "Discovery",
            icon: <Compass className="w-3.5 h-3.5" />,
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {discoveryCount}
              </span>
            ),
          },
          {
            id: "scorecard",
            label: "Scorecard",
            icon: <BarChart3 className="w-3.5 h-3.5" />,
            badge:
              scorecard?.win_rate_pct != null ? (
                <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-emerald-300 tabular-nums">
                  {scorecard.win_rate_pct.toFixed(0)}%
                </span>
              ) : undefined,
          },
        ]}
        rightSlot={
          <div className="flex items-center gap-1.5">
            <div ref={toolsRef} className="relative">
              <button
                type="button"
                onClick={() => setToolsOpen((v) => !v)}
                aria-expanded={toolsOpen}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold border transition ${
                  toolsOpen
                    ? "bg-slate-800 border-cyan-500/50 text-cyan-200"
                    : "bg-slate-900/90 hover:bg-slate-800 border-slate-700/80 text-slate-200"
                }`}
                title="Queue maintenance & comparison tools"
              >
                {autoPlanning ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400" />
                ) : (
                  <Wrench className="w-3.5 h-3.5 text-slate-400" />
                )}
                <span>Tools</span>
                <ChevronDown
                  className={`w-3.5 h-3.5 text-slate-400 transition-transform ${
                    toolsOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {toolsOpen && (
                <div className="absolute right-0 top-full mt-1.5 w-72 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl shadow-black/80 p-1.5 z-40 space-y-1 text-xs">
                  <button
                    type="button"
                    disabled={autoPlanning || queueTotal === 0}
                    onClick={() => {
                      setToolsOpen(false);
                      void handleAutoPlanAll(undefined, false);
                    }}
                    className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-slate-800/80 disabled:opacity-50 flex items-start justify-between gap-2 transition"
                  >
                    <span className="flex items-start gap-2 min-w-0">
                      <Sparkles className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                      <span>
                        <span className="block font-semibold text-slate-100">Auto-Plan Missing</span>
                        <span className="block text-[10.5px] text-slate-400">
                          Fill missing Entry, SL, TP &amp; sizing
                        </span>
                      </span>
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-300 tabular-nums shrink-0">
                      {missingPlanCount}/{queueTotal}
                    </span>
                  </button>

                  <button
                    type="button"
                    disabled={autoPlanning || queueTotal === 0}
                    onClick={() => {
                      setToolsOpen(false);
                      void handleAutoPlanAll(undefined, true);
                    }}
                    className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-amber-500/10 disabled:opacity-50 flex items-start gap-2 transition"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                    <span>
                      <span className="block font-semibold text-amber-200">Overwrite All Plans</span>
                      <span className="block text-[10.5px] text-amber-300/70">
                        Recompute levels for all staged rows
                      </span>
                    </span>
                  </button>

                  <div className="border-t border-slate-800 my-1" />

                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      disabled={compareTargets.length < 2}
                      onClick={() => {
                        setToolsOpen(false);
                        onCompareSymbols(compareTargets);
                      }}
                      className="flex-1 text-left px-2.5 py-2 rounded-lg hover:bg-slate-800/80 disabled:opacity-50 flex items-center justify-between gap-2 transition"
                    >
                      <span className="inline-flex items-center gap-2 font-semibold text-cyan-200">
                        <GitCompare className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                        {selectedCompare.length >= 2
                          ? `Compare (${selectedCompare.length})`
                          : `Compare Top ${Math.max(compareTargets.length, 2)}`}
                      </span>
                    </button>
                    {selectedCompare.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setSelectedCompare([])}
                        className="px-2 py-1.5 rounded-lg text-[10.5px] text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 shrink-0"
                      >
                        Clear
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>

            {activeTab === "queue" && queueTotal > 0 && (
              <button
                type="button"
                onClick={() => setShowStageForm((v) => !v)}
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold border transition ${
                  stageFormOpen
                    ? "bg-slate-800 border-slate-700 text-slate-200"
                    : "bg-cyan-500/15 hover:bg-cyan-500/25 border-cyan-500/40 text-cyan-200"
                }`}
              >
                <Plus className="w-3.5 h-3.5" />
                Stage Stock
                {stageFormOpen ? (
                  <ChevronUp className="w-3.5 h-3.5 text-slate-400" />
                ) : (
                  <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                )}
              </button>
            )}
          </div>
        }
      />

      <div className="relative isolate z-0 space-y-3">

      {/* TAB 1: Staged Queue */}
      {activeTab === "queue" && (
        <div className="space-y-3">
          <PlaybookGuardrailsStrip
            mode="prebuy"
            holdingsCount={prebuy?.holdings_count ?? holdingsCount}
            maxHoldings={prebuy?.max_holdings ?? 19}
            holdingsCapStatus={prebuy?.holdings_cap_status}
            noFlyBreaches={(prebuy?.items ?? [])
              .filter((i) => (i.no_fly_matches?.length ?? 0) > 0)
              .map((i) => i.symbol)}
            cash={prebuy?.portfolio_cash ?? 0}
            permanentCashBufferUsd={prebuy?.permanent_cash_buffer_usd ?? 0}
            cashBufferFlexible={prebuy?.cash_buffer_flexible ?? true}
            macroPosture={
              prebuy?.macro_quadrant
                ? {
                    quadrant: prebuy.macro_quadrant,
                    compositeScore: prebuy.macro_score ?? 0,
                    exitRule: prebuy.macro_entry_posture ?? null,
                  }
                : null
            }
            onOpenMacroHorizon={onOpenMacroHorizon}
            activeFilter={playbookFilter}
            onChangeFilter={setPlaybookFilter}
            onOpenSwapSimulator={onOpenSwapSimulator ? () => onOpenSwapSimulator() : undefined}
            onOpenPlaybook={onOpenPlaybook}
          />
          {/* Collapsible Stage Stock Form */}
          {stageFormOpen && (
            <form
              onSubmit={(e) => void handleStageSubmit(e)}
              className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-2.5 relative"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                  <Plus className="w-3.5 h-3.5" />
                  <InfoTooltip term="antechamber_stages" showIcon>
                    Stage New Candidate &amp; Trade Plan
                  </InfoTooltip>
                </span>
                {queueTotal > 0 && (
                  <button
                    type="button"
                    onClick={() => setShowStageForm(false)}
                    className="p-1 rounded text-slate-500 hover:text-slate-200 hover:bg-slate-800"
                    title="Collapse Stage form"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>

              <div className="flex flex-wrap items-end gap-2 text-xs">
                <input
                  type="text"
                  required
                  value={symInput}
                  onChange={(e) => setSymInput(e.target.value.toUpperCase())}
                  placeholder="Ticker (AAPL)"
                  className="w-28 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 uppercase focus:outline-none focus:border-cyan-400"
                />
                <div
                  className="inline-flex items-center rounded-lg bg-slate-950 border border-slate-700 p-0.5"
                  role="group"
                  aria-label="Stage"
                >
                  {(
                    [
                      { id: "ready", label: "Ready" },
                      { id: "pullback", label: "Pullback" },
                      { id: "researching", label: "Research" },
                    ] as const
                  ).map((st) => (
                    <button
                      key={st.id}
                      type="button"
                      onClick={() => setStageInput(st.id)}
                      className={`px-2 py-1 rounded-md text-[11px] font-semibold transition ${
                        stageInput === st.id
                          ? stageBadgeCls(st.id)
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {st.label}
                    </button>
                  ))}
                </div>
                <div
                  className="inline-flex items-center rounded-lg bg-slate-950 border border-slate-700 p-0.5"
                  role="group"
                  aria-label="Sleeve"
                  title="Position sleeve carried into Portfolio on promote"
                >
                  {(["core", "swing", "turnaround"] as const).map((slKey) => (
                    <button
                      key={slKey}
                      type="button"
                      onClick={() => setSleeveInput(slKey)}
                      className={`px-2 py-1 rounded-md text-[11px] font-semibold transition ${
                        sleeveInput === slKey
                          ? "bg-cyan-500/25 text-cyan-200"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {slKey === "core" ? "Core" : slKey === "swing" ? "Swing" : "Turn"}
                    </button>
                  ))}
                </div>
                <input
                  type="number"
                  step="any"
                  min="0"
                  value={entryInput}
                  onChange={(e) => setEntryInput(e.target.value)}
                  placeholder="Entry $"
                  className="w-24 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                />
                <input
                  type="number"
                  step="any"
                  min="0"
                  value={stopInput}
                  onChange={(e) => setStopInput(e.target.value)}
                  placeholder="Stop $"
                  className="w-24 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                />
                <input
                  type="number"
                  step="any"
                  min="0"
                  value={targetInput}
                  onChange={(e) => setTargetInput(e.target.value)}
                  placeholder="Target $"
                  className="w-24 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                />
                <input
                  type="number"
                  step="any"
                  min="0"
                  value={plannedInput}
                  onChange={(e) => setPlannedInput(e.target.value)}
                  placeholder="Planned $"
                  className="w-24 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                />
                <input
                  type="text"
                  value={notesInput}
                  onChange={(e) => setNotesInput(e.target.value)}
                  placeholder="Entry trigger / thesis"
                  className="flex-1 min-w-[160px] px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                />
                <button
                  type="submit"
                  disabled={submitting || !symInput.trim()}
                  className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
                >
                  {submitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                  Stage Stock
                </button>
              </div>
            </form>
          )}

          {/* Slim 1-Line Cached AI Top Picks Strip */}
          {ranker && ranker.ranked_picks.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl bg-slate-900/70 border border-cyan-500/25 px-3 py-1.5 text-[11px]">
              <span className="inline-flex items-center gap-1 font-bold text-cyan-300 shrink-0">
                <Sparkles className="w-3 h-3" />
                AI Top Picks:
              </span>
              {ranker.ranked_picks.slice(0, 3).map((pick) => (
                <button
                  key={pick.symbol}
                  type="button"
                  onClick={() => onSelectStock(pick.symbol)}
                  title={pick.rationale}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-950/90 hover:bg-slate-800 border border-slate-800 text-slate-200 transition"
                >
                  <span className="text-slate-400 font-bold tabular-nums">#{pick.rank}</span>
                  <span className="font-bold text-cyan-300">{pick.symbol}</span>
                  <span className="text-slate-400">· {pick.action}</span>
                  {pick.suggested_allocation != null && pick.suggested_allocation > 0 && (
                    <span className="text-emerald-300 tabular-nums">
                      · ${(pick.suggested_allocation / 1000).toFixed(1)}k
                    </span>
                  )}
                </button>
              ))}
            </div>
          )}

          {/* Filters & Cash Budget Bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 bg-[#0d1424]/70 border border-slate-800 rounded-xl px-3 py-2 text-[11px]">
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  { id: "all", label: "All", count: queueTotal },
                  { id: "buy_zone", label: "Buy Zone", count: prebuy?.in_buy_zone_count ?? 0 },
                  { id: "near_zone", label: "Near", count: prebuy?.near_buy_zone_count ?? 0 },
                  { id: "ready", label: "Ready", count: prebuy?.ready_count ?? 0 },
                  { id: "pullback", label: "Pullback", count: prebuy?.pullback_count ?? 0 },
                  { id: "researching", label: "Research", count: prebuy?.researching_count ?? 0 },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setStageFilter(tab.id)}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold transition ${
                    stageFilter === tab.id
                      ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                      : `bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200${
                          tab.count === 0 ? " opacity-55" : ""
                        }`
                  }`}
                >
                  <span>{tab.label}</span>
                  <span className="px-1 rounded bg-slate-900/90 text-[10px] tabular-nums">{tab.count}</span>
                </button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {selectedCompare.length >= 2 && (
                <button
                  type="button"
                  onClick={() => onCompareSymbols(selectedCompare)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold transition"
                >
                  <GitCompare className="w-3 h-3" />
                  Compare ({selectedCompare.length})
                </button>
              )}

              {(prebuy?.earnings_warning_count ?? 0) > 0 && (
                <span
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-amber-500/15 border border-amber-500/35 font-semibold text-amber-300 tabular-nums"
                  title="Staged names reporting earnings within 7 days"
                >
                  <AlertTriangle className="w-3 h-3" />
                  {prebuy?.earnings_warning_count} Ern ≤7d
                </span>
              )}

              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filter ticker or notes..."
                  className="w-40 pl-8 pr-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                />
              </div>

              <span className="text-[10.5px] text-slate-400 tabular-nums px-0.5">
                {displayedItems.length !== queueTotal
                  ? `${displayedItems.length} / ${queueTotal}`
                  : `${queueTotal} shown`}
              </span>

              <div ref={sortRef} className="relative">
                <button
                  type="button"
                  onClick={() => setSortOpen((v) => !v)}
                  aria-expanded={sortOpen}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950 border text-[11px] font-semibold transition ${
                    sortOpen
                      ? "border-cyan-500/60 text-cyan-200"
                      : "border-slate-700 text-slate-200 hover:border-slate-600"
                  }`}
                >
                  <span className="text-slate-500 font-medium">Sort:</span>
                  <span>{SORT_OPTIONS.find((o) => o.id === sortBy)?.label ?? "Zone & Stage"}</span>
                  <ChevronDown
                    className={`w-3.5 h-3.5 text-slate-400 transition-transform ${
                      sortOpen ? "rotate-180" : ""
                    }`}
                  />
                </button>

                {sortOpen && (
                  <div className="absolute right-0 top-full mt-1.5 w-48 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl shadow-black/80 p-1 z-40">
                    {SORT_OPTIONS.map((opt) => {
                      const active = sortBy === opt.id;
                      return (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={() => {
                            setSortBy(opt.id);
                            setSortOpen(false);
                          }}
                          className={`w-full px-2.5 py-1.5 rounded-lg text-left text-xs flex items-center justify-between gap-2 transition ${
                            active
                              ? "bg-cyan-500/15 text-cyan-200 font-semibold"
                              : "text-slate-300 hover:bg-slate-800/80"
                          }`}
                        >
                          <span>{opt.label}</span>
                          {active && <Check className="w-3.5 h-3.5 text-cyan-400 shrink-0" />}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Compact 9-Column Queue Table (Click Row to Expand Actions & Full Plan) */}
          <div className="bg-slate-900/70 border border-slate-800 rounded-xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead>
                  <tr className="border-b border-slate-800 bg-slate-950/60 text-[10px] uppercase tracking-wider text-slate-400">
                    <th className="py-2 pl-2.5 pr-1 w-7 text-center">Cmp</th>
                    <th className="py-2 px-2.5">Candidate</th>
                    <th className="py-2 px-2.5 text-right">Price / Entry</th>
                    <th className="py-2 px-2.5 text-right">1W Trend</th>
                    <th className="py-2 px-2.5 text-right">Plan (SL / TP)</th>
                    <th className="py-2 px-2.5 text-right">Model PT</th>
                    <th className="py-2 px-2.5 text-right">Size</th>
                    <th className="py-2 px-2.5 text-right">Quant &amp; AI</th>
                    <th className="py-2 px-3 text-right">Readiness</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {displayedItems.length === 0 ? (
                    <tr>
                      <td colSpan={9} className="py-10 text-center text-xs text-slate-500">
                        {queueTotal > 0 ? (
                          <span>
                            No staged candidates match this filter.{" "}
                            <button
                              type="button"
                              onClick={() => {
                                setStageFilter("all");
                                setSearch("");
                              }}
                              className="text-cyan-300 font-semibold hover:underline"
                            >
                              Show all {queueTotal}
                            </button>
                          </span>
                        ) : (
                          'No staged candidates yet. Add a ticker above or click "+Pre-Buy" anywhere in Alpha.'
                        )}
                      </td>
                    </tr>
                  ) : (
                    displayedItems.map((it) => {
                      const isEditing = editingSym === it.symbol;
                      const isExpanded = expandedSym === it.symbol || isEditing;
                      const checked = selectedCompare.includes(it.symbol);
                      const knifeShort = shortKnifeLabel(it.knife_status);
                      const rankPick = rankerPickMap.get(it.symbol);
                      const hasEarn = it.earnings_days != null && it.earnings_days >= 0 && it.earnings_days <= 90;

                      const readinessBadge = it.in_buy_zone
                        ? { label: "BUY ZONE", cls: "bg-emerald-500/20 border-emerald-400/50 text-emerald-200" }
                        : it.ext_in_buy_zone
                        ? {
                            label: it.ext_session === "pre" ? "PRE ZONE" : "POST ZONE",
                            cls: "bg-amber-500/20 border-amber-400/50 text-amber-200",
                          }
                        : it.near_buy_zone
                        ? { label: "NEAR ENTRY", cls: "bg-cyan-500/20 border-cyan-400/45 text-cyan-200" }
                        : it.ext_near_buy_zone
                        ? {
                            label: it.ext_session === "pre" ? "PRE NEAR" : "POST NEAR",
                            cls: "bg-amber-500/15 border-amber-400/35 text-amber-200",
                          }
                        : { label: shortStageLabel(it.stage), cls: stageBadgeCls(it.stage) };

                      return (
                        <React.Fragment key={it.symbol}>
                          <tr
                            onClick={() => {
                              if (isEditing) return;
                              setExpandedSym((prev) => (prev === it.symbol ? null : it.symbol));
                            }}
                            className={`cursor-pointer transition ${
                              isExpanded
                                ? "bg-slate-800/50 border-l-2 border-l-cyan-400"
                                : it.in_buy_zone
                                ? "bg-emerald-500/[0.06] hover:bg-emerald-500/10"
                                : "hover:bg-slate-800/40"
                            }`}
                          >
                            {/* 1. Compare checkbox */}
                            <td
                              className="py-1.5 pl-2.5 pr-1 text-center"
                              onClick={(e) => {
                                e.stopPropagation();
                                toggleCompareSym(it.symbol);
                              }}
                            >
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() => {}}
                                className="accent-cyan-400 cursor-pointer"
                                title="Select 2-4 stocks to compare"
                              />
                            </td>

                            {/* 2. Candidate */}
                            <td className="py-1.5 px-2.5">
                              <div className="flex items-center gap-1 whitespace-nowrap">
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    onSelectStock(it.symbol);
                                  }}
                                  className="font-bold text-cyan-300 hover:text-cyan-200 transition text-left"
                                >
                                  {it.symbol}
                                </button>
                                {it.in_portfolio && (
                                  <span className="px-1 py-0.5 rounded bg-slate-800 border border-slate-700 text-[8.5px] font-semibold text-slate-300">
                                    OWNED
                                  </span>
                                )}
                                {it.macro_sector_stance === "tailwind" && (
                                  <span
                                    title={`Sector tailwind in current ${prebuy?.macro_quadrant || "Macro"} quadrant`}
                                    className="px-1 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-[8.5px] font-semibold text-emerald-300"
                                  >
                                    TW
                                  </span>
                                )}
                                {it.macro_sector_stance === "headwind" && (
                                  <span
                                    title={`Sector headwind in current ${prebuy?.macro_quadrant || "Macro"} quadrant`}
                                    className="px-1 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[8.5px] font-semibold text-amber-300"
                                  >
                                    HW
                                  </span>
                                )}
                                {(it.no_fly_matches?.length ?? 0) > 0 && (
                                  <span
                                    title={`Playbook No-Fly Exclusion: ${(it.no_fly_matches ?? []).join(", ")}`}
                                    className="px-1 py-0.5 rounded bg-rose-500/20 border border-rose-500/45 text-[8.5px] font-bold text-rose-200"
                                  >
                                    NO-FLY
                                  </span>
                                )}
                                {hasEarn && (
                                  <span
                                    title={`Earnings in ${it.earnings_days} days`}
                                    className={`px-1 py-0.5 rounded border text-[8.5px] font-semibold tabular-nums ${
                                      it.earnings_soon
                                        ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                                        : "bg-slate-800 border-slate-700 text-slate-400"
                                    }`}
                                  >
                                    E {it.earnings_days}d
                                  </span>
                                )}
                                {(() => {
                                  const lu = lockupMap[it.symbol.toUpperCase()];
                                  if (!lu || lu.days_left < 0 || lu.days_left > 45) return null;
                                  const urgent = lu.days_left <= 7;
                                  return (
                                    <span
                                      title={`IPO lockup expires ${lu.lockup_date || ""} (${lu.days_left}d)${lu.shares_unlocking ? ` · ${lu.shares_unlocking} shares` : ""}${lu.unlock_value ? ` (${lu.unlock_value})` : ""}`}
                                      className={`px-1 py-0.5 rounded border text-[8.5px] font-semibold tabular-nums whitespace-nowrap ${
                                        urgent
                                          ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
                                          : "bg-amber-500/20 border-amber-500/45 text-amber-200"
                                      }`}
                                    >
                                      L {lu.days_left}d
                                    </span>
                                  );
                                })()}
                                {(() => {
                                  const qb = quiverBadges[it.symbol.toUpperCase()];
                                  if (!qb) return null;
                                  const hasCong = qb.congress_buys > 0 || qb.congress_sells > 0;
                                  const opt = qb.options_sentiment;
                                  if (!hasCong && opt !== "Bullish" && opt !== "Bearish") return null;
                                  return (
                                    <>
                                      {hasCong && (
                                        <span
                                          title={qb.tooltip}
                                          className="px-1 py-0.5 rounded border border-amber-500/40 bg-amber-500/15 text-[8.5px] font-semibold text-amber-200 whitespace-nowrap"
                                        >
                                          🏛 {qb.congress_buys}B/{qb.congress_sells}S
                                        </span>
                                      )}
                                      {(opt === "Bullish" || opt === "Bearish") && (
                                        <span
                                          title={qb.tooltip}
                                          className={`px-1 py-0.5 rounded border text-[8.5px] font-semibold whitespace-nowrap ${
                                            opt === "Bullish"
                                              ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
                                              : "border-rose-500/40 bg-rose-500/15 text-rose-200"
                                          }`}
                                        >
                                          {opt === "Bullish" ? "13F C" : "13F P"}
                                        </span>
                                      )}
                                    </>
                                  );
                                })()}
                                {it.is_stale && (
                                  <span
                                    title={it.stale_reason || `Staged ${it.days_staged ?? 0}d`}
                                    className="px-1 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[8.5px] font-semibold text-amber-300"
                                  >
                                    Stale {it.days_staged}d
                                  </span>
                                )}
                                {it.notes && (
                                  <span
                                    title={it.notes}
                                    className="w-1.5 h-1.5 rounded-full bg-cyan-400/80 shrink-0"
                                  />
                                )}
                              </div>
                              <div className="text-[10px] text-slate-400 flex items-center gap-1 leading-tight mt-0.5">
                                <span className="truncate max-w-[125px] text-slate-500">
                                  {it.name || it.symbol}
                                </span>
                                {(it.tranches_filled ?? 0) > 0 && (
                                  <>
                                    <span>·</span>
                                    <span className="text-indigo-300 whitespace-nowrap">
                                      T#{it.tranches_filled}
                                    </span>
                                  </>
                                )}
                              </div>
                            </td>

                            {/* 3. Price / Entry */}
                            <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                              <div
                                className="flex items-baseline justify-end gap-1.5 whitespace-nowrap"
                                title={[
                                  it.change != null || it.change_pct != null
                                    ? `Today: ${
                                        it.change != null
                                          ? `${it.change >= 0 ? "+" : "-"}${fmtPrice(Math.abs(it.change))}`
                                          : ""
                                      }${
                                        it.change_pct != null
                                          ? `${it.change != null ? " " : ""}(${fmtPct(it.change_pct, true)})`
                                          : ""
                                      }`
                                    : null,
                                  it.ext_session && it.ext_price != null
                                    ? `${it.ext_session.toUpperCase()} ${fmtPrice(it.ext_price)}${
                                        it.ext_change_pct != null ? ` (${fmtPct(it.ext_change_pct, true)})` : ""
                                      }`
                                    : null,
                                ]
                                  .filter(Boolean)
                                  .join(" · ") || undefined}
                              >
                                <span className="font-semibold text-slate-100">{fmtPrice(it.price)}</span>
                                {it.change_pct != null && (
                                  <span
                                    className={`text-[10px] font-medium ${
                                      it.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                                    }`}
                                  >
                                    {fmtPct(it.change_pct, true)}
                                  </span>
                                )}
                              </div>
                              {it.target_entry ? (
                                (() => {
                                  const d = it.pct_to_entry;
                                  const labelCls =
                                    d == null
                                      ? "text-slate-400"
                                      : d <= 0
                                      ? "text-emerald-300"
                                      : d <= 3
                                      ? "text-cyan-300"
                                      : d <= 10
                                      ? "text-amber-300 font-medium"
                                      : d <= 15
                                      ? "text-slate-300"
                                      : "text-slate-500";
                                  const pctCls =
                                    d == null
                                      ? ""
                                      : d <= 0
                                      ? "ml-1 px-1 rounded bg-emerald-500/20 border border-emerald-500/45 text-emerald-200 font-bold"
                                      : d <= 3
                                      ? "ml-1 px-1 rounded bg-cyan-500/20 border border-cyan-500/45 text-cyan-200 font-bold"
                                      : "ml-1";
                                  return (
                                    <div className={`text-[10px] whitespace-nowrap ${labelCls}`}>
                                      Ent {fmtPrice(it.target_entry)}
                                      {d != null && (
                                        <span className={pctCls}>
                                          {d > 0 ? `+${d}%` : `${d}%`}
                                        </span>
                                      )}
                                    </div>
                                  );
                                })()
                              ) : it.ext_session && it.ext_price != null ? (
                                <div
                                  className={`text-[10px] whitespace-nowrap ${
                                    (it.ext_change_pct ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"
                                  }`}
                                >
                                  {it.ext_session.toUpperCase()} {fmtPrice(it.ext_price)}
                                </div>
                              ) : (
                                <div className="text-[10px] text-slate-600">No entry</div>
                              )}
                            </td>

                            {/* 4. 1W Trend */}
                            <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight whitespace-nowrap">
                              <div className="flex flex-col items-end gap-0.5">
                                <PriceSparkline1W
                                  points={it.sparkline_1w}
                                  changePct={it.change_1w_pct}
                                  targetEntry={it.target_entry}
                                />
                                {it.change_1w_pct != null ? (
                                  <span
                                    className={`text-[10px] font-medium ${
                                      it.change_1w_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                                    }`}
                                  >
                                    {fmtPct(it.change_1w_pct, true)}
                                  </span>
                                ) : (
                                  <span className="text-[10px] text-slate-600">—</span>
                                )}
                              </div>
                            </td>

                            {/* 5. Plan (SL / TP / R:R) */}
                            <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                              <div className="text-[11px] text-slate-300 whitespace-nowrap">
                                {it.stop_loss ? fmtPrice(it.stop_loss) : "—"} /{" "}
                                {it.price_target ? fmtPrice(it.price_target) : "—"}
                              </div>
                              {(() => {
                                const rr = formatRiskReward(it.reward_risk);
                                return (
                                  <div
                                    title={rr.title}
                                    className={`text-[10px] font-bold ${
                                      (it.reward_risk ?? 0) >= 1.5 ? "text-cyan-300" : "text-slate-400"
                                    }`}
                                  >
                                    {rr.text}
                                  </div>
                                );
                              })()}
                            </td>

                            {/* 5. Model PT */}
                            <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                              {it.model_base_target != null ? (
                                (() => {
                                  const asym = formatRiskReward(it.model_asymmetry_rr);
                                  const inner = (
                                    <>
                                      <div className="flex items-center gap-1 whitespace-nowrap">
                                        {it.model_pt_is_custom && (
                                          <span
                                            className="px-1 py-0.5 rounded text-[9px] font-semibold bg-indigo-500/20 border border-indigo-500/40 text-indigo-300"
                                            title="Custom published PT"
                                          >
                                            Custom
                                          </span>
                                        )}
                                        <span className="font-semibold text-slate-100 group-hover:text-cyan-300 transition">
                                          {fmtPrice(it.model_base_target)}
                                        </span>
                                        {it.model_upside_pct != null && (
                                          <span
                                            className={`text-[10px] font-semibold ${
                                              it.model_upside_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                                            }`}
                                          >
                                            {fmtPct(it.model_upside_pct, true)}
                                          </span>
                                        )}
                                      </div>
                                      <div className="flex items-center gap-1 whitespace-nowrap">
                                        <span
                                          className={`px-1 py-0.5 rounded text-[9px] font-semibold border ${
                                            it.cycle_risk_level === "Low"
                                              ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                              : it.cycle_risk_level === "Moderate"
                                              ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                                              : it.cycle_risk_level === "Elevated"
                                              ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                                              : it.cycle_risk_level
                                              ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                              : "bg-slate-800 border-slate-700 text-slate-400"
                                          }`}
                                        >
                                          {shortCycleLabel(it.cycle_risk_level)}
                                        </span>
                                        {it.model_asymmetry_rr != null && it.model_asymmetry_rr > 0 && (
                                          <span
                                            title={asym.title}
                                            className="text-[9.5px] text-indigo-300 font-semibold"
                                          >
                                            {asym.text}
                                          </span>
                                        )}
                                        {it.meets_buy_hurdle != null && (
                                          <span
                                            title={it.hurdle_note ?? undefined}
                                            className={`px-1 py-0.5 rounded border text-[8.5px] font-semibold ${
                                              it.meets_buy_hurdle
                                                ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                                : "bg-amber-500/15 border-amber-500/35 text-amber-300"
                                            }`}
                                          >
                                            {it.meets_buy_hurdle ? "Hurdle ✓" : "Below"}
                                          </span>
                                        )}
                                      </div>
                                    </>
                                  );
                                  return onOpenPtBuilder ? (
                                    <button
                                      type="button"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        onOpenPtBuilder(it.symbol);
                                      }}
                                      className="group inline-flex flex-col items-end gap-0.5 text-right cursor-pointer"
                                      title={`Open in Target Lock${it.model_pt_summary ? ` · ${it.model_pt_summary}` : ""}`}
                                    >
                                      {inner}
                                    </button>
                                  ) : (
                                    <div
                                      className="group inline-flex flex-col items-end gap-0.5"
                                      title={it.model_pt_summary ?? undefined}
                                    >
                                      {inner}
                                    </div>
                                  );
                                })()
                              ) : (
                                <span className="text-slate-600">—</span>
                              )}
                            </td>

                            {/* 6. Planned Size */}
                            <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                              {it.planned_amount ? (
                                <>
                                  <div className="font-semibold text-slate-100 whitespace-nowrap">
                                    ${it.planned_amount.toLocaleString("en-US", { maximumFractionDigits: 0 })}
                                  </div>
                                  <div className="text-[10px] text-slate-400 whitespace-nowrap">
                                    {it.est_shares ? `~${it.est_shares.toFixed(1)} sh` : "—"}
                                  </div>
                                </>
                              ) : (
                                <span className="text-slate-600">—</span>
                              )}
                            </td>

                            {/* 7. Quant & AI */}
                            <td className="py-1.5 px-2.5 text-right tabular-nums leading-tight">
                              <div className="inline-flex flex-col items-end gap-0.5">
                                <div className="flex items-center gap-1 whitespace-nowrap">
                                  <span className={`font-bold ${scoreTextColor(it.composite_score)}`}>
                                    {it.composite_score != null ? it.composite_score.toFixed(0) : "—"}
                                  </span>
                                  {it.signal_tier && (
                                    <span
                                      title={it.signal_tier}
                                      className={`px-1 py-0.5 rounded border text-[9px] font-semibold ${tierStyle(
                                        it.signal_tier
                                      )}`}
                                    >
                                      {shortTierLabel(it.signal_tier)}
                                    </span>
                                  )}
                                  {it.ai_verdict && (
                                    <AiRatingBadge
                                      compact
                                      verdict={it.ai_verdict}
                                      conviction={it.ai_conviction}
                                      generatedAt={it.ai_memo_at}
                                    />
                                  )}
                                </div>
                                <div className="flex items-center gap-1.5 text-[10px]">
                                  <span className="text-slate-400">
                                    RSI {it.rsi_14 != null ? it.rsi_14.toFixed(0) : "—"}
                                  </span>
                                  {knifeShort && (
                                    <span
                                      title={it.recommended_tranche_label || it.knife_label || ""}
                                      className={`font-semibold ${
                                        it.knife_status === "falling_knife"
                                          ? "text-rose-300"
                                          : it.knife_status === "stabilized"
                                          ? "text-emerald-300"
                                          : "text-amber-300"
                                      }`}
                                    >
                                      {knifeShort}
                                    </span>
                                  )}
                                </div>
                              </div>
                            </td>

                            {/* 8. Readiness & Expand Chevron */}
                            <td className="py-1.5 px-3 text-right leading-tight">
                              <div className="inline-flex flex-col items-end gap-0.5">
                                <div className="inline-flex items-center gap-1">
                                  {rankPick && (
                                    <span
                                      title={`AI Ranker #${rankPick.rank}: ${rankPick.action}`}
                                      className="px-1 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9px] font-bold text-cyan-200 tabular-nums"
                                    >
                                      #{rankPick.rank}
                                    </span>
                                  )}
                                  <span
                                    className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold whitespace-nowrap ${readinessBadge.cls}`}
                                  >
                                    {readinessBadge.label}
                                  </span>
                                  {isExpanded ? (
                                    <ChevronUp className="w-3.5 h-3.5 text-cyan-300 shrink-0" />
                                  ) : (
                                    <ChevronDown className="w-3.5 h-3.5 text-slate-500 shrink-0" />
                                  )}
                                </div>
                                <div className="text-[9.5px] text-slate-400 truncate max-w-[130px]">
                                  {rankPick
                                    ? rankPick.action
                                    : it.recommended_tranche_label || shortStageLabel(it.stage)}
                                </div>
                              </div>
                            </td>
                          </tr>

                          {/* Expanded Inline Action & Plan Drawer */}
                          {isExpanded && (
                            <tr className="bg-slate-950/85 border-l-2 border-l-cyan-400">
                              <td colSpan={9} className="px-4 py-2.5 space-y-2">
                                {!isEditing ? (
                                  <div
                                    className="flex flex-wrap items-center justify-between gap-3 text-[11px]"
                                    onClick={(e) => e.stopPropagation()}
                                  >
                                    {/* Left Actions */}
                                    <div className="flex flex-wrap items-center gap-1.5">
                                      <button
                                        type="button"
                                        onClick={() => setPromoteItem(it)}
                                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/35 border border-emerald-500/45 text-emerald-200 font-semibold"
                                      >
                                        <ArrowRightCircle className="w-3.5 h-3.5" />
                                        Promote to Portfolio
                                      </button>

                                      {onOpenSwapSimulator && (
                                        <button
                                          type="button"
                                          onClick={() =>
                                            onOpenSwapSimulator({
                                              buySymbol: it.symbol,
                                              plannedAmount: it.planned_amount ?? undefined,
                                              sleeve: it.sleeve,
                                            })
                                          }
                                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/40 text-indigo-200 font-semibold"
                                          title={`Simulate one-in/one-out swap or trim to fund ${it.symbol}`}
                                        >
                                          <ArrowLeftRight className="w-3.5 h-3.5" />
                                          Swap Sim
                                        </button>
                                      )}
                                      {onOpenPtBuilder && (
                                        <button
                                          type="button"
                                          onClick={() => onOpenPtBuilder(it.symbol)}
                                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold"
                                          title={`Open ${it.symbol} in Target Lock to inspect or override Model PT`}
                                        >
                                          <Target className="w-3.5 h-3.5" />
                                          Target Lock
                                        </button>
                                      )}

                                      <div className="inline-flex items-center rounded-lg bg-slate-900 border border-slate-800 p-0.5">
                                        {(
                                          [
                                            { id: "ready", label: "Ready" },
                                            { id: "pullback", label: "Pullback" },
                                            { id: "researching", label: "Research" },
                                          ] as const
                                        ).map((st) => (
                                          <button
                                            key={st.id}
                                            type="button"
                                            onClick={() => void handleQuickStageChange(it.symbol, st.id)}
                                            className={`px-2 py-0.5 rounded-md text-[10px] font-semibold transition ${
                                              it.stage === st.id
                                                ? stageBadgeCls(st.id)
                                                : "text-slate-400 hover:text-slate-200"
                                            }`}
                                          >
                                            {st.label}
                                          </button>
                                        ))}
                                      </div>

                                      <button
                                        type="button"
                                        onClick={() => openEditor(it)}
                                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium"
                                      >
                                        <Pencil className="w-3 h-3 text-cyan-300" />
                                        Edit Plan
                                      </button>

                                      <button
                                        type="button"
                                        disabled={autoPlanning}
                                        onClick={() => void handleAutoPlanAll(it.symbol, true)}
                                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-emerald-200 font-medium disabled:opacity-50"
                                      >
                                        <Sparkles className="w-3 h-3" />
                                        Auto-Plan Row
                                      </button>

                                      <button
                                        type="button"
                                        onClick={() => void handleRemove(it.symbol)}
                                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-rose-500/15 border border-slate-800 hover:border-rose-500/40 text-slate-400 hover:text-rose-300"
                                      >
                                        <Trash2 className="w-3 h-3" />
                                        Remove
                                      </button>
                                    </div>

                                    {/* Right Detail Chips */}
                                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] text-slate-400">
                                      {it.notes && (
                                        <span className="text-slate-200" title={it.notes}>
                                          Notes: {it.notes}
                                        </span>
                                      )}
                                      {it.model_pt_summary && !it.notes?.includes("Model PT (") && (
                                        <span className="text-slate-300">{it.model_pt_summary}</span>
                                      )}
                                      {it.earnings_soon && (
                                        <span className="text-amber-300 font-semibold">
                                          Earnings in {it.earnings_days}d
                                        </span>
                                      )}
                                      {rankPick && (
                                        <span className="text-cyan-200">
                                          AI #{rankPick.rank} ({rankPick.action}): {rankPick.rationale}
                                          {rankPick.suggested_allocation != null &&
                                            rankPick.suggested_allocation > 0 && (
                                              <button
                                                type="button"
                                                onClick={() =>
                                                  void handleApplySuggestedSize(
                                                    it.symbol,
                                                    rankPick.suggested_allocation!
                                                  )
                                                }
                                                className="ml-2 px-1.5 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/30 border border-emerald-500/35 text-[9.5px] font-semibold text-emerald-200"
                                              >
                                                Apply $
                                                {rankPick.suggested_allocation.toLocaleString("en-US", {
                                                  maximumFractionDigits: 0,
                                                })}
                                              </button>
                                            )}
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                ) : (
                                  <div
                                    className="space-y-2.5"
                                    onClick={(e) => e.stopPropagation()}
                                  >
                                    <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                                      <span className="text-slate-500 uppercase tracking-wider mr-1">Anchors:</span>
                                      {it.price != null && it.price > 0 && (
                                        <button
                                          type="button"
                                          onClick={() => setEditEntry(String(Number(it.price!.toFixed(2))))}
                                          className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
                                        >
                                          Live {fmtPrice(it.price)}
                                        </button>
                                      )}
                                      {it.sma_50 != null && it.sma_50 > 0 && (
                                        <button
                                          type="button"
                                          onClick={() => setEditEntry(String(Number(it.sma_50!.toFixed(2))))}
                                          className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300"
                                        >
                                          SMA-50 {fmtPrice(it.sma_50)}
                                        </button>
                                      )}
                                      {it.sma_200 != null && it.sma_200 > 0 && (
                                        <button
                                          type="button"
                                          onClick={() => setEditEntry(String(Number(it.sma_200!.toFixed(2))))}
                                          className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-emerald-300"
                                        >
                                          SMA-200 {fmtPrice(it.sma_200)}
                                        </button>
                                      )}
                                      {it.model_bear_target != null && it.model_bear_target > 0 && (
                                        <button
                                          type="button"
                                          onClick={() =>
                                            setEditEntry(String(Number(it.model_bear_target!.toFixed(2))))
                                          }
                                          className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-amber-300"
                                        >
                                          Model Bear {fmtPrice(it.model_bear_target)}
                                        </button>
                                      )}
                                      {it.model_base_target != null && it.model_base_target > 0 && (
                                        <button
                                          type="button"
                                          onClick={() =>
                                            setEditTarget(String(Number(it.model_base_target!.toFixed(2))))
                                          }
                                          className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-indigo-300"
                                        >
                                          Target: Model Base {fmtPrice(it.model_base_target)}
                                        </button>
                                      )}
                                      <span className="text-slate-600 mx-1">|</span>
                                      {[10000, 15000].map((usd) => (
                                        <button
                                          key={usd}
                                          type="button"
                                          onClick={() => setEditPlanned(String(usd))}
                                          className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
                                        >
                                          ${usd / 1000}k
                                        </button>
                                      ))}
                                      <button
                                        type="button"
                                        disabled={autoPlanning}
                                        onClick={() => void handleAutoPlanAll(it.symbol, true)}
                                        className="px-2 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 font-semibold"
                                      >
                                        Auto-Plan Row
                                      </button>
                                    </div>
                                    <div className="flex flex-wrap items-end gap-2.5 text-xs">
                                      <label className="space-y-1">
                                        <span className="text-[10px] text-slate-400 block">Target Entry ($)</span>
                                        <input
                                          type="number"
                                          step="any"
                                          min="0"
                                          value={editEntry}
                                          onChange={(e) => setEditEntry(e.target.value)}
                                          className="w-24 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                        />
                                      </label>
                                      <label className="space-y-1">
                                        <span className="text-[10px] text-slate-400 block">Stop Loss ($)</span>
                                        <input
                                          type="number"
                                          step="any"
                                          min="0"
                                          value={editStop}
                                          onChange={(e) => setEditStop(e.target.value)}
                                          className="w-24 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                        />
                                      </label>
                                      <label className="space-y-1">
                                        <span className="text-[10px] text-slate-400 block">Price Target ($)</span>
                                        <input
                                          type="number"
                                          step="any"
                                          min="0"
                                          value={editTarget}
                                          onChange={(e) => setEditTarget(e.target.value)}
                                          className="w-24 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                        />
                                      </label>
                                      <label className="space-y-1">
                                        <span className="text-[10px] text-slate-400 block">Planned ($)</span>
                                        <input
                                          type="number"
                                          step="any"
                                          min="0"
                                          value={editPlanned}
                                          onChange={(e) => setEditPlanned(e.target.value)}
                                          className="w-28 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                        />
                                      </label>
                                      <label className="flex-1 min-w-[180px] space-y-1">
                                        <span className="text-[10px] text-slate-400 block">Thesis / Notes</span>
                                        <input
                                          type="text"
                                          value={editNotes}
                                          onChange={(e) => setEditNotes(e.target.value)}
                                          className="w-full px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                                        />
                                      </label>
                                      <button
                                        type="button"
                                        disabled={savingEdit}
                                        onClick={() => void handleSaveEdit(it.symbol)}
                                        className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
                                      >
                                        {savingEdit ? (
                                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                        ) : (
                                          <Save className="w-3.5 h-3.5" />
                                        )}
                                        Save Plan
                                      </button>
                                      <button
                                        type="button"
                                        onClick={() => setEditingSym(null)}
                                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                                      >
                                        <X className="w-3.5 h-3.5" />
                                        Cancel
                                      </button>
                                    </div>
                                  </div>
                                )}
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: AI Pre-Buy Ranker */}
      {activeTab === "ranker" && (
        <div className="bg-slate-900/70 border border-cyan-500/30 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-start gap-2 min-w-0">
              <Sparkles className="w-4 h-4 text-cyan-400 mt-0.5 shrink-0" />
              <div className="space-y-1 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-sm font-bold text-slate-100">AI Pre-Buy Ranker</h2>
                  {ranker && <RankerFreshnessBadges ranker={ranker} />}
                </div>
                <p className="text-[11px] text-slate-400">
                  Always ranks Antechamber ideas + current Portfolio holdings by opportunity cost, weight, cash, R:R, and Desk Brief posture
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => setRankerLocalOnly((v) => !v)}
                disabled={rankerLoading}
                title={
                  rankerLocalOnly
                    ? "Using Local Gemma 4 GPU — click to switch back to Gemini Cloud"
                    : "Using Gemini Cloud (default) — click to use Local Gemma 4 GPU"
                }
                className={`inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border text-[11px] font-medium transition disabled:opacity-50 ${
                  rankerLocalOnly
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/25"
                    : "bg-slate-900 border-slate-700/80 text-slate-300 hover:bg-slate-800"
                }`}
              >
                {rankerLocalOnly ? <Cpu className="w-3 h-3" /> : <Cloud className="w-3 h-3 text-cyan-400" />}
                <span>{rankerLocalOnly ? "Local" : "Cloud"}</span>
              </button>
              <button
                type="button"
                disabled={rankerLoading || !canRunRanker}
                onClick={() => void handleRunRanker(Boolean(ranker), rankerLocalOnly)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition"
              >
                {rankerLoading ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="w-3.5 h-3.5" />
                )}
                {rankerLoading ? "Ranking..." : ranker ? "Refresh Rank" : "Run Ranker"}
              </button>
            </div>
          </div>

          {rankerError && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {rankerError}
            </div>
          )}

          {ranker ? (
            <div className="space-y-3">
              <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-1.5">
                <div className="text-xs font-bold text-cyan-200">{ranker.headline}</div>
                <p className="text-xs text-slate-300 leading-relaxed">{ranker.summary}</p>
                {ranker.cash_plan && (
                  <div className="text-[11px] text-emerald-300 pt-1">
                    <strong>Cash Deployment:</strong> {ranker.cash_plan}
                  </div>
                )}
              </div>

              {ranker.ranked_picks.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {ranker.ranked_picks.map((pick) => {
                    const isInPrebuy = prebuy ? prebuySymSet.has(pick.symbol) : (pick.in_prebuy ?? true);
                    const isInPortfolio = pick.in_portfolio ?? Boolean(ownedMap[pick.symbol]);
                    const heldWeight = pick.current_weight_pct ?? ownedMap[pick.symbol]?.weight_pct ?? null;
                    return (
                      <div
                        key={pick.symbol}
                        onClick={() => onSelectStock(pick.symbol)}
                        className="rounded-lg bg-slate-950/80 border border-slate-800 hover:border-cyan-500/45 p-3 space-y-1.5 cursor-pointer transition"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-bold text-slate-300 tabular-nums">
                              #{pick.rank}
                            </span>
                            <span className="text-xs font-bold text-cyan-300">{pick.symbol}</span>
                            {isInPortfolio && (
                              <span className="px-1.5 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/40 text-[10px] font-semibold text-indigo-200 tabular-nums">
                                {heldWeight !== null && heldWeight !== undefined
                                  ? `HELD · ${heldWeight.toFixed(1)}%`
                                  : "HELD"}
                              </span>
                            )}
                          </div>
                          <span
                            className={`px-2 py-0.5 rounded border text-[10px] font-bold shrink-0 ${rankerActionBadgeCls(
                              pick.action
                            )}`}
                          >
                            {pick.action}
                          </span>
                        </div>

                        <RankerDeltaBadges pick={pick} />

                        {pick.suggested_allocation !== null && pick.suggested_allocation !== undefined && (
                          <div className="flex items-center justify-between gap-2 text-[11px] text-slate-300 tabular-nums">
                            <span>
                              Suggested Size:{" "}
                              <strong className="text-emerald-300">
                                ${pick.suggested_allocation.toLocaleString("en-US", { maximumFractionDigits: 0 })}
                              </strong>
                            </span>
                            {isInPrebuy ? (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void handleApplySuggestedSize(pick.symbol, pick.suggested_allocation!);
                                }}
                                className="px-2 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/30 border border-emerald-500/35 text-[10px] font-semibold text-emerald-200"
                              >
                                Apply Size
                              </button>
                            ) : pick.suggested_allocation > 0 ? (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void handleStageAddFromRanker(pick.symbol, pick.suggested_allocation!);
                                }}
                                className="px-2 py-0.5 rounded bg-indigo-500/15 hover:bg-indigo-500/30 border border-indigo-500/40 text-[10px] font-semibold text-indigo-200"
                              >
                                Stage Add
                              </button>
                            ) : null}
                          </div>
                        )}

                        <p className="text-[11px] text-slate-400 leading-snug">{pick.rationale}</p>

                        {pick.risk_flag && (
                          <div className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] text-amber-200">
                            <AlertTriangle className="w-2.5 h-2.5 shrink-0" />
                            {pick.risk_flag}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {ranker.portfolio_fit_notes.length > 0 && (
                <div className="flex flex-wrap gap-2 text-[11px] text-slate-300">
                  {ranker.portfolio_fit_notes.map((note, idx) => (
                    <div
                      key={idx}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950/70 border border-slate-800"
                    >
                      <CheckCircle2 className="w-3 h-3 text-cyan-400 shrink-0" />
                      <span>{note}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="text-xs text-slate-500">
              Stage Antechamber candidates or hold positions in your Portfolio and click &ldquo;Run Ranker&rdquo; to prioritize new buys alongside portfolio add-ons.
            </div>
          )}
        </div>
      )}

      {/* TAB 3: Unstaged Bargain Radar */}
      {activeTab === "discovery" && (
        <BargainRadarPanel
          bargains={tacticalSignals?.bargains ?? []}
          summary={tacticalSignals?.summary}
          prebuyMap={effectivePrebuyMap}
          onSelectStock={onSelectStock}
          onStagePreBuy={onStagePreBuy}
          onStageAndAutoPlan={onStageAndAutoPlan ?? ((sym) => handleStageDiscovery(sym))}
          defaultFilter="unstaged"
          initialVisibleCount={15}
        />
      )}

      {/* TAB 4: Execution Scorecard & AI Signal Backtester */}
      {activeTab === "scorecard" && (
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800/80">
            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setScorecardView("execution")}
                className={`px-3 py-1 rounded-md font-semibold transition ${
                  scorecardView === "execution"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Execution Scorecard
              </button>
              <button
                type="button"
                onClick={() => setScorecardView("signals")}
                className={`px-3 py-1 rounded-md font-semibold transition ${
                  scorecardView === "signals"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                AI Signal Backtester
              </button>
            </div>
            {scorecardView === "execution" && (
              <button
                type="button"
                onClick={() => void handleRefreshScorecard()}
                disabled={scorecardLoading}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[11px] font-semibold disabled:opacity-50"
              >
                <RefreshCw className={`w-3 h-3 ${scorecardLoading ? "animate-spin" : ""}`} />
                Refresh
              </button>
            )}
          </div>

          {scorecardView === "signals" ? (
            <SignalBacktestPanel onSelectStock={onSelectStock} />
          ) : (
            <div className="space-y-3">
              <div>
                <h2 className="text-sm font-bold text-slate-100">
                  <InfoTooltip term="prebuy_promotion_stats" showIcon>
                    <span>Pre-Buy Execution Scorecard</span>
                  </InfoTooltip>
                </h2>
                <p className="text-[11px] text-slate-400">
                  Tracks entry slippage vs staged target and post-promotion return across every promoted tranche
                </p>
              </div>
          {scorecard && scorecard.total_promotions > 0 ? (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs tabular-nums">
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Promotions</div>
                  <div className="text-base font-bold text-slate-100">{scorecard.total_promotions}</div>
                </div>
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Win Rate</div>
                  <div className="text-base font-bold text-emerald-300">
                    {scorecard.win_rate_pct != null ? `${scorecard.win_rate_pct.toFixed(1)}%` : "—"}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Avg Return Since Promote</div>
                  <div
                    className={`text-base font-bold ${
                      (scorecard.avg_return_pct ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"
                    }`}
                  >
                    {scorecard.avg_return_pct != null
                      ? `${scorecard.avg_return_pct >= 0 ? "+" : ""}${scorecard.avg_return_pct.toFixed(2)}%`
                      : "—"}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5">
                  <div className="text-[10px] text-slate-500 uppercase">Avg Entry Slippage</div>
                  <div className="text-base font-bold text-cyan-300">
                    {scorecard.avg_slippage_pct != null
                      ? `${scorecard.avg_slippage_pct >= 0 ? "+" : ""}${scorecard.avg_slippage_pct.toFixed(2)}%`
                      : "—"}
                  </div>
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-[11px] text-left">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-500 uppercase">
                      <th className="py-1.5 pr-3">Ticker</th>
                      <th className="py-1.5 px-2">Tranche</th>
                      <th className="py-1.5 px-2 text-right">Staged Entry</th>
                      <th className="py-1.5 px-2 text-right">Fill</th>
                      <th className="py-1.5 px-2 text-right">Live</th>
                      <th className="py-1.5 px-2 text-right">Slippage</th>
                      <th className="py-1.5 pl-2 text-right">Return</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60 tabular-nums">
                    {scorecard.outcomes.slice(0, 8).map((o, idx) => (
                      <tr key={`${o.symbol}-${idx}`}>
                        <td className="py-1.5 pr-3 font-bold text-cyan-300">{o.symbol}</td>
                        <td className="py-1.5 px-2 text-slate-400">#{o.tranche_num}</td>
                        <td className="py-1.5 px-2 text-right text-slate-400">
                          {o.staged_target_entry != null ? fmtPrice(o.staged_target_entry) : "—"}
                        </td>
                        <td className="py-1.5 px-2 text-right text-slate-200">{fmtPrice(o.exec_price)}</td>
                        <td className="py-1.5 px-2 text-right text-slate-200">{fmtPrice(o.current_price)}</td>
                        <td className="py-1.5 px-2 text-right text-slate-300">
                          {o.slippage_pct != null ? `${o.slippage_pct >= 0 ? "+" : ""}${o.slippage_pct.toFixed(2)}%` : "—"}
                        </td>
                        <td
                          className={`py-1.5 pl-2 text-right font-semibold ${
                            (o.return_pct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {o.return_pct != null ? `${o.return_pct >= 0 ? "+" : ""}${o.return_pct.toFixed(2)}%` : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : scorecardError ? (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {scorecardError}
            </div>
          ) : scorecardLoading ? (
            <div className="py-8 text-center text-slate-400">Loading execution scorecard...</div>
          ) : (
            <div className="py-8 text-center text-slate-500">No promoted entries logged yet.</div>
          )}
            </div>
          )}
        </div>
      )}

      <PromoteToPortfolioModal
        item={promoteItem}
        portfolioCash={prebuy?.portfolio_cash ?? 0}
        existingHolding={promoteItem ? ownedMap[promoteItem.symbol] : undefined}
        holdingsCount={prebuy?.holdings_count ?? holdingsCount}
        maxHoldings={prebuy?.max_holdings ?? 19}
        onOpenSwapSimulator={onOpenSwapSimulator}
        onClose={() => setPromoteItem(null)}
        onPromoted={(res) => {
          setPromoteItem(null);
          scorecardLoadedRef.current = false;
          setScorecard(null);
          onPromoted(res);
        }}
      />
      </div>
    </div>
  );
};
