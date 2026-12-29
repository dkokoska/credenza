import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowLeftRight,
  ArrowUpRight,
  Check,
  ChevronDown,
  ChevronUp,
  Compass,
  Copy,
  Download,
  ExternalLink,
  Info,
  MoreHorizontal,
  Plus,
  Printer,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  SlidersHorizontal,
  Sparkles,
  Target,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import { DarkSelect } from "../components/DarkSelect";
import { InfoTooltip } from "../components/InfoTooltip";
import type { SwapSimulatorSeed } from "../components/SwapSimulatorModal";
import type {
  InvestorProfileSettings,
  MacroHorizonResponse,
  PtArchetypePreset,
  PtBuilderContextResponse,
  PtBuilderInputs,
  PtCalibrationAuditItem,
  PtCustomSummaryItem,
  PtMetricField,
  StockSummary,
} from "../types";
import { fmtPrice } from "../utils/format";
import { calculatePtPreviewLocal } from "../utils/ptBuilderMath";
import {
  buildTargetLockMarkdown,
  copyTextToClipboard,
  downloadTextFile,
  openPrintableBrief,
} from "../utils/researchBriefExport";

const SECTOR_ALIASES: Record<string, string> = {
  "information technology": "technology",
  technology: "technology",
  "consumer discretionary": "consumer cyclical",
  "consumer cyclical": "consumer cyclical",
  "consumer staples": "consumer defensive",
  "consumer defensive": "consumer defensive",
  financials: "financial services",
  "financial services": "financial services",
  "health care": "healthcare",
  healthcare: "healthcare",
  materials: "basic materials",
  "basic materials": "basic materials",
  "communication services": "communication services",
  industrials: "industrials",
  energy: "energy",
  utilities: "utilities",
  "real estate": "real estate",
};

function normSector(s?: string | null): string {
  const k = (s || "").trim().toLowerCase();
  return SECTOR_ALIASES[k] ?? k;
}

interface Props {
  watchlist: StockSummary[];
  ownedSymbols?: string[];
  initialSymbol?: string;
  openNonce?: number;
  onSelectStock: (symbol: string) => void;
  onOpenSwapSimulator?: (seed?: Partial<SwapSimulatorSeed>) => void;
  onOpenMacroHorizon?: () => void;
  onPtPublished: () => Promise<void> | void;
}

type MetricFieldKey =
  | "fcf_per_share"
  | "ntm_eps"
  | "ebitda_per_share"
  | "revenue_per_share"
  | "tbv_per_share"
  | "street_target";

type MetricSourceKey =
  | "fcf_source"
  | "eps_source"
  | "ebitda_source"
  | "revenue_source"
  | "tbv_source"
  | null;

const LENS_METRIC_MAP: Record<
  string,
  { field: MetricFieldKey; sourceField: MetricSourceKey; label: string; isLowMult?: boolean }
> = {
  fcf_multiple: { field: "fcf_per_share", sourceField: "fcf_source", label: "FCF/sh" },
  forward_pe: { field: "ntm_eps", sourceField: "eps_source", label: "EPS" },
  ev_ebitda: { field: "ebitda_per_share", sourceField: "ebitda_source", label: "EBITDA/sh" },
  ev_sales: {
    field: "revenue_per_share",
    sourceField: "revenue_source",
    label: "Rev/sh",
    isLowMult: true,
  },
  p_tbv: {
    field: "tbv_per_share",
    sourceField: "tbv_source",
    label: "TBV/Book",
    isLowMult: true,
  },
  street_anchor: { field: "street_target", sourceField: null, label: "Street PT" },
};

function sourceBadgeCls(source: string): string {
  switch (source) {
    case "NTM":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "TTM Fallback":
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
    case "Normalized":
      return "bg-sky-500/15 border-sky-500/40 text-sky-300";
    case "Manual Override":
      return "bg-indigo-500/20 border-indigo-500/45 text-indigo-300";
    case "Street Consensus":
      return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
    default:
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  }
}

function shortSource(src: string): string {
  if (src === "TTM Fallback") return "TTM";
  if (src === "Manual Override") return "Manual";
  if (src === "Street Consensus") return "Street";
  if (src === "Normalized") return "Norm";
  if (src === "Unavailable") return "N/A";
  return src;
}

function cellZoneCls(zone: string, isCenter: boolean): string {
  const ring = isCenter ? " ring-2 ring-cyan-400/80 font-bold" : "";
  switch (zone) {
    case "strong_upside":
      return `bg-emerald-500/20 text-emerald-200 border-emerald-500/35${ring}`;
    case "entry_zone":
      return `bg-cyan-500/20 text-cyan-200 border-cyan-500/35${ring}`;
    case "near_price":
      return `bg-slate-800/80 text-slate-200 border-slate-700${ring}`;
    case "below_price":
      return `bg-rose-500/15 text-rose-300 border-rose-500/30${ring}`;
    default:
      return `bg-slate-900/60 text-slate-500 border-slate-800${ring}`;
  }
}

export const PtBuilderPage: React.FC<Props> = ({
  watchlist,
  ownedSymbols = [],
  initialSymbol,
  openNonce,
  onSelectStock,
  onOpenSwapSimulator,
  onOpenMacroHorizon,
  onPtPublished,
}) => {
  const [customList, setCustomList] = useState<PtCustomSummaryItem[]>([]);
  const [auditQueue, setAuditQueue] = useState<PtCalibrationAuditItem[]>([]);
  const [publishedOpen, setPublishedOpen] = useState(false);
  const [auditOpen, setAuditOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [exportCopied, setExportCopied] = useState(false);
  const [expandedInputLens, setExpandedInputLens] = useState<string | null>(null);
  const [rightTab, setRightTab] = useState<"expectations" | "sensitivity" | "bridge">(
    "expectations"
  );
  const [stagingPrebuy, setStagingPrebuy] = useState(false);
  const [selectedScenario, setSelectedScenario] = useState<{
    growthDeltaPct: number;
    multipleDelta: number;
    pt: number | null;
    upsidePct: number | null;
  } | null>(null);

  const [macroHorizon, setMacroHorizon] = useState<MacroHorizonResponse | null>(null);
  const [investorProfile, setInvestorProfile] = useState<InvestorProfileSettings | null>(null);
  const [selectedSymbol, setSelectedSymbol] = useState<string>(() =>
    (initialSymbol || "AAPL").toUpperCase()
  );
  const [searchQuery, setSearchQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);

  const [ctx, setCtx] = useState<PtBuilderContextResponse | null>(null);
  const [inputs, setInputs] = useState<PtBuilderInputs | null>(null);
  const [loading, setLoading] = useState(false);
  const [liveRefreshing, setLiveRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [synthesizing, setSynthesizing] = useState(false);
  const [draftingSotp, setDraftingSotp] = useState(false);
  const [statusBanner, setStatusBanner] = useState<{
    tone: "ok" | "err" | "info";
    text: string;
  } | null>(null);

  const haircutNoteRef = useRef<HTMLInputElement | null>(null);
  const searchWrapRef = useRef<HTMLDivElement | null>(null);
  const toolsRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!toolsOpen) return;
    const onDown = (ev: MouseEvent) => {
      if (toolsRef.current && !toolsRef.current.contains(ev.target as Node)) {
        setToolsOpen(false);
      }
    };
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setToolsOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [toolsOpen]);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (searchWrapRef.current && !searchWrapRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const refreshCustomList = useCallback(async () => {
    try {
      const [list, audit] = await Promise.all([
        api.getPtBuilderCustomList(),
        api.getPtCalibrationAudit(15).catch(() => []),
      ]);
      setCustomList(list);
      setAuditQueue(audit);
    } catch {
      // non-fatal
    }
  }, []);

  const loadSymbol = useCallback(async (sym: string, liveRefresh = false) => {
    const clean = sym.trim().toUpperCase();
    if (!clean) return;
    if (liveRefresh) setLiveRefreshing(true);
    else setLoading(true);
    setStatusBanner(null);
    try {
      const res = await api.getPtBuilderContext(clean, liveRefresh);
      setCtx(res);
      setInputs(res.inputs);
      setSelectedSymbol(res.symbol);
      setSelectedScenario(null);
      setExpandedInputLens(null);
      if (res.live_refresh_warning) {
        setStatusBanner({ tone: "info", text: res.live_refresh_warning });
      } else if (liveRefresh) {
        setStatusBanner({
          tone: "ok",
          text: `Live fundamentals & Street consensus refreshed for ${res.symbol}.`,
        });
      }
    } catch (err) {
      setStatusBanner({
        tone: "err",
        text: err instanceof Error ? err.message : `Failed to load ${clean}`,
      });
    } finally {
      setLoading(false);
      setLiveRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void refreshCustomList();
    api.getMacroHorizon(false).then((mh) => setMacroHorizon(mh)).catch(() => {});
    api.getInvestorPlaybook().then((ip) => setInvestorProfile(ip)).catch(() => {});
  }, [refreshCustomList]);

  useEffect(() => {
    if (initialSymbol && initialSymbol.trim()) {
      const sym = initialSymbol.trim().toUpperCase();
      setSelectedSymbol(sym);
      void loadSymbol(sym, false);
    }
  }, [initialSymbol, openNonce, loadSymbol]);

  useEffect(() => {
    if (!ctx && selectedSymbol) {
      void loadSymbol(selectedSymbol, false);
    }
  }, [ctx, selectedSymbol, loadSymbol]);

  const searchMatches = useMemo(() => {
    const q = searchQuery.trim().toUpperCase();
    if (!q) return watchlist.slice(0, 12);
    return watchlist
      .filter(
        (s) =>
          s.symbol.toUpperCase().includes(q) ||
          (s.name || "").toUpperCase().includes(q) ||
          (s.sector || "").toUpperCase().includes(q)
      )
      .slice(0, 14);
  }, [watchlist, searchQuery]);

  const selectedPeerGroup = useMemo(() => {
    if (!ctx || !inputs) return null;
    return (
      ctx.peer_groups.find((pg) => pg.key === inputs.override_group) ??
      ctx.raw_peer_group
    );
  }, [ctx, inputs]);

  const preview = useMemo(() => {
    if (!ctx || !inputs) return ctx?.preview ?? null;
    return calculatePtPreviewLocal(
      ctx.current_price,
      inputs,
      ctx.algo_pt?.base_target ?? null,
      ctx.algo_haircut_pct,
      investorProfile?.min_upside_to_base_pct ?? 18,
      investorProfile?.min_asymmetry_rr ?? 1.75,
      ctx.eps_growth_fwd ?? null,
      ctx.multiple_anchors?.forward_pe?.hist_5y ?? null,
      selectedPeerGroup?.median_pe ?? null,
      ctx.pe_fwd ?? null
    );
  }, [ctx, inputs, investorProfile, selectedPeerGroup?.median_pe]);

  const macroContext = useMemo(() => {
    if (!ctx || !macroHorizon) return null;
    const secKey = normSector(ctx.sector);
    const posture = macroHorizon.action_posture;
    let stance: "tailwind" | "headwind" | "neutral" = "neutral";
    if (secKey && (posture.favored_sectors ?? []).some((s) => normSector(s) === secKey)) {
      stance = "tailwind";
    } else if (secKey && (posture.headwind_sectors ?? []).some((s) => normSector(s) === secKey)) {
      stance = "headwind";
    }
    const baseHurdle = investorProfile?.min_upside_to_base_pct ?? 15;
    const delta = posture.buy_hurdle_delta_pct ?? 0;
    const adjHurdle = baseHurdle + delta;
    const liveUpsidePct =
      preview?.upside_to_base_pct != null ? preview.upside_to_base_pct * 100 : null;
    const meetsHurdle = liveUpsidePct != null ? liveUpsidePct >= adjHurdle : null;
    return {
      quadrant: macroHorizon.quadrant,
      score: macroHorizon.composite_score,
      stance,
      baseHurdle,
      delta,
      adjHurdle,
      liveUpsidePct,
      meetsHurdle,
      trancheModifier: posture.tranche_modifier ?? 1.0,
    };
  }, [ctx, macroHorizon, investorProfile, preview?.upside_to_base_pct]);

  const footballField = useMemo(() => {
    if (
      !ctx ||
      !preview ||
      !preview.final_base_pt ||
      preview.bear_pt == null ||
      preview.bull_pt == null
    ) {
      return null;
    }
    const vals: number[] = [
      ctx.current_price,
      preview.bear_pt,
      preview.final_base_pt,
      preview.bull_pt,
    ];
    if (preview.hurdle_max_buy_price != null && preview.hurdle_max_buy_price > 0) {
      vals.push(preview.hurdle_max_buy_price);
    }
    if (ctx.street_low != null && ctx.street_low > 0) vals.push(ctx.street_low);
    if (ctx.street_high != null && ctx.street_high > 0) vals.push(ctx.street_high);
    if (inputs?.street_target != null && inputs.street_target > 0) {
      vals.push(inputs.street_target);
    }
    const activeLenses = preview.methods.filter(
      (m) =>
        m.effective_weight_pct > 0 &&
        m.implied_price != null &&
        m.implied_price > 0 &&
        m.id !== "street_anchor"
    );
    activeLenses.forEach((m) => {
      if (m.implied_price != null) vals.push(m.implied_price);
    });
    const rawMin = Math.min(...vals);
    const rawMax = Math.max(...vals);
    const pad = Math.max((rawMax - rawMin) * 0.08, rawMax * 0.03, 1);
    const lo = Math.max(0, rawMin - pad);
    const hi = rawMax + pad;
    const span = Math.max(hi - lo, 1);
    const pct = (v: number) => Math.max(0, Math.min(100, ((v - lo) / span) * 100));
    return { lo, hi, pct, activeLenses };
  }, [ctx, preview, inputs?.street_target]);

  const isOwned = useMemo(() => {
    if (!ctx) return false;
    const sym = ctx.symbol.toUpperCase();
    return ownedSymbols.some((s) => s.toUpperCase() === sym);
  }, [ctx, ownedSymbols]);

  const getAnchorValueForLens = useCallback(
    (lensId: string, mode: "peer" | "hist_5y" | "current"): number | null => {
      if (!ctx) return null;
      const baseAnchor = ctx.multiple_anchors?.[lensId] ?? {};
      const isLow = lensId === "ev_sales" || lensId === "p_tbv";
      const fmt = (v: number) => Number(v.toFixed(isLow ? 2 : 1));
      if (mode === "peer") {
        const peerOverride =
          lensId === "fcf_multiple"
            ? selectedPeerGroup != null
              ? Math.max(8, Math.min(42, selectedPeerGroup.median_pcf * 1.15))
              : null
            : lensId === "forward_pe"
            ? selectedPeerGroup?.median_pe ?? null
            : lensId === "ev_ebitda"
            ? selectedPeerGroup?.median_ev_ebitda ?? null
            : lensId === "ev_sales"
            ? selectedPeerGroup?.median_ev_sales ?? null
            : lensId === "p_tbv"
            ? selectedPeerGroup?.median_p_tbv ?? null
            : null;
        const val = peerOverride ?? baseAnchor.peer ?? null;
        return val != null && val > 0 ? fmt(val) : null;
      }
      const raw = baseAnchor[mode];
      return raw != null && raw > 0 ? fmt(raw) : null;
    },
    [ctx, selectedPeerGroup]
  );

  const handleSnapAllMultiples = (mode: "peer" | "hist_5y" | "current") => {
    if (!ctx || !inputs) return;
    let updatedCount = 0;
    setInputs((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        methods: prev.methods.map((m) => {
          if (!m.enabled || m.id === "street_anchor") return m;
          const val = getAnchorValueForLens(m.id, mode);
          if (val != null && val > 0) {
            updatedCount += 1;
            return { ...m, target_multiple: val };
          }
          return m;
        }),
      };
    });
    const label = mode === "hist_5y" ? "5Y Avg" : mode === "peer" ? "Peer Median" : "Current";
    setStatusBanner({
      tone: updatedCount > 0 ? "info" : "err",
      text:
        updatedCount > 0
          ? `Snapped ${updatedCount} active lens multiple(s) to ${label}.`
          : `No ${label} multiple anchors available for the active lenses.`,
    });
  };

  const handleApplyArchetype = (preset: PtArchetypePreset) => {
    setInputs((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        methods: preset.methods.map((m) => ({ ...m })),
        bear_spread_pct: preset.recommended_bear_spread_pct,
        bull_spread_pct: preset.recommended_bull_spread_pct,
        manual_bear_pt: null,
        manual_bull_pt: null,
      };
    });
    setStatusBanner({
      tone: "info",
      text: `Applied ${preset.label} valuation weights & spreads — review and Publish to lock.`,
    });
  };

  const handleSelectPeerGroup = (groupKey: string, applyMultiples = true) => {
    if (!ctx || !inputs) return;
    const pg =
      ctx.peer_groups.find((p) => p.key === groupKey) ?? ctx.raw_peer_group;
    setInputs((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        override_group: groupKey,
        methods: applyMultiples
          ? prev.methods.map((m) => {
              if (m.id === "fcf_multiple") {
                return {
                  ...m,
                  target_multiple: Number(
                    Math.max(8, Math.min(42, pg.median_pcf * 1.15)).toFixed(1)
                  ),
                };
              }
              if (m.id === "forward_pe") {
                return { ...m, target_multiple: Number(pg.median_pe.toFixed(1)) };
              }
              if (m.id === "ev_ebitda") {
                return { ...m, target_multiple: Number(pg.median_ev_ebitda.toFixed(1)) };
              }
              if (m.id === "ev_sales" && pg.median_ev_sales != null) {
                return { ...m, target_multiple: Number(pg.median_ev_sales.toFixed(2)) };
              }
              if (m.id === "p_tbv" && pg.median_p_tbv != null) {
                return { ...m, target_multiple: Number(pg.median_p_tbv.toFixed(2)) };
              }
              return m;
            })
          : prev.methods,
      };
    });
  };

  const handlePublish = async () => {
    if (!ctx || !inputs || saving || !preview?.final_base_pt) return;
    setSaving(true);
    setStatusBanner(null);
    try {
      const updated = await api.publishCustomPt(ctx.symbol, inputs);
      setCtx(updated);
      setInputs(updated.inputs);
      await Promise.all([refreshCustomList(), onPtPublished()]);
      setStatusBanner({
        tone: "ok",
        text: `Published Custom PT $${updated.preview.final_base_pt?.toFixed(2) ?? "--"} for ${ctx.symbol} across Alpha.`,
      });
    } catch (err) {
      setStatusBanner({
        tone: "err",
        text: err instanceof Error ? err.message : "Failed to publish Custom PT",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleResetToAlgo = async () => {
    if (!ctx || resetting) return;
    setResetting(true);
    setStatusBanner(null);
    try {
      const updated = await api.resetCustomPt(ctx.symbol);
      setCtx(updated);
      setInputs(updated.inputs);
      await Promise.all([refreshCustomList(), onPtPublished()]);
      setStatusBanner({
        tone: "ok",
        text: `Reset ${ctx.symbol} back to Algo Model PT.`,
      });
    } catch (err) {
      setStatusBanner({
        tone: "err",
        text: err instanceof Error ? err.message : "Failed to reset to Algo PT",
      });
    } finally {
      setResetting(false);
    }
  };

  const handleMetricOverride = (
    field: MetricFieldKey,
    sourceField: MetricSourceKey,
    rawVal: string
  ) => {
    const trimmed = rawVal.trim();
    const num = trimmed === "" ? null : Number(trimmed);
    if (trimmed !== "" && Number.isNaN(num)) return;
    setInputs((prev) => {
      if (!prev) return prev;
      const next: PtBuilderInputs = {
        ...prev,
        [field]: num,
      };
      if (sourceField) {
        next[sourceField] = num != null && num > 0 ? "Manual Override" : "Unavailable";
      }
      return next;
    });
  };

  const restoreMetricDefault = (
    fieldKey: MetricFieldKey,
    sourceField: MetricSourceKey
  ) => {
    if (!ctx) return;
    const m: PtMetricField | undefined = ctx.metrics[fieldKey];
    if (!m) return;
    setInputs((prev) => {
      if (!prev) return prev;
      const next: PtBuilderInputs = {
        ...prev,
        [fieldKey]: m.value ?? null,
      };
      if (sourceField) {
        next[sourceField] = m.source;
      }
      return next;
    });
  };

  const disableUnavailableMethods = () => {
    if (!preview) return;
    const unavailIds = new Set(preview.methods.filter((m) => !m.available).map((m) => m.id));
    setInputs((prev) =>
      prev
        ? {
            ...prev,
            methods: prev.methods.map((m) =>
              unavailIds.has(m.id) ? { ...m, enabled: false } : m
            ),
          }
        : prev
    );
  };

  const handleDropOutlierLens = (outlierId?: string, outlierLabel?: string) => {
    if (!outlierId) return;
    setInputs((prev) =>
      prev
        ? {
            ...prev,
            methods: prev.methods.map((m) =>
              m.id === outlierId ? { ...m, enabled: false } : m
            ),
          }
        : prev
    );
    setStatusBanner({
      tone: "info",
      text: `Disabled outlier lens ${outlierLabel || outlierId}; remaining lenses reweighted to 100%.`,
    });
  };

  const handleSwitchFcfToEvSales = () => {
    setInputs((prev) => {
      if (!prev) return prev;
      const hasRev = prev.revenue_per_share != null && prev.revenue_per_share > 0;
      return {
        ...prev,
        methods: prev.methods.map((m) => {
          if (m.id === "fcf_multiple") return { ...m, enabled: false, weight: 0 };
          if (m.id === "ev_sales" && hasRev) {
            return { ...m, enabled: true, weight: Math.max(m.weight, 30) };
          }
          return m;
        }),
      };
    });
    setExpandedInputLens("ev_sales");
    setStatusBanner({
      tone: "info",
      text: "Disabled FCF Multiple and enabled EV / Sales fallback lens.",
    });
  };

  const handleUpgradeFcfSource = () => {
    if (!ctx) return;
    const cands = ctx.metrics.fcf_per_share?.candidates ?? [];
    const ntm = cands.find((c) => c.source === "NTM");
    const norm = cands.find((c) => c.source === "Normalized");
    const target = ntm ?? norm;
    if (target) {
      setInputs((prev) =>
        prev ? { ...prev, fcf_per_share: target.value, fcf_source: target.source } : prev
      );
      setStatusBanner({ tone: "ok", text: `Switched FCF/sh to ${target.label}.` });
    } else {
      void loadSymbol(ctx.symbol, true);
    }
  };

  const handleTameExtremeUpside = () => {
    if (!ctx) return;
    const targetHaircut = Math.max(ctx.algo_haircut_pct || 0, 15);
    setInputs((prev) => (prev ? { ...prev, cyclical_haircut_pct: targetHaircut } : prev));
    setStatusBanner({
      tone: "info",
      text: `Applied ${targetHaircut.toFixed(0)}% cyclical haircut to temper extreme upside.`,
    });
  };

  const handleUseNormEps = () => {
    if (!ctx) return;
    const norm = (ctx.metrics.ntm_eps?.candidates ?? []).find((c) => c.source === "Normalized");
    if (!norm) return;
    setInputs((prev) =>
      prev ? { ...prev, ntm_eps: norm.value, eps_source: norm.source } : prev
    );
    setStatusBanner({ tone: "ok", text: `Switched EPS to ${norm.label}.` });
  };

  const handleStagePullbackAlert = async () => {
    if (!ctx || !preview || stagingPrebuy) return;
    const entry =
      preview.hurdle_max_buy_price ?? preview.suggested_entry_high ?? preview.final_base_pt;
    if (!entry || entry <= 0) return;
    setStagingPrebuy(true);
    try {
      await api.upsertPreBuy({
        symbol: ctx.symbol,
        stage: "pullback",
        target_entry: Number(entry.toFixed(2)),
        price_target: preview.final_base_pt ?? undefined,
        stop_loss: preview.bear_pt ?? undefined,
        notes: `Staged from Target Lock (Spot ${fmtPrice(ctx.current_price)} > Base PT ${fmtPrice(preview.final_base_pt)}).`,
      });
      await onPtPublished();
      setStatusBanner({
        tone: "ok",
        text: `Staged ${ctx.symbol} in Antechamber Pullback @ ≤ ${fmtPrice(entry)}.`,
      });
    } catch (err) {
      setStatusBanner({
        tone: "err",
        text: err instanceof Error ? err.message : "Failed to stage pullback entry.",
      });
    } finally {
      setStagingPrebuy(false);
    }
  };

  const handleApplySensitivityScenario = () => {
    if (!selectedScenario || !inputs) return;
    const { growthDeltaPct, multipleDelta } = selectedScenario;
    const mode = inputs.valuation_mode || "multiples";
    if (mode === "dcf_evidence" && inputs.dcf_inputs) {
      setInputs((prev) =>
        prev && prev.dcf_inputs
          ? {
              ...prev,
              dcf_inputs: {
                ...prev.dcf_inputs,
                g0_pct: Math.round((prev.dcf_inputs.g0_pct + growthDeltaPct) * 100) / 100,
                hurdle_pct: Math.max(
                  5,
                  Math.round((prev.dcf_inputs.hurdle_pct + multipleDelta) * 100) / 100
                ),
              },
            }
          : prev
      );
      setSelectedScenario(null);
      setStatusBanner({
        tone: "info",
        text: `Applied DCF scenario (g0 ${growthDeltaPct >= 0 ? "+" : ""}${growthDeltaPct}pp, hurdle ${multipleDelta >= 0 ? "+" : ""}${multipleDelta}pp).`,
      });
      return;
    }
    if (mode === "sotp") {
      const scale = 1 + growthDeltaPct / 100;
      setInputs((prev) =>
        prev
          ? {
              ...prev,
              sotp_segments: (prev.sotp_segments || []).map((seg) =>
                seg.enabled
                  ? {
                      ...seg,
                      value_b: Math.max(0, Math.round(seg.value_b * scale * 100) / 100),
                      multiple: Math.max(
                        0.2,
                        Math.round((seg.multiple + multipleDelta) * 100) / 100
                      ),
                    }
                  : seg
              ),
            }
          : prev
      );
      setSelectedScenario(null);
      setStatusBanner({
        tone: "info",
        text: `Applied SOTP scenario (${growthDeltaPct >= 0 ? "+" : ""}${growthDeltaPct}% segment metric, ${multipleDelta >= 0 ? "+" : ""}${multipleDelta}x multiple).`,
      });
      return;
    }
    const scale = 1 + growthDeltaPct / 100;
    const scaleVal = (v?: number | null) =>
      v != null && v > 0 ? Math.round(v * scale * 100) / 100 : v;
    setInputs((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        fcf_per_share: scaleVal(prev.fcf_per_share),
        fcf_source:
          prev.fcf_per_share && prev.fcf_per_share > 0 && growthDeltaPct !== 0
            ? "Manual Override"
            : prev.fcf_source,
        ntm_eps: scaleVal(prev.ntm_eps),
        eps_source:
          prev.ntm_eps && prev.ntm_eps > 0 && growthDeltaPct !== 0
            ? "Manual Override"
            : prev.eps_source,
        ebitda_per_share: scaleVal(prev.ebitda_per_share),
        ebitda_source:
          prev.ebitda_per_share && prev.ebitda_per_share > 0 && growthDeltaPct !== 0
            ? "Manual Override"
            : prev.ebitda_source,
        revenue_per_share: scaleVal(prev.revenue_per_share),
        revenue_source:
          prev.revenue_per_share && prev.revenue_per_share > 0 && growthDeltaPct !== 0
            ? "Manual Override"
            : prev.revenue_source,
        tbv_per_share: scaleVal(prev.tbv_per_share),
        tbv_source:
          prev.tbv_per_share && prev.tbv_per_share > 0 && growthDeltaPct !== 0
            ? "Manual Override"
            : prev.tbv_source,
        methods: prev.methods.map((m) => {
          if (!m.enabled || m.id === "street_anchor" || m.target_multiple == null) return m;
          const step = m.id === "ev_sales" ? 0.25 : m.id === "p_tbv" ? 0.15 : 1;
          const floor = m.id === "ev_sales" ? 0.5 : m.id === "p_tbv" ? 0.3 : 3;
          return {
            ...m,
            target_multiple: Math.max(
              floor,
              Math.round((m.target_multiple + multipleDelta * step) * 100) / 100
            ),
          };
        }),
      };
    });
    setSelectedScenario(null);
    setStatusBanner({
      tone: "info",
      text: `Applied scenario (${growthDeltaPct >= 0 ? "+" : ""}${growthDeltaPct}% metrics, ${multipleDelta >= 0 ? "+" : ""}${multipleDelta}x mult step).`,
    });
  };

  const enabledMethods = inputs ? inputs.methods.filter((m) => m.enabled) : [];
  const disabledMethods = inputs ? inputs.methods.filter((m) => !m.enabled) : [];

  return (
    <div className="space-y-3">
      {/* BAR 1: Sticky-Feel Compact Command Bar (with Publish always reachable) */}
      <div className="bg-slate-900/95 border border-slate-800 rounded-xl px-3 py-2 shadow-lg shadow-black/40 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-cyan-500/15 border border-cyan-500/35 flex items-center justify-center text-cyan-300 shrink-0">
              <Target className="w-4 h-4" />
            </div>

            {/* Ticker Search */}
            <div ref={searchWrapRef} className="relative">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const q = searchQuery.trim().toUpperCase();
                  if (q) {
                    setSearchOpen(false);
                    setSearchQuery("");
                    void loadSymbol(q, false);
                  }
                }}
                className="flex items-center bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 w-44 sm:w-52 focus-within:border-cyan-500"
              >
                <Search className="w-3.5 h-3.5 text-slate-400 mr-1.5 shrink-0" />
                <input
                  type="text"
                  value={searchQuery}
                  onFocus={() => setSearchOpen(true)}
                  onChange={(e) => {
                    setSearchQuery(e.target.value);
                    setSearchOpen(true);
                  }}
                  placeholder={`Ticker (${ctx?.symbol || selectedSymbol})...`}
                  className="bg-transparent text-xs text-slate-100 placeholder-slate-500 focus:outline-none w-full uppercase"
                />
              </form>
              {searchOpen && searchMatches.length > 0 && (
                <div className="absolute left-0 mt-1 w-72 max-h-72 overflow-y-auto bg-slate-950 border border-slate-700 rounded-lg shadow-2xl z-30 divide-y divide-slate-800/70">
                  {searchMatches.map((s) => (
                    <button
                      key={s.symbol}
                      type="button"
                      onClick={() => {
                        setSearchOpen(false);
                        setSearchQuery("");
                        void loadSymbol(s.symbol, false);
                      }}
                      className="w-full px-3 py-2 text-left hover:bg-slate-900 flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="text-xs font-bold text-slate-100">{s.symbol}</span>
                          {s.model_pt_is_custom && (
                            <span className="text-[9px] px-1 py-0.5 rounded bg-indigo-500/20 border border-indigo-500/40 text-indigo-300 font-semibold">
                              Custom
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 truncate">
                          {s.name || s.sector}
                        </div>
                      </div>
                      <div className="text-right shrink-0 tabular-nums">
                        <div className="text-xs text-slate-200">{fmtPrice(s.price)}</div>
                        {s.model_base_target != null && (
                          <div className="text-[10px] text-indigo-300">
                            PT {fmtPrice(s.model_base_target)}
                          </div>
                        )}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {ctx && (
              <div className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs flex items-center gap-2 tabular-nums">
                <span className="font-bold text-slate-100">{ctx.symbol}</span>
                <span className="text-slate-300">{fmtPrice(ctx.current_price)}</span>
                {ctx.algo_pt?.base_target != null && (
                  <span className="hidden sm:inline text-[11px] text-slate-400 border-l border-slate-800 pl-2">
                    Algo{" "}
                    <strong className="text-slate-200">
                      {fmtPrice(ctx.algo_pt.base_target)}
                    </strong>
                  </span>
                )}
                <span
                  className={`hidden md:inline-flex px-1.5 py-0.5 rounded text-[10px] font-semibold border ${
                    ctx.is_custom_published
                      ? "bg-indigo-500/20 border-indigo-500/45 text-indigo-300"
                      : "bg-slate-800 border-slate-700 text-slate-300"
                  }`}
                >
                  {ctx.is_custom_published ? "Custom" : "Algo"}
                </span>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {customList.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setPublishedOpen((v) => !v);
                  setAuditOpen(false);
                }}
                className={`px-2 py-1 rounded-lg text-[11px] border transition tabular-nums ${
                  publishedOpen
                    ? "bg-indigo-500/20 border-indigo-400/60 text-indigo-200 font-semibold"
                    : "bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-700"
                }`}
              >
                Published ({customList.length})
              </button>
            )}

            {auditQueue.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setAuditOpen((v) => !v);
                  setPublishedOpen(false);
                }}
                className={`px-2 py-1 rounded-lg text-[11px] border transition inline-flex items-center gap-1 tabular-nums ${
                  auditOpen
                    ? "bg-amber-500/20 border-amber-400/60 text-amber-200 font-semibold"
                    : "bg-amber-500/10 border-amber-500/30 text-amber-300 hover:border-amber-400/50"
                }`}
              >
                <AlertTriangle className="w-3 h-3" />
                Calib ({auditQueue.length})
              </button>
            )}

            {ctx && (
              <>
                <button
                  type="button"
                  onClick={() => void loadSymbol(ctx.symbol, true)}
                  disabled={liveRefreshing || loading}
                  className="px-2 py-1 rounded-lg text-[11px] font-medium bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 inline-flex items-center gap-1 transition disabled:opacity-50"
                  title={
                    ctx.fundamentals_fetched_at
                      ? `Cached ${new Date(ctx.fundamentals_fetched_at).toLocaleString()} · click to refresh Yahoo + SEC XBRL + Finnhub`
                      : "Pull live Yahoo, SEC XBRL, Finnhub & Street targets"
                  }
                >
                  <RefreshCw
                    className={`w-3 h-3 ${liveRefreshing ? "animate-spin text-cyan-400" : ""}`}
                  />
                  <span className="hidden sm:inline">
                    {liveRefreshing ? "Fetching..." : "Refresh"}
                  </span>
                </button>

                {/* Tools Dropdown */}
                <div className="relative" ref={toolsRef}>
                  <button
                    type="button"
                    onClick={() => setToolsOpen((v) => !v)}
                    className="px-2 py-1 rounded-lg text-[11px] font-medium bg-slate-800/80 hover:bg-slate-800 border border-slate-700 text-slate-200 inline-flex items-center gap-1 transition"
                  >
                    <MoreHorizontal className="w-3.5 h-3.5" />
                    <span className="hidden sm:inline">Tools</span>
                    <ChevronDown className="w-3 h-3 text-slate-400" />
                  </button>
                  {toolsOpen && (
                    <div className="absolute right-0 mt-1.5 w-52 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl p-1.5 z-40 space-y-0.5 text-xs">
                      {onOpenSwapSimulator && (
                        <button
                          type="button"
                          onClick={() => {
                            setToolsOpen(false);
                            onOpenSwapSimulator({ buySymbol: ctx.symbol });
                          }}
                          className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-indigo-200 hover:bg-slate-800 font-medium"
                        >
                          <ArrowLeftRight className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
                          Simulate Swap
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setToolsOpen(false);
                          onSelectStock(ctx.symbol);
                        }}
                        className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium"
                      >
                        <ExternalLink className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                        Open Stock Detail
                      </button>
                      {inputs && preview && (
                        <>
                          <div className="border-t border-slate-800 my-1" />
                          <button
                            type="button"
                            onClick={() => {
                              setToolsOpen(false);
                              downloadTextFile(
                                `${ctx.symbol}-target-lock.md`,
                                buildTargetLockMarkdown(ctx, inputs, preview)
                              );
                            }}
                            className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium"
                          >
                            <Download className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                            Download Brief (.md)
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setToolsOpen(false);
                              void copyTextToClipboard(
                                buildTargetLockMarkdown(ctx, inputs, preview)
                              ).then((ok) => {
                                if (ok) {
                                  setExportCopied(true);
                                  window.setTimeout(() => setExportCopied(false), 1800);
                                  setStatusBanner({ tone: "ok", text: "Copied Target Lock brief to clipboard." });
                                }
                              });
                            }}
                            className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium"
                          >
                            <Copy className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                            {exportCopied ? "Copied!" : "Copy Markdown"}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setToolsOpen(false);
                              openPrintableBrief(
                                `${ctx.symbol} — Target Lock Brief`,
                                buildTargetLockMarkdown(ctx, inputs, preview)
                              );
                            }}
                            className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium"
                          >
                            <Printer className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                            Print / Save PDF
                          </button>
                        </>
                      )}
                      {ctx.is_custom_published && (
                        <>
                          <div className="border-t border-slate-800 my-1" />
                          <button
                            type="button"
                            onClick={() => {
                              setToolsOpen(false);
                              void handleResetToAlgo();
                            }}
                            disabled={resetting || saving}
                            className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-rose-300 hover:bg-rose-500/10 font-medium disabled:opacity-50"
                          >
                            <RotateCcw className="w-3.5 h-3.5 shrink-0" />
                            {resetting ? "Resetting..." : "Reset to Algo PT"}
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </div>

                {/* Primary Publish CTA always reachable in top bar */}
                <button
                  type="button"
                  onClick={() => void handlePublish()}
                  disabled={saving || resetting || !preview?.final_base_pt}
                  className="px-3 py-1.5 rounded-lg text-xs font-bold bg-gradient-to-r from-cyan-500 to-emerald-500 hover:from-cyan-400 hover:to-emerald-400 text-slate-950 inline-flex items-center gap-1.5 transition disabled:opacity-50 shadow-md shadow-cyan-500/15"
                >
                  {saving ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      Saving...
                    </>
                  ) : ctx.is_custom_published ? (
                    <>
                      <Check className="w-3.5 h-3.5" />
                      Update PT
                    </>
                  ) : (
                    <>
                      <Save className="w-3.5 h-3.5" />
                      Publish PT
                    </>
                  )}
                </button>
              </>
            )}
          </div>
        </div>

        {/* Collapsible Published PTs Tray */}
        {publishedOpen && customList.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800/80">
            <span className="text-[10.5px] text-slate-400 font-medium mr-1">
              Published Custom PTs:
            </span>
            {customList.map((item) => {
              const active = ctx?.symbol === item.symbol;
              const up =
                item.upside_pct != null
                  ? `${item.upside_pct >= 0 ? "+" : ""}${(item.upside_pct * 100).toFixed(0)}%`
                  : "";
              return (
                <button
                  key={item.symbol}
                  type="button"
                  onClick={() => {
                    void loadSymbol(item.symbol, false);
                    setPublishedOpen(false);
                  }}
                  className={`px-2 py-0.5 rounded-md text-[11px] border transition flex items-center gap-1.5 tabular-nums ${
                    active
                      ? "bg-indigo-500/25 border-indigo-400/60 text-indigo-200 font-semibold"
                      : "bg-slate-950/70 border-slate-800 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  <span className="font-bold">{item.symbol}</span>
                  <span className="text-slate-400">{fmtPrice(item.final_base_pt)}</span>
                  {up && (
                    <span
                      className={
                        item.upside_pct != null && item.upside_pct >= 0
                          ? "text-emerald-400"
                          : "text-rose-400"
                      }
                    >
                      {up}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        )}

        {/* Collapsible Calibration Queue Tray */}
        {auditOpen && auditQueue.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800/80">
            <span className="text-[10.5px] text-amber-300 font-medium mr-1">
              Calibration Queue:
            </span>
            {auditQueue.map((item) => {
              const active = ctx?.symbol === item.symbol;
              return (
                <button
                  key={item.symbol}
                  type="button"
                  onClick={() => {
                    void loadSymbol(item.symbol, false);
                    setAuditOpen(false);
                  }}
                  title={item.summary}
                  className={`px-2 py-0.5 rounded-md text-[11px] border transition flex items-center gap-1.5 tabular-nums ${
                    active
                      ? "bg-amber-500/25 border-amber-400 text-amber-100 font-semibold"
                      : "bg-slate-950/80 border-amber-500/25 text-slate-200 hover:border-amber-400/50"
                  }`}
                >
                  <span className="font-bold">{item.symbol}</span>
                  {item.in_portfolio && (
                    <span className="text-[9.5px] px-1 rounded bg-slate-800 text-cyan-300">
                      PORT
                    </span>
                  )}
                  {item.in_prebuy && (
                    <span className="text-[9.5px] px-1 rounded bg-slate-800 text-emerald-300">
                      PRE
                    </span>
                  )}
                  <span className="text-[10px] text-amber-300">{item.summary}</span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* BAR 2: Slim Archetype + Macro Context Strip */}
      {ctx && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-1">
            <span className="text-slate-400 mr-1 font-medium">Archetype:</span>
            {(ctx.archetype_presets ?? []).map((preset) => {
              const isDetected = preset.key === ctx.detected_archetype_key;
              return (
                <button
                  key={preset.key}
                  type="button"
                  onClick={() => handleApplyArchetype(preset)}
                  title={preset.description}
                  className={`px-2 py-0.5 rounded-md border transition inline-flex items-center gap-1 ${
                    isDetected
                      ? "bg-cyan-500/15 border-cyan-500/45 text-cyan-200 font-semibold"
                      : "bg-slate-950/70 border-slate-800 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  <span>{preset.label}</span>
                  {isDetected && (
                    <span className="px-1 rounded bg-cyan-500/20 text-[8.5px] uppercase text-cyan-300">
                      Auto
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {macroContext && (
            <div className="flex flex-wrap items-center gap-2 tabular-nums">
              <span className="inline-flex items-center gap-1 text-slate-300 font-semibold">
                <Compass className="w-3.5 h-3.5 text-cyan-400" />
                {macroContext.quadrant} {macroContext.score >= 0 ? `+${macroContext.score}` : macroContext.score}
              </span>
              <span
                className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${
                  macroContext.stance === "tailwind"
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                    : macroContext.stance === "headwind"
                    ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                    : "bg-slate-800 border-slate-700 text-slate-300"
                }`}
              >
                {ctx.sector || "Sector"}:{" "}
                {macroContext.stance === "tailwind"
                  ? "Tailwind"
                  : macroContext.stance === "headwind"
                  ? "Headwind"
                  : "Neutral"}
              </span>
              <span className="text-slate-400">
                Hurdle <strong className="text-slate-200">{macroContext.adjHurdle.toFixed(0)}%</strong>
              </span>
              {ctx.fundamentals_fetched_at && (
                <span className="hidden lg:inline text-[10px] text-slate-500">
                  {ctx.auto_hydrated ? "Auto · " : "Cached · "}
                  {new Date(ctx.fundamentals_fetched_at).toLocaleDateString(undefined, {
                    month: "short",
                    day: "numeric",
                  })}
                </span>
              )}
              {onOpenMacroHorizon && (
                <button
                  type="button"
                  onClick={onOpenMacroHorizon}
                  className="text-cyan-300 hover:text-cyan-200 font-semibold whitespace-nowrap"
                >
                  Macro →
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {statusBanner && (
        <div
          className={`px-3 py-1.5 rounded-lg border text-xs flex items-center justify-between ${
            statusBanner.tone === "ok"
              ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-300"
              : statusBanner.tone === "err"
              ? "bg-rose-500/10 border-rose-500/35 text-rose-300"
              : "bg-cyan-500/10 border-cyan-500/35 text-cyan-200"
          }`}
        >
          <span>{statusBanner.text}</span>
          <button
            type="button"
            onClick={() => setStatusBanner(null)}
            className="text-[11px] opacity-75 hover:opacity-100 ml-3"
          >
            Dismiss
          </button>
        </div>
      )}

      {loading && !ctx ? (
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400 animate-pulse">
          Loading valuation context for {selectedSymbol}...
        </div>
      ) : !ctx || !inputs || !preview ? (
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
          Select a ticker above to begin building a Custom Price Target.
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          {/* LEFT COLUMN (60%): Unified Lenses & Inputs -> Risk & Haircuts */}
          <div className="xl:col-span-7 space-y-3.5">
            {/* 1. UNIFIED 3-MODE WORKBENCH: DCF + Evidence | SOTP | Multiples */}
            <div className="bg-slate-900/75 border border-slate-800 rounded-xl p-3.5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="inline-flex items-center p-0.5 rounded-lg bg-slate-950 border border-slate-800">
                  {(
                    [
                      { id: "dcf_evidence", label: "DCF + Evidence" },
                      { id: "sotp", label: "SOTP" },
                      { id: "multiples", label: "Multiples" },
                    ] as const
                  ).map((tab) => {
                    const active = (inputs.valuation_mode || "multiples") === tab.id;
                    return (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() =>
                          setInputs((prev) =>
                            prev ? { ...prev, valuation_mode: tab.id } : prev
                          )
                        }
                        className={`px-3 py-1 rounded-md text-xs font-semibold transition ${
                          active
                            ? "bg-indigo-500/25 text-indigo-100 border border-indigo-400/45 shadow-sm"
                            : "text-slate-400 hover:text-slate-200 border border-transparent"
                        }`}
                      >
                        {tab.label}
                      </button>
                    );
                  })}
                </div>

                {(inputs.valuation_mode || "multiples") === "dcf_evidence" && inputs.dcf_inputs && (
                  <div className="flex items-center gap-1.5">
                    <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10.5px] text-cyan-300 font-medium">
                      <InfoTooltip term="dcf_accounting_lens">
                        {inputs.dcf_inputs.accounting_lens.replace(/_/g, " ")}
                      </InfoTooltip>
                    </span>
                    <button
                      type="button"
                      disabled={synthesizing}
                      onClick={async () => {
                        setSynthesizing(true);
                        try {
                          const hasSyn = Boolean(
                            inputs.dcf_inputs?.evidence_items?.some((e) => e.id === "ai_synthesis")
                          );
                          await api.synthesizePtEvidence(ctx.symbol, hasSyn);
                          await loadSymbol(ctx.symbol, false);
                          setStatusBanner({ tone: "ok", text: `AI Valuation Synthesis updated for ${ctx.symbol}.` });
                        } catch (err) {
                          setStatusBanner({ tone: "err", text: err instanceof Error ? err.message : "AI synthesis failed." });
                        } finally {
                          setSynthesizing(false);
                        }
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-indigo-500/45 bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-200 text-[11px] font-semibold disabled:opacity-50"
                    >
                      {synthesizing ? <RefreshCw className="w-3 h-3 animate-spin" /> : <Sparkles className="w-3 h-3" />}
                      {synthesizing ? "Synthesizing..." : "AI Synthesis"}
                    </button>
                    <InfoTooltip term="ai_synthesis" showIcon className="border-b-0">
                      {""}
                    </InfoTooltip>
                    {inputs.dcf_inputs.evidence_items?.some((e) => e.id === "ai_synthesis") && (
                      <button
                        type="button"
                        disabled={synthesizing}
                        onClick={async () => {
                          setSynthesizing(true);
                          try {
                            await api.clearPtSynthesis(ctx.symbol);
                            await loadSymbol(ctx.symbol, false);
                            setStatusBanner({ tone: "info", text: `Cleared AI Synthesis for ${ctx.symbol}.` });
                          } finally {
                            setSynthesizing(false);
                          }
                        }}
                        title="Clear AI Synthesis and revert to deterministic evidence rules"
                        className="p-1 rounded border border-slate-700 bg-slate-950 hover:bg-slate-800 text-slate-400 hover:text-slate-200"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                )}

                {(inputs.valuation_mode || "multiples") === "sotp" && (
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={draftingSotp}
                      onClick={async () => {
                        setDraftingSotp(true);
                        try {
                          const draft = await api.draftPtSotp(ctx.symbol);
                          setInputs((prev) =>
                            prev
                              ? {
                                  ...prev,
                                  valuation_mode: "sotp",
                                  sotp_segments: draft.segments,
                                  shares_out_m: draft.shares_out_m,
                                }
                              : prev
                          );
                          setStatusBanner({ tone: "ok", text: draft.rationale });
                        } catch (err) {
                          setStatusBanner({ tone: "err", text: err instanceof Error ? err.message : "Failed to draft SOTP." });
                        } finally {
                          setDraftingSotp(false);
                        }
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-cyan-500/45 bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 text-[11px] font-semibold disabled:opacity-50"
                    >
                      {draftingSotp ? <RefreshCw className="w-3 h-3 animate-spin" /> : <Sparkles className="w-3 h-3" />}
                      {draftingSotp ? "Drafting..." : "Draft from 10-Q"}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setInputs((prev) => {
                          if (!prev) return prev;
                          const nextSegs = [
                            ...(prev.sotp_segments || []),
                            {
                              id: `seg_${Date.now()}`,
                              name: "New Segment",
                              metric_type: "revenue" as const,
                              value_b: 10,
                              multiple: 5,
                              enabled: true,
                              note: "",
                            },
                          ];
                          return { ...prev, sotp_segments: nextSegs };
                        })
                      }
                      className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-700 bg-slate-950 hover:bg-slate-800 text-slate-200 text-[11px] font-semibold"
                    >
                      <Plus className="w-3 h-3 text-cyan-400" />
                      Add Segment
                    </button>
                  </div>
                )}

                {(inputs.valuation_mode || "multiples") === "multiples" && (
                  <div className="flex flex-wrap items-center gap-1 text-[10.5px]">
                    <span className="text-slate-400 mr-0.5">Snap All:</span>
                    {(
                      [
                        { key: "peer" as const, label: "Peer" },
                        { key: "hist_5y" as const, label: "5Y Avg" },
                        { key: "current" as const, label: "Current" },
                      ] as const
                    ).map((btn) => (
                      <button
                        key={btn.key}
                        type="button"
                        onClick={() => handleSnapAllMultiples(btn.key)}
                        className="px-2 py-0.5 rounded bg-slate-950 hover:bg-slate-800 border border-slate-700 text-slate-200 font-medium transition"
                      >
                        {btn.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {(inputs.valuation_mode || "multiples") === "multiples" && (
                <>
              <div className="space-y-2">
                {enabledMethods.map((m) => {
                  const res = preview.methods.find((r) => r.id === m.id);
                  const isStreet = m.id === "street_anchor";
                  const meta = LENS_METRIC_MAP[m.id];
                  const metricObj = meta ? ctx.metrics[meta.field] : undefined;
                  const cands = metricObj?.candidates ?? [];
                  const isDrawerOpen = expandedInputLens === m.id;
                  const rawInputVal =
                    meta?.field === "fcf_per_share"
                      ? inputs.fcf_per_share
                      : meta?.field === "ntm_eps"
                      ? inputs.ntm_eps
                      : meta?.field === "ebitda_per_share"
                      ? inputs.ebitda_per_share
                      : meta?.field === "revenue_per_share"
                      ? inputs.revenue_per_share
                      : meta?.field === "tbv_per_share"
                      ? inputs.tbv_per_share
                      : inputs.street_target;
                  const rawSource =
                    meta?.field === "fcf_per_share"
                      ? inputs.fcf_source
                      : meta?.field === "ntm_eps"
                      ? inputs.eps_source
                      : meta?.field === "ebitda_per_share"
                      ? inputs.ebitda_source
                      : meta?.field === "revenue_per_share"
                      ? inputs.revenue_source || "Unavailable"
                      : meta?.field === "tbv_per_share"
                      ? inputs.tbv_source || "Unavailable"
                      : inputs.street_target != null && inputs.street_target > 0
                      ? ctx.metrics.street_target?.value === inputs.street_target
                        ? "Street Consensus"
                        : "Manual Override"
                      : "Unavailable";

                  const sbcPs = inputs.sbc_per_share ?? ctx.sbc_per_share ?? null;
                  const sbcPct =
                    sbcPs != null &&
                    sbcPs > 0 &&
                    inputs.fcf_per_share != null &&
                    inputs.fcf_per_share > 0
                      ? (sbcPs / inputs.fcf_per_share) * 100
                      : ctx.sbc_pct_of_fcf ?? null;

                  const anchors: Array<{ label: string; value: number }> = [];
                  if (!isStreet) {
                    const currV = getAnchorValueForLens(m.id, "current");
                    const peerV = getAnchorValueForLens(m.id, "peer");
                    const y5V = getAnchorValueForLens(m.id, "hist_5y");
                    if (currV != null) anchors.push({ label: "Curr", value: currV });
                    if (peerV != null) anchors.push({ label: "Peer", value: peerV });
                    if (y5V != null) anchors.push({ label: "5Y", value: y5V });
                  }
                  const stepVal = m.id === "p_tbv" ? "0.1" : m.id === "ev_sales" ? "0.25" : "0.5";
                  const minVal = m.id === "p_tbv" ? "0.3" : m.id === "ev_sales" ? "0.5" : "3";

                  return (
                    <div
                      key={m.id}
                      className={`border rounded-lg p-2.5 transition space-y-2 ${
                        res?.available
                          ? "bg-slate-950/70 border-slate-800"
                          : "bg-slate-950/35 border-amber-500/25"
                      }`}
                    >
                      {/* Row Top: Checkbox | Label | Eff Wt | Input Pill | -SBC | Implied PT */}
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2 min-w-0">
                          <input
                            type="checkbox"
                            checked={m.enabled}
                            onChange={(e) => {
                              const checked = e.target.checked;
                              setInputs((prev) =>
                                prev
                                  ? {
                                      ...prev,
                                      methods: prev.methods.map((item) =>
                                        item.id === m.id ? { ...item, enabled: checked } : item
                                      ),
                                    }
                                  : prev
                              );
                            }}
                            className="rounded border-slate-600 bg-slate-900 text-cyan-500 focus:ring-0"
                            title="Uncheck to remove lens from blend"
                          />
                          <span className="text-xs font-bold text-slate-100">{m.label}</span>
                          {res && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 tabular-nums">
                              {res.effective_weight_pct.toFixed(0)}%
                            </span>
                          )}

                          {/* Clickable Input Pill opening inline candidate drawer */}
                          {meta && (
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedInputLens(isDrawerOpen ? null : m.id)
                              }
                              title="Click to inspect fallback sources or override input value"
                              className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10.5px] font-medium tabular-nums transition hover:brightness-110 ${sourceBadgeCls(
                                rawSource
                              )}`}
                            >
                              <span>
                                {rawInputVal != null && rawInputVal > 0
                                  ? `$${rawInputVal.toFixed(2)}`
                                  : "N/A"}
                              </span>
                              <span className="opacity-80">{shortSource(rawSource)}</span>
                              {isDrawerOpen ? (
                                <ChevronUp className="w-3 h-3" />
                              ) : (
                                <ChevronDown className="w-3 h-3" />
                              )}
                            </button>
                          )}

                          {m.id === "fcf_multiple" && sbcPs != null && sbcPs > 0 && (
                            <button
                              type="button"
                              onClick={() =>
                                setInputs((prev) =>
                                  prev
                                    ? {
                                        ...prev,
                                        sbc_per_share: sbcPs,
                                        subtract_sbc_from_fcf: !prev.subtract_sbc_from_fcf,
                                      }
                                    : prev
                                )
                              }
                              title="Toggle Owner Earnings (subtract SBC from FCF/sh)"
                              className={`px-1.5 py-0.5 rounded text-[10px] border transition tabular-nums ${
                                inputs.subtract_sbc_from_fcf
                                  ? "bg-amber-500/25 border-amber-400/60 text-amber-200 font-semibold"
                                  : "bg-slate-900 border-slate-700 text-amber-300/80 hover:text-amber-200"
                              }`}
                            >
                              {inputs.subtract_sbc_from_fcf ? "✓ " : ""}−SBC ${sbcPs.toFixed(2)}
                              {sbcPct != null ? ` (${sbcPct.toFixed(0)}%)` : ""}
                            </button>
                          )}
                        </div>

                        <div className="text-right tabular-nums shrink-0">
                          {res?.available && res.implied_price != null ? (
                            <div className="text-sm font-bold text-cyan-300">
                              {fmtPrice(res.implied_price)}
                            </div>
                          ) : (
                            <div className="text-xs font-semibold text-amber-400">N/A</div>
                          )}
                        </div>
                      </div>

                      {/* Inline Expandable Input Drawer */}
                      {isDrawerOpen && meta && (
                        <div className="bg-slate-900/90 border border-slate-700/80 rounded-lg p-2.5 space-y-2 text-[11px]">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-slate-400 truncate">
                              {metricObj?.note || `Select or override ${meta.label}`}
                            </span>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <div className="flex items-center bg-slate-950 border border-slate-700 rounded-md px-2 py-0.5 w-24 focus-within:border-cyan-500">
                                <span className="text-[10.5px] text-slate-500 mr-1">$</span>
                                <input
                                  type="number"
                                  step="0.01"
                                  value={rawInputVal ?? ""}
                                  onChange={(e) =>
                                    handleMetricOverride(
                                      meta.field,
                                      meta.sourceField,
                                      e.target.value
                                    )
                                  }
                                  placeholder="N/A"
                                  className="bg-transparent text-xs text-slate-100 tabular-nums w-full focus:outline-none text-right"
                                />
                              </div>
                              <button
                                type="button"
                                onClick={() => restoreMetricDefault(meta.field, meta.sourceField)}
                                title="Reset to auto-cascaded value"
                                className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800"
                              >
                                <RotateCcw className="w-3 h-3" />
                              </button>
                            </div>
                          </div>
                          {cands.length > 0 && (
                            <div className="flex flex-wrap items-center gap-1">
                              {cands.map((c) => {
                                const isSel =
                                  rawInputVal != null && Math.abs(rawInputVal - c.value) < 0.005;
                                return (
                                  <button
                                    key={c.label}
                                    type="button"
                                    onClick={() =>
                                      setInputs((prev) =>
                                        prev
                                          ? {
                                              ...prev,
                                              [meta.field]: c.value,
                                              ...(meta.sourceField
                                                ? { [meta.sourceField]: c.source }
                                                : {}),
                                            }
                                          : prev
                                      )
                                    }
                                    title={c.note}
                                    className={`px-1.5 py-0.5 rounded text-[10px] border transition tabular-nums ${
                                      isSel
                                        ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200 font-semibold"
                                        : "bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-700"
                                    }`}
                                  >
                                    {c.label}
                                  </button>
                                );
                              })}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Row Controls: Weight slider | Target Mult + Quick Pills */}
                      <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
                        <div className="sm:col-span-6 flex items-center gap-2">
                          <span className="text-[10.5px] text-slate-400 w-14 shrink-0 tabular-nums">
                            Wt {m.weight.toFixed(0)}%
                          </span>
                          <input
                            type="range"
                            min={0}
                            max={100}
                            step={5}
                            value={m.weight}
                            onChange={(e) => {
                              const w = Number(e.target.value);
                              setInputs((prev) =>
                                prev
                                  ? {
                                      ...prev,
                                      methods: prev.methods.map((item) =>
                                        item.id === m.id ? { ...item, weight: w } : item
                                      ),
                                    }
                                  : prev
                              );
                            }}
                            className="w-full accent-cyan-400"
                          />
                        </div>

                        {!isStreet ? (
                          <div className="sm:col-span-6 flex flex-wrap items-center justify-end gap-1.5">
                            {anchors.length > 0 && (
                              <div className="flex items-center gap-1">
                                {anchors.map((a) => {
                                  const activeA =
                                    m.target_multiple != null &&
                                    Math.abs(m.target_multiple - a.value) < 0.05;
                                  return (
                                    <button
                                      key={a.label}
                                      type="button"
                                      onClick={() =>
                                        setInputs((prev) =>
                                          prev
                                            ? {
                                                ...prev,
                                                methods: prev.methods.map((item) =>
                                                  item.id === m.id
                                                    ? { ...item, target_multiple: a.value }
                                                    : item
                                                ),
                                              }
                                            : prev
                                        )
                                      }
                                      title={`Set target multiple to ${a.label} (${a.value}x)`}
                                      className={`px-1 py-0.5 rounded text-[9.5px] border tabular-nums transition ${
                                        activeA
                                          ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200 font-semibold"
                                          : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                                      }`}
                                    >
                                      {a.label} {a.value}x
                                    </button>
                                  );
                                })}
                              </div>
                            )}
                            <div className="flex items-center bg-slate-900 border border-slate-700 rounded-md px-2 py-0.5 w-20 focus-within:border-cyan-500">
                              <input
                                type="number"
                                step={stepVal}
                                min={minVal}
                                max="120"
                                value={m.target_multiple ?? ""}
                                onChange={(e) => {
                                  const mult = Number(e.target.value);
                                  if (Number.isNaN(mult)) return;
                                  setInputs((prev) =>
                                    prev
                                      ? {
                                          ...prev,
                                          methods: prev.methods.map((item) =>
                                            item.id === m.id
                                              ? { ...item, target_multiple: mult }
                                              : item
                                          ),
                                        }
                                      : prev
                                  );
                                }}
                                className="bg-transparent text-xs text-slate-100 tabular-nums w-full focus:outline-none text-right"
                              />
                              <span className="text-[11px] text-slate-500 ml-0.5">x</span>
                            </div>
                          </div>
                        ) : (
                          <div className="sm:col-span-6 text-right text-[10.5px] text-slate-400">
                            {res?.available
                              ? res.formula_text
                              : res?.unavailable_reason || "No cached Street target"}
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Footer: + Add Lens chips + Net Debt/sh inline editor */}
              <div className="pt-2 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <div className="flex flex-wrap items-center gap-1.5">
                  {disabledMethods.length > 0 && (
                    <>
                      <span className="text-slate-400">+ Add Lens:</span>
                      {disabledMethods.map((m) => (
                        <button
                          key={m.id}
                          type="button"
                          onClick={() => {
                            setInputs((prev) =>
                              prev
                                ? {
                                    ...prev,
                                    methods: prev.methods.map((item) =>
                                      item.id === m.id
                                        ? {
                                            ...item,
                                            enabled: true,
                                            weight: item.weight > 0 ? item.weight : 20,
                                          }
                                        : item
                                    ),
                                  }
                                : prev
                            );
                            const meta = LENS_METRIC_MAP[m.id];
                            if (meta && !ctx.metrics[meta.field]?.value) {
                              setExpandedInputLens(m.id);
                            }
                          }}
                          className="px-1.5 py-0.5 rounded bg-slate-950 hover:bg-slate-800 border border-slate-700/80 text-slate-300 inline-flex items-center gap-1 transition"
                        >
                          <Plus className="w-3 h-3 text-cyan-400" />
                          {m.label}
                        </button>
                      ))}
                    </>
                  )}
                </div>

                <div className="flex items-center gap-1.5">
                  <span
                    className="text-slate-400"
                    title={`Net Debt / share for EV lenses (${ctx.net_debt_source}). Negative = net cash.`}
                  >
                    <InfoTooltip term="net_debt_per_share" showIcon>
                      Net Debt/sh:
                    </InfoTooltip>
                  </span>
                  <div className="flex items-center bg-slate-950 border border-slate-700 rounded-md px-1.5 py-0.5 w-20 focus-within:border-cyan-500">
                    <span className="text-[10px] text-slate-500 mr-0.5">$</span>
                    <input
                      type="number"
                      step="0.1"
                      value={inputs.net_debt_per_share}
                      onChange={(e) => {
                        const v = Number(e.target.value || 0);
                        if (!Number.isNaN(v)) {
                          setInputs((p) => (p ? { ...p, net_debt_per_share: v } : p));
                        }
                      }}
                      className="bg-transparent text-xs text-slate-100 tabular-nums w-full focus:outline-none text-right"
                    />
                  </div>
                </div>
              </div>
                </>
              )}

            {/* DCF + EVIDENCE MODE BODY (shown when active) */}
            {(inputs.valuation_mode || "multiples") === "dcf_evidence" && inputs.dcf_inputs && (
              <div className="pt-2.5 border-t border-slate-800/80 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold text-slate-100">
                    <InfoTooltip term="mode_dcf_evidence" showIcon>
                      10Y Economic DCF Dials
                    </InfoTooltip>
                  </span>
                  <div className="flex items-center gap-3 text-[11px] tabular-nums">
                    <span className="text-slate-400">
                      Pure Quant: <strong className="text-slate-100">{fmtPrice(preview.dcf_pure_quant_pt ?? 0)}</strong>
                    </span>
                    <span className={Number(preview.dcf_evidence_delta_usd || 0) >= 0 ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                      Ev {Number(preview.dcf_evidence_delta_usd || 0) >= 0 ? "+" : ""}{fmtPrice(preview.dcf_evidence_delta_usd ?? 0)}
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-[11px]">
                  {[
                    { key: "metric0", label: `Start ${inputs.dcf_inputs.metric_label} ($)`, step: 0.25, helpTerm: "dcf_metric0" },
                    { key: "g0_pct", label: "Growth g0 (%)", step: 0.5, helpTerm: "dcf_g0" },
                    { key: "g_term_pct", label: "Terminal g (%)", step: 0.2, helpTerm: "dcf_g_term" },
                    { key: "decay", label: "Fade Persistence", step: 0.02, helpTerm: "dcf_decay" },
                    { key: "hurdle_pct", label: "Hurdle Rate r (%)", step: 0.25, helpTerm: "dcf_hurdle" },
                    { key: "oe_conv", label: "Owner Cash Conv", step: 0.02, helpTerm: "dcf_oe_conv" },
                  ].map((field) => (
                    <label key={field.key} className="space-y-1">
                      <span className="block text-[10px] text-slate-400 uppercase tracking-wider">
                        <InfoTooltip term={field.helpTerm} showIcon>
                          {field.label}
                        </InfoTooltip>
                      </span>
                      <input
                        type="number"
                        step={field.step}
                        value={Number((inputs.dcf_inputs as unknown as Record<string, number>)[field.key] ?? 0)}
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          if (!Number.isFinite(v)) return;
                          setInputs((prev) =>
                            prev && prev.dcf_inputs
                              ? { ...prev, dcf_inputs: { ...prev.dcf_inputs, [field.key]: v } }
                              : prev
                          );
                        }}
                        className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-xs text-slate-100 tabular-nums focus:outline-none focus:border-indigo-400"
                      />
                    </label>
                  ))}
                </div>

                {preview.reverse_dcf && (
                  <div className="px-2.5 py-2 rounded-lg bg-slate-950/70 border border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <span className="text-slate-300">{preview.reverse_dcf.summary}</span>
                    <InfoTooltip term="reverse_dcf" showIcon className="border-b-0">
                      <span className="px-1.5 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/35 text-indigo-200 text-[10px] font-semibold">
                        {preview.reverse_dcf.market_bar_label}
                      </span>
                    </InfoTooltip>
                  </div>
                )}

                <div className="space-y-1.5">
                  <div className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                    <InfoTooltip term="dcf_evidence" showIcon>
                      Cached Evidence Adjustments (toggle to include/exclude)
                    </InfoTooltip>
                  </div>
                  {(inputs.dcf_inputs.evidence_items || []).length > 0 ? (
                    inputs.dcf_inputs.evidence_items.map((ev) => {
                      const disabled = (inputs.dcf_inputs?.disabled_evidence_ids || []).includes(ev.id);
                      return (
                        <label
                          key={ev.id}
                          className={`flex items-start justify-between gap-2 px-2.5 py-1.5 rounded-lg border cursor-pointer transition text-[11px] ${
                            disabled
                              ? "bg-slate-950/30 border-slate-800/60 opacity-55"
                              : "bg-slate-950/70 border-slate-800 hover:border-slate-700"
                          }`}
                        >
                          <div className="flex items-start gap-2 min-w-0">
                            <input
                              type="checkbox"
                              checked={!disabled}
                              onChange={() =>
                                setInputs((prev) => {
                                  if (!prev || !prev.dcf_inputs) return prev;
                                  const cur = new Set(prev.dcf_inputs.disabled_evidence_ids || []);
                                  if (cur.has(ev.id)) cur.delete(ev.id);
                                  else cur.add(ev.id);
                                  return {
                                    ...prev,
                                    dcf_inputs: {
                                      ...prev.dcf_inputs,
                                      disabled_evidence_ids: Array.from(cur),
                                    },
                                  };
                                })
                              }
                              className="mt-0.5 accent-indigo-500"
                            />
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] font-semibold text-slate-200">{ev.source}</span>
                                <span className="text-[10px] text-slate-500">{ev.lever_summary}</span>
                              </div>
                              <div className="text-[10.5px] text-slate-400 leading-snug">{ev.detail}</div>
                            </div>
                          </div>
                          <span className={`shrink-0 font-bold tabular-nums ${ev.delta_usd >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                            {ev.delta_usd >= 0 ? "+" : ""}{fmtPrice(ev.delta_usd)}
                          </span>
                        </label>
                      );
                    })
                  ) : (
                    <div className="text-[11px] text-slate-500 px-2.5 py-2 rounded border border-dashed border-slate-800">
                      No cached 10-Q/Diff/Call/Video evidence yet — run a Filing Brief or click AI Synthesis.
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* SOTP MODE BODY (shown when active) */}
            {(inputs.valuation_mode || "multiples") === "sotp" && (
              <div className="pt-2.5 border-t border-slate-800/80 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                  <span className="text-xs font-bold text-slate-100">
                    <InfoTooltip term="mode_sotp" showIcon>
                      Sum-of-the-Parts Segments
                    </InfoTooltip>
                  </span>
                  <div className="flex items-center gap-3 tabular-nums">
                    <InfoTooltip term="sotp_ev_equity" showIcon className="gap-2">
                      <span className="text-slate-400">
                        Total EV: <strong className="text-slate-100">${(preview.sotp_total_ev_b ?? 0).toFixed(1)}B</strong>
                      </span>
                      <span className="text-slate-400 ml-2">
                        Equity: <strong className="text-cyan-300">${(preview.sotp_equity_b ?? 0).toFixed(1)}B</strong>
                      </span>
                    </InfoTooltip>
                  </div>
                </div>

                {(inputs.sotp_segments || []).length === 0 ? (
                  <div className="text-[11px] text-slate-400 px-3 py-4 rounded-lg border border-dashed border-slate-800 text-center">
                    Click <strong>Draft from 10-Q</strong> above to prefill segments from cached filings, or click <strong>+ Add Segment</strong>.
                  </div>
                ) : (
                  <div className="space-y-1.5">
                    <div className="grid grid-cols-12 gap-1.5 px-2 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                      <span className="col-span-1">On</span>
                      <span className="col-span-4">Segment</span>
                      <span className="col-span-2">Metric</span>
                      <span className="col-span-2 text-right">Annual ($B)</span>
                      <span className="col-span-2 text-right">Multiple (x)</span>
                      <span className="col-span-1" />
                    </div>
                    {(inputs.sotp_segments || []).map((seg, idx) => (
                      <div key={seg.id} className="grid grid-cols-12 gap-1.5 items-center text-xs bg-slate-950/70 border border-slate-800 rounded-lg px-2 py-1.5">
                        <input
                          type="checkbox"
                          checked={seg.enabled}
                          onChange={(e) =>
                            setInputs((p) => {
                              if (!p) return p;
                              const next = [...(p.sotp_segments || [])];
                              next[idx] = { ...seg, enabled: e.target.checked };
                              return { ...p, sotp_segments: next };
                            })
                          }
                          className="col-span-1 accent-cyan-500"
                        />
                        <input
                          type="text"
                          value={seg.name}
                          onChange={(e) =>
                            setInputs((p) => {
                              if (!p) return p;
                              const next = [...(p.sotp_segments || [])];
                              next[idx] = { ...seg, name: e.target.value };
                              return { ...p, sotp_segments: next };
                            })
                          }
                          className="col-span-4 bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-slate-100 focus:outline-none focus:border-cyan-500"
                        />
                        <select
                          value={seg.metric_type}
                          onChange={(e) =>
                            setInputs((p) => {
                              if (!p) return p;
                              const next = [...(p.sotp_segments || [])];
                              next[idx] = { ...seg, metric_type: e.target.value as "revenue" | "ebit" | "ebitda" | "fcf" };
                              return { ...p, sotp_segments: next };
                            })
                          }
                          className="col-span-2 bg-slate-900 border border-slate-700 rounded px-1 py-1 text-[10.5px] text-slate-200 focus:outline-none"
                        >
                          <option value="revenue">Rev</option>
                          <option value="ebit">EBIT</option>
                          <option value="ebitda">EBITDA</option>
                          <option value="fcf">FCF</option>
                        </select>
                        <input
                          type="number"
                          step="0.5"
                          value={seg.value_b}
                          onChange={(e) =>
                            setInputs((p) => {
                              if (!p) return p;
                              const next = [...(p.sotp_segments || [])];
                              next[idx] = { ...seg, value_b: Math.max(0, Number(e.target.value || 0)) };
                              return { ...p, sotp_segments: next };
                            })
                          }
                          placeholder="$B"
                          className="col-span-2 bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-right tabular-nums text-slate-100 focus:outline-none"
                        />
                        <input
                          type="number"
                          step="0.5"
                          value={seg.multiple}
                          onChange={(e) =>
                            setInputs((p) => {
                              if (!p) return p;
                              const next = [...(p.sotp_segments || [])];
                              next[idx] = { ...seg, multiple: Math.max(0, Number(e.target.value || 0)) };
                              return { ...p, sotp_segments: next };
                            })
                          }
                          placeholder="x"
                          className="col-span-2 bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-right tabular-nums text-slate-100 focus:outline-none"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            setInputs((p) =>
                              p ? { ...p, sotp_segments: (p.sotp_segments || []).filter((x) => x.id !== seg.id) } : p
                            )
                          }
                          className="col-span-1 flex justify-center text-slate-500 hover:text-rose-400"
                          title="Remove segment"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                <div className="pt-2 border-t border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                  <label className="flex items-center gap-1.5">
                    <span className="text-slate-400">
                      <InfoTooltip term="shares_out" showIcon>
                        Shares (M):
                      </InfoTooltip>
                    </span>
                    <input
                      type="number"
                      step="1"
                      value={inputs.shares_out_m ?? 0}
                      onChange={(e) =>
                        setInputs((p) => (p ? { ...p, shares_out_m: Math.max(0, Number(e.target.value || 0)) } : p))
                      }
                      className="w-24 px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-right tabular-nums text-slate-100"
                    />
                  </label>
                  <label className="flex items-center gap-1.5">
                    <span className="text-slate-400">
                      <InfoTooltip term="net_debt_per_share" showIcon>
                        Net Debt/sh ($):
                      </InfoTooltip>
                    </span>
                    <input
                      type="number"
                      step="0.5"
                      value={inputs.net_debt_per_share}
                      onChange={(e) =>
                        setInputs((p) => (p ? { ...p, net_debt_per_share: Number(e.target.value || 0) } : p))
                      }
                      className="w-20 px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-right tabular-nums text-slate-100"
                    />
                  </label>
                </div>
              </div>
            )}
            </div>

            {/* 2. PEER BENCHMARK, HAIRCUTS & THESIS (Compact Risk Controls) */}
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <SlidersHorizontal className="w-4 h-4 text-cyan-400" />
                  <h2 className="text-sm font-bold text-slate-100">
                    {(inputs.valuation_mode || "multiples") === "multiples"
                      ? "2. Peer Benchmark, Haircuts & Thesis"
                      : "2. Haircuts, MOS & Thesis"}
                  </h2>
                </div>
                <div className="text-[11px] text-slate-400">
                  {ctx.sector || "N/A"} / {ctx.industry || "N/A"}
                  {ctx.cycle_risk_level && (
                    <span className="ml-1.5 px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 text-[10px]">
                      {ctx.cycle_risk_level} Cycle
                    </span>
                  )}
                </div>
              </div>

              {(inputs.valuation_mode || "multiples") === "multiples" && (
              <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-end">
                <div className="md:col-span-7">
                  <label className="block text-[10.5px] text-slate-400 mb-1">
                    Peer Group Benchmark
                  </label>
                  <DarkSelect
                    value={inputs.override_group || ctx.raw_peer_group.key}
                    onChange={(val) => handleSelectPeerGroup(val, true)}
                    ariaLabel="Peer Group Benchmark"
                    searchable
                    buttonClassName="w-full px-2.5 py-1.5 text-xs text-slate-100"
                    menuClassName="w-full min-w-[280px]"
                    options={[
                      ...(!ctx.peer_groups.some((p) => p.key === ctx.raw_peer_group.key)
                        ? [
                            {
                              value: ctx.raw_peer_group.key,
                              label: ctx.raw_peer_group.label,
                              sublabel: `${ctx.raw_peer_group.median_pe.toFixed(1)}x P/E`,
                            },
                          ]
                        : []),
                      ...ctx.peer_groups.map((pg) => ({
                        value: pg.key,
                        label: `${pg.label} (${pg.count})`,
                        sublabel: `${pg.median_pe.toFixed(1)}x P/E · ${pg.median_pcf.toFixed(
                          1
                        )}x P/CF · ${pg.median_ev_ebitda.toFixed(1)}x EV/EBITDA`,
                      })),
                    ]}
                  />
                </div>
                <div className="md:col-span-5 flex items-center justify-between gap-2 bg-slate-950/70 border border-slate-800 rounded-lg px-2.5 py-1.5 text-[11px] tabular-nums">
                  <div>
                    <span className="text-slate-400">P/E:</span>{" "}
                    <strong className="text-slate-100">
                      {selectedPeerGroup?.median_pe.toFixed(1)}x
                    </strong>
                  </div>
                  <div>
                    <span className="text-slate-400">EV/EB:</span>{" "}
                    <strong className="text-slate-100">
                      {selectedPeerGroup?.median_ev_ebitda.toFixed(1)}x
                    </strong>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      handleSelectPeerGroup(
                        inputs.override_group || ctx.raw_peer_group.key,
                        true
                      )
                    }
                    className="text-cyan-400 hover:text-cyan-300 font-semibold"
                  >
                    Apply
                  </button>
                </div>
              </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                <div className="bg-slate-950/60 border border-slate-800/90 rounded-lg p-2 space-y-1">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="text-slate-300 font-medium">
                      <InfoTooltip term="cyclical_haircut" showIcon>
                        Cyclical Haircut
                      </InfoTooltip>
                    </span>
                    <div className="flex items-center gap-1">
                      <span className="font-bold text-amber-300 tabular-nums">
                        -{inputs.cyclical_haircut_pct.toFixed(1)}%
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setInputs((p) => (p ? { ...p, cyclical_haircut_pct: 0 } : p))
                        }
                        className="px-1 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[9.5px] text-slate-300"
                      >
                        Waive
                      </button>
                      {ctx.algo_haircut_pct > 0 && (
                        <button
                          type="button"
                          onClick={() =>
                            setInputs((p) =>
                              p ? { ...p, cyclical_haircut_pct: ctx.algo_haircut_pct } : p
                            )
                          }
                          className="px-1 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[9.5px] text-slate-300"
                        >
                          Algo {ctx.algo_haircut_pct.toFixed(0)}%
                        </button>
                      )}
                    </div>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={50}
                    step={0.5}
                    value={inputs.cyclical_haircut_pct}
                    onChange={(e) =>
                      setInputs((p) =>
                        p ? { ...p, cyclical_haircut_pct: Number(e.target.value) } : p
                      )
                    }
                    className="w-full accent-amber-400"
                  />
                </div>

                <div className="bg-slate-950/60 border border-slate-800/90 rounded-lg p-2 space-y-1">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="text-slate-300 font-medium">
                      <InfoTooltip term="mos_discount" showIcon>
                        Margin of Safety
                      </InfoTooltip>
                    </span>
                    <div className="flex items-center gap-1">
                      {(ctx.macro_mos_suggested_pct ?? 0) > 0 && (
                        <button
                          type="button"
                          onClick={() =>
                            setInputs((p) =>
                              p ? { ...p, mos_discount_pct: ctx.macro_mos_suggested_pct ?? 0 } : p
                            )
                          }
                          title={ctx.macro_mos_reason || "Apply Macro Horizon MOS suggestion"}
                          className="px-1 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-[9.5px] text-cyan-300 font-semibold"
                        >
                          Macro +{(ctx.macro_mos_suggested_pct ?? 0).toFixed(0)}%
                        </button>
                      )}
                      <span className="font-bold text-cyan-300 tabular-nums">
                        -{inputs.mos_discount_pct.toFixed(1)}%
                      </span>
                    </div>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={35}
                    step={0.5}
                    value={inputs.mos_discount_pct}
                    onChange={(e) =>
                      setInputs((p) =>
                        p ? { ...p, mos_discount_pct: Number(e.target.value) } : p
                      )
                    }
                    className="w-full accent-cyan-400"
                  />
                </div>

                <div className="bg-slate-950/60 border border-slate-800/90 rounded-lg px-2.5 py-1.5 flex items-center justify-between gap-2">
                  <div className="text-[11px]">
                    <span className="text-slate-400">
                      <InfoTooltip term="bear_bull_spread" showIcon>
                        Bear Spread:
                      </InfoTooltip>{" "}
                    </span>
                    <strong className="text-rose-300 tabular-nums">
                      -{inputs.bear_spread_pct.toFixed(0)}%
                    </strong>
                  </div>
                  <input
                    type="range"
                    min={8}
                    max={45}
                    step={1}
                    value={inputs.bear_spread_pct}
                    onChange={(e) =>
                      setInputs((p) =>
                        p
                          ? { ...p, bear_spread_pct: Number(e.target.value), manual_bear_pt: null }
                          : p
                      )
                    }
                    className="w-28 accent-rose-400"
                  />
                </div>

                <div className="bg-slate-950/60 border border-slate-800/90 rounded-lg px-2.5 py-1.5 flex items-center justify-between gap-2">
                  <div className="text-[11px]">
                    <span className="text-slate-400">
                      <InfoTooltip term="bear_bull_spread" showIcon>
                        Bull Spread:
                      </InfoTooltip>{" "}
                    </span>
                    <strong className="text-emerald-300 tabular-nums">
                      +{inputs.bull_spread_pct.toFixed(0)}%
                    </strong>
                  </div>
                  <input
                    type="range"
                    min={10}
                    max={60}
                    step={1}
                    value={inputs.bull_spread_pct}
                    onChange={(e) =>
                      setInputs((p) =>
                        p
                          ? { ...p, bull_spread_pct: Number(e.target.value), manual_bull_pt: null }
                          : p
                      )
                    }
                    className="w-28 accent-emerald-400"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <input
                  ref={haircutNoteRef}
                  type="text"
                  value={inputs.haircut_note}
                  onChange={(e) =>
                    setInputs((p) => (p ? { ...p, haircut_note: e.target.value } : p))
                  }
                  placeholder="Haircut / peer override rationale (1 line)..."
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-cyan-500"
                />
                {!inputs.haircut_note.trim() &&
                  ctx.algo_haircut_pct >= 5 &&
                  inputs.cyclical_haircut_pct < ctx.algo_haircut_pct * 0.5 && (
                    <div className="flex flex-wrap items-center gap-1 text-[10px]">
                      <span className="text-slate-500">Quick rationale:</span>
                      {["Secular moat", "Already trough earnings", "Recurring SaaS mix"].map(
                        (tag) => (
                          <button
                            key={tag}
                            type="button"
                            onClick={() =>
                              setInputs((p) => (p ? { ...p, haircut_note: tag } : p))
                            }
                            className="px-1.5 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700/80 text-slate-300"
                          >
                            {tag}
                          </button>
                        )
                      )}
                    </div>
                  )}
                <textarea
                  rows={2}
                  value={inputs.thesis_note}
                  onChange={(e) =>
                    setInputs((p) => (p ? { ...p, thesis_note: e.target.value } : p))
                  }
                  placeholder="Valuation thesis note (saved with Custom PT, shown on Stock Detail)..."
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-500 resize-none"
                />
              </div>
            </div>
          </div>

          {/* RIGHT COLUMN (40%): Fits Cleanly Above the Fold */}
          <div className="xl:col-span-5 space-y-3 xl:sticky xl:top-4">
            {/* 1. UNIFIED VERDICT + INTEGRATED FOOTBALL FIELD */}
            <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-3.5 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-[10.5px] uppercase tracking-wider text-cyan-300 font-semibold">
                    Custom Base Price Target
                  </div>
                  <div className="flex items-baseline gap-2 mt-0.5 tabular-nums">
                    <span className="text-3xl font-extrabold text-slate-50">
                      {preview.final_base_pt != null ? fmtPrice(preview.final_base_pt) : "--"}
                    </span>
                    {preview.upside_to_base_pct != null && (
                      <span
                        className={`text-sm font-bold inline-flex items-center gap-0.5 ${
                          preview.upside_to_base_pct >= 0 ? "text-emerald-400" : "text-rose-400"
                        }`}
                      >
                        {preview.upside_to_base_pct >= 0 ? (
                          <ArrowUpRight className="w-4 h-4" />
                        ) : (
                          <ArrowDownRight className="w-4 h-4" />
                        )}
                        {preview.upside_to_base_pct >= 0 ? "+" : ""}
                        {(preview.upside_to_base_pct * 100).toFixed(1)}%
                      </span>
                    )}
                  </div>
                </div>

                <div className="text-right tabular-nums space-y-0.5 text-[11px]">
                  <div className="text-slate-400">
                    <InfoTooltip term="asymmetry_rr" showIcon>
                      R/R:
                    </InfoTooltip>{" "}
                    <strong className="text-slate-100">
                      {preview.asymmetry_rr != null ? `${preview.asymmetry_rr.toFixed(2)}x` : "N/A"}
                    </strong>
                  </div>
                  {preview.vs_algo_pct != null && ctx.algo_pt?.base_target != null && (
                    <div className="text-slate-400">
                      vs Algo ({fmtPrice(ctx.algo_pt.base_target)}):{" "}
                      <span className="text-indigo-300 font-semibold">
                        {preview.vs_algo_pct >= 0 ? "+" : ""}
                        {(preview.vs_algo_pct * 100).toFixed(1)}%
                      </span>
                    </div>
                  )}
                  {preview.vs_street_pct != null && (
                    <div className="text-slate-400">
                      vs Street:{" "}
                      <span className="text-cyan-300 font-semibold">
                        {preview.vs_street_pct >= 0 ? "+" : ""}
                        {(preview.vs_street_pct * 100).toFixed(1)}%
                      </span>
                    </div>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 text-center tabular-nums">
                <div className="bg-rose-500/10 border border-rose-500/25 rounded-lg px-2 py-1.5">
                  <div className="text-[9.5px] uppercase tracking-wider text-rose-300 font-semibold">
                    Bear
                  </div>
                  <div className="text-sm font-bold text-slate-100">
                    {preview.bear_pt != null ? fmtPrice(preview.bear_pt) : "--"}
                  </div>
                  <div className="text-[10px] text-rose-300">
                    {preview.downside_to_bear_pct != null
                      ? `${preview.downside_to_bear_pct >= 0 ? "+" : ""}${(
                          preview.downside_to_bear_pct * 100
                        ).toFixed(1)}%`
                      : "--"}
                  </div>
                </div>

                <div className="bg-cyan-500/10 border border-cyan-500/35 rounded-lg px-2 py-1.5">
                  <div className="text-[9.5px] uppercase tracking-wider text-cyan-300 font-semibold">
                    Base
                  </div>
                  <div className="text-sm font-bold text-slate-100">
                    {preview.final_base_pt != null ? fmtPrice(preview.final_base_pt) : "--"}
                  </div>
                  <div className="text-[10px] text-cyan-300">
                    Spot {fmtPrice(preview.current_price)}
                  </div>
                </div>

                <div className="bg-emerald-500/10 border border-emerald-500/25 rounded-lg px-2 py-1.5">
                  <div className="text-[9.5px] uppercase tracking-wider text-emerald-300 font-semibold">
                    Bull
                  </div>
                  <div className="text-sm font-bold text-slate-100">
                    {preview.bull_pt != null ? fmtPrice(preview.bull_pt) : "--"}
                  </div>
                  <div
                    className={`text-[10px] ${
                      preview.upside_to_bull_pct != null && preview.upside_to_bull_pct >= 0
                        ? "text-emerald-300"
                        : "text-rose-300"
                    }`}
                  >
                    {preview.upside_to_bull_pct != null
                      ? `${preview.upside_to_bull_pct >= 0 ? "+" : ""}${(
                          preview.upside_to_bull_pct * 100
                        ).toFixed(1)}%`
                      : "--"}
                  </div>
                </div>
              </div>

              {preview.suggested_entry_low != null && preview.suggested_entry_high != null && (
                <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-2.5 py-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] tabular-nums">
                  <span className="text-slate-400">
                    <InfoTooltip term="hurdle_max_buy" showIcon>
                      Max Buy:
                    </InfoTooltip>{" "}
                    <strong className="text-cyan-300">
                      ≤ {fmtPrice(preview.hurdle_max_buy_price)}
                    </strong>
                    <span className="text-[10px] text-slate-500 ml-1">
                      (Band {fmtPrice(preview.suggested_entry_low)}–
                      {fmtPrice(preview.suggested_entry_high)})
                    </span>
                  </span>
                  <span
                    className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                      preview.hurdle_clears_now
                        ? "bg-emerald-500/20 border border-emerald-500/40 text-emerald-300"
                        : "bg-amber-500/15 border border-amber-500/35 text-amber-300"
                    }`}
                  >
                    {preview.hurdle_clears_now
                      ? "✓ Clears"
                      : preview.hurdle_gap_pct != null
                      ? `Wait ${(preview.hurdle_gap_pct * 100).toFixed(1)}%`
                      : "Wait"}
                  </span>
                </div>
              )}

              {/* Integrated Valuation Football Field */}
              {footballField &&
                preview.bear_pt != null &&
                preview.bull_pt != null &&
                preview.final_base_pt != null && (
                  <div className="pt-2 border-t border-slate-800/80 space-y-2">
                    <div className="relative space-y-2 py-0.5">
                      <div
                        className="pointer-events-none absolute top-0 bottom-0 border-l border-dashed border-slate-300/70 z-10"
                        style={{ left: `${footballField.pct(ctx.current_price)}%` }}
                        title={`Spot ${fmtPrice(ctx.current_price)}`}
                      />
                      <div className="space-y-0.5">
                        <div className="flex items-center justify-between text-[10px] text-slate-400 tabular-nums">
                          <span>Custom Range (Bear–Bull)</span>
                          <span>
                            {fmtPrice(preview.bear_pt)} – {fmtPrice(preview.bull_pt)}
                          </span>
                        </div>
                        <div className="relative h-2.5 rounded-full bg-slate-950 border border-slate-800 overflow-visible">
                          <div
                            className="absolute top-0 bottom-0 rounded-full bg-gradient-to-r from-rose-500/50 via-cyan-400/70 to-emerald-500/60"
                            style={{
                              left: `${footballField.pct(preview.bear_pt)}%`,
                              width: `${Math.max(
                                2,
                                footballField.pct(preview.bull_pt) -
                                  footballField.pct(preview.bear_pt)
                              )}%`,
                            }}
                          />
                          <div
                            className="absolute -top-0.5 w-2 h-3.5 rounded-sm bg-cyan-200 border border-slate-950 shadow"
                            style={{
                              left: `calc(${footballField.pct(preview.final_base_pt)}% - 4px)`,
                            }}
                            title={`Base PT ${fmtPrice(preview.final_base_pt)}`}
                          />
                          {preview.hurdle_max_buy_price != null &&
                            preview.hurdle_max_buy_price > 0 && (
                              <div
                                className="absolute -top-0.5 w-1 h-3.5 bg-emerald-300 rounded-sm"
                                style={{
                                  left: `${footballField.pct(preview.hurdle_max_buy_price)}%`,
                                }}
                                title={`Max Buy ${fmtPrice(preview.hurdle_max_buy_price)}`}
                              />
                            )}
                        </div>
                      </div>

                      {inputs.street_target != null && inputs.street_target > 0 && (
                        <div className="space-y-0.5">
                          <div className="flex items-center justify-between text-[10px] text-slate-400 tabular-nums">
                            <span>
                              Street
                              {ctx.street_analyst_count ? ` (${ctx.street_analyst_count})` : ""}
                            </span>
                            <span>
                              {ctx.street_low && ctx.street_high
                                ? `${fmtPrice(ctx.street_low)} – ${fmtPrice(ctx.street_high)}`
                                : `Mean ${fmtPrice(inputs.street_target)}`}
                            </span>
                          </div>
                          <div className="relative h-2 rounded-full bg-slate-950 border border-slate-800">
                            {ctx.street_low &&
                              ctx.street_high &&
                              ctx.street_high > ctx.street_low && (
                                <div
                                  className="absolute top-0 bottom-0 rounded-full bg-indigo-500/45 border border-indigo-400/50"
                                  style={{
                                    left: `${footballField.pct(ctx.street_low)}%`,
                                    width: `${Math.max(
                                      2,
                                      footballField.pct(ctx.street_high) -
                                        footballField.pct(ctx.street_low)
                                    )}%`,
                                  }}
                                />
                              )}
                            <div
                              className="absolute -top-0.5 w-2 h-3 rounded-sm bg-indigo-200 border border-slate-950"
                              style={{
                                left: `calc(${footballField.pct(inputs.street_target)}% - 4px)`,
                              }}
                              title={`Street Mean ${fmtPrice(inputs.street_target)}`}
                            />
                          </div>
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-1 text-[9.5px] text-slate-500 tabular-nums">
                      <span>{fmtPrice(footballField.lo)}</span>
                      <div className="flex flex-wrap items-center gap-1">
                        {footballField.activeLenses.map((m) => (
                          <span
                            key={m.id}
                            className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300"
                          >
                            {m.label}{" "}
                            <strong className="text-cyan-300">
                              {fmtPrice(m.implied_price)}
                            </strong>
                          </span>
                        ))}
                      </div>
                      <span>{fmtPrice(footballField.hi)}</span>
                    </div>
                  </div>
                )}
            </div>

            {/* 2. ACTIONABLE FLAGS (Promoted High Above the Fold!) */}
            {preview.exceptions.length > 0 && (
              <div className="bg-slate-900/75 border border-slate-800 rounded-xl p-3 space-y-1.5">
                <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-300">
                  Actionable Flags ({preview.exceptions.length})
                </div>
                <div className="space-y-1.5 max-h-60 overflow-y-auto pr-0.5">
                  {preview.exceptions.map((ex) => {
                    const outlierId =
                      typeof ex.action_meta?.outlier_id === "string"
                        ? ex.action_meta.outlier_id
                        : undefined;
                    const outlierLabel =
                      typeof ex.action_meta?.outlier_label === "string"
                        ? ex.action_meta.outlier_label
                        : "Outlier";
                    const hasNormEps = (ctx.metrics.ntm_eps?.candidates ?? []).some(
                      (c) => c.source === "Normalized"
                    );
                    const hasBetterFcf = (ctx.metrics.fcf_per_share?.candidates ?? []).some(
                      (c) => c.source === "NTM" || c.source === "Normalized"
                    );
                    return (
                      <div
                        key={ex.code}
                        className={`px-2.5 py-1.5 rounded-lg border text-[11px] flex flex-wrap items-start justify-between gap-2 ${
                          ex.severity === "error"
                            ? "bg-rose-500/10 border-rose-500/35 text-rose-200"
                            : ex.severity === "warning"
                            ? "bg-amber-500/10 border-amber-500/30 text-amber-200"
                            : "bg-sky-500/10 border-sky-500/30 text-sky-200"
                        }`}
                      >
                        <div className="flex items-start gap-1.5 min-w-0 flex-1">
                          {ex.severity === "info" ? (
                            <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                          ) : (
                            <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                          )}
                          <div>
                            <div className="font-semibold leading-tight">{ex.title}</div>
                            <div className="text-[10.5px] opacity-85 leading-snug">{ex.detail}</div>
                          </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-1 shrink-0">
                          {ex.action_hint === "snap_5y_multiples" && (
                            <button
                              type="button"
                              onClick={() => handleSnapAllMultiples("hist_5y")}
                              className="px-2 py-0.5 rounded bg-slate-900 border border-amber-400/50 text-[10px] font-semibold text-amber-200 hover:bg-slate-800"
                            >
                              Snap 5Y Avg
                            </button>
                          )}
                          {ex.action_hint === "blend_street_optionality" && (
                            <button
                              type="button"
                              onClick={() => {
                                if (inputs.street_target && inputs.street_target > 0) {
                                  setInputs((prev) => {
                                    if (!prev) return prev;
                                    const nextMethods = prev.methods.map((m) =>
                                      m.id === "street_anchor"
                                        ? { ...m, enabled: true, weight: 50 }
                                        : m
                                    );
                                    return { ...prev, methods: nextMethods };
                                  });
                                } else {
                                  void loadSymbol(ctx.symbol, true);
                                }
                              }}
                              disabled={liveRefreshing}
                              className="px-2 py-0.5 rounded bg-slate-900 border border-amber-400/50 text-[10px] font-semibold text-amber-200 hover:bg-slate-800 disabled:opacity-50"
                            >
                              {inputs.street_target && inputs.street_target > 0
                                ? "Blend 50% Street"
                                : "Fetch Street PT"}
                            </button>
                          )}
                          {ex.action_hint === "disable_na_methods" && (
                            <>
                              <button
                                type="button"
                                onClick={() => void loadSymbol(ctx.symbol, true)}
                                disabled={liveRefreshing}
                                className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-cyan-200 hover:bg-slate-800"
                              >
                                Fetch Live
                              </button>
                              <button
                                type="button"
                                onClick={disableUnavailableMethods}
                                className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-slate-200 hover:bg-slate-800"
                              >
                                Hide N/A
                              </button>
                            </>
                          )}
                          {ex.action_hint === "focus_haircut_note" && (
                            <button
                              type="button"
                              onClick={() => haircutNoteRef.current?.focus()}
                              className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-slate-200 hover:bg-slate-800"
                            >
                              Add Note
                            </button>
                          )}
                          {ex.action_hint === "upgrade_fcf_source" && (
                            <button
                              type="button"
                              onClick={handleUpgradeFcfSource}
                              disabled={liveRefreshing}
                              className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-cyan-200 hover:bg-slate-800"
                            >
                              {hasBetterFcf ? "Use NTM / 3Y Norm" : "Fetch True FCF"}
                            </button>
                          )}
                          {ex.action_hint === "switch_fcf_to_ev_sales" && (
                            <button
                              type="button"
                              onClick={handleSwitchFcfToEvSales}
                              className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-amber-200 hover:bg-slate-800"
                            >
                              Use EV/Sales
                            </button>
                          )}
                          {ex.action_hint === "enable_sbc_adjust" && (
                            <button
                              type="button"
                              onClick={() =>
                                setInputs((prev) =>
                                  prev ? { ...prev, subtract_sbc_from_fcf: true } : prev
                                )
                              }
                              className="px-2 py-0.5 rounded bg-slate-900 border border-amber-500/40 text-[10px] font-semibold text-amber-200 hover:bg-slate-800"
                            >
                              Use FCF − SBC
                            </button>
                          )}
                          {ex.action_hint === "drop_outlier_lens" && outlierId && (
                            <button
                              type="button"
                              onClick={() => handleDropOutlierLens(outlierId, outlierLabel)}
                              className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-slate-200 hover:bg-slate-800"
                            >
                              Drop {outlierLabel}
                            </button>
                          )}
                          {ex.action_hint === "tame_extreme_upside" && (
                            <>
                              <button
                                type="button"
                                onClick={handleTameExtremeUpside}
                                className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-amber-200 hover:bg-slate-800"
                              >
                                Apply Haircut
                              </button>
                              {hasNormEps && (
                                <button
                                  type="button"
                                  onClick={handleUseNormEps}
                                  className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-slate-200 hover:bg-slate-800"
                                >
                                  Norm EPS
                                </button>
                              )}
                            </>
                          )}
                          {ex.action_hint === "stage_pullback_or_trim" && (
                            <>
                              <button
                                type="button"
                                onClick={() => void handleStagePullbackAlert()}
                                disabled={stagingPrebuy}
                                className="px-2 py-0.5 rounded bg-slate-900 border border-cyan-500/40 text-[10px] font-semibold text-cyan-200 hover:bg-slate-800 disabled:opacity-50"
                              >
                                {stagingPrebuy ? "Staging..." : "Stage Pullback"}
                              </button>
                              {isOwned && onOpenSwapSimulator && (
                                <button
                                  type="button"
                                  onClick={() => onOpenSwapSimulator({ sellSymbol: ctx.symbol })}
                                  className="px-2 py-0.5 rounded bg-slate-900 border border-indigo-500/40 text-[10px] font-semibold text-indigo-200 hover:bg-slate-800"
                                >
                                  Trim / Swap
                                </button>
                              )}
                            </>
                          )}
                          {ex.action_hint === "apply_archetype" &&
                            (ctx.archetype_presets?.length ?? 0) > 0 && (
                              <button
                                type="button"
                                onClick={() => {
                                  const preset =
                                    ctx.archetype_presets?.find(
                                      (p) => p.key === ctx.detected_archetype_key
                                    ) ?? ctx.archetype_presets?.[0];
                                  if (preset) handleApplyArchetype(preset);
                                }}
                                className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-cyan-200 hover:bg-slate-800"
                              >
                                Re-Apply Preset
                              </button>
                            )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* 3. 3-TAB ANALYSIS SWITCHER (Expectations | 2D Sensitivity | PT Bridge) */}
            <div className="bg-slate-900/75 border border-slate-800 rounded-xl overflow-hidden">
              <div className="grid grid-cols-3 border-b border-slate-800 bg-slate-950/60 text-[11px] font-semibold">
                {(
                  [
                    { key: "expectations" as const, label: "Expectations" },
                    { key: "sensitivity" as const, label: "2D Sensitivity" },
                    { key: "bridge" as const, label: "PT Bridge" },
                  ] as const
                ).map((t) => {
                  const active = rightTab === t.key;
                  return (
                    <button
                      key={t.key}
                      type="button"
                      onClick={() => setRightTab(t.key)}
                      className={`py-2 px-2 transition border-b-2 ${
                        active
                          ? "border-cyan-400 text-cyan-200 bg-cyan-500/10"
                          : "border-transparent text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {t.label}
                    </button>
                  );
                })}
              </div>

              <div className="p-3.5">
                {rightTab === "expectations" && (
                  <div className="space-y-2.5">
                    {preview.expectations && preview.expectations.verdict !== "Unavailable" ? (
                      <>
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-slate-200">
                            <InfoTooltip term="reverse_dcf" showIcon>
                              What&apos;s Priced In
                            </InfoTooltip>
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                              preview.expectations.verdict === "Underpriced Bar"
                                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                : preview.expectations.verdict === "Rich Expectations"
                                ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                                : "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                            }`}
                          >
                            {preview.expectations.verdict}
                          </span>
                        </div>
                        <div className="grid grid-cols-3 gap-2 text-center tabular-nums">
                          <div className="bg-slate-950/70 border border-slate-800/80 rounded-lg px-2 py-2">
                            <div className="text-[9.5px] text-slate-400">Spot vs Base</div>
                            <div className="text-xs font-bold text-slate-100 mt-0.5">
                              {preview.expectations.implied_1y_delta_for_spot_pct != null
                                ? `${preview.expectations.implied_1y_delta_for_spot_pct >= 0 ? "+" : ""}${preview.expectations.implied_1y_delta_for_spot_pct.toFixed(1)}%`
                                : "--"}
                            </div>
                          </div>
                          <div className="bg-slate-950/70 border border-slate-800/80 rounded-lg px-2 py-2">
                            <div className="text-[9.5px] text-slate-400">3Y CAGR Needed</div>
                            <div className="text-xs font-bold text-cyan-300 mt-0.5">
                              {preview.expectations.implied_3y_cagr_for_hurdle_pct != null
                                ? `${preview.expectations.implied_3y_cagr_for_hurdle_pct.toFixed(1)}%`
                                : "--"}
                            </div>
                          </div>
                          <div className="bg-slate-950/70 border border-slate-800/80 rounded-lg px-2 py-2">
                            <div className="text-[9.5px] text-slate-400 truncate">
                              Spot {preview.expectations.primary_lens_label}
                            </div>
                            <div className="text-xs font-bold text-slate-100 mt-0.5">
                              {preview.expectations.implied_exit_multiple != null
                                ? `${preview.expectations.implied_exit_multiple.toFixed(1)}x`
                                : "--"}
                            </div>
                          </div>
                        </div>
                        {preview.expectations.summary && (
                          <p className="text-[11px] text-slate-400 leading-snug">
                            {preview.expectations.summary}
                          </p>
                        )}
                      </>
                    ) : (
                      <div className="text-xs text-slate-400 py-4 text-center">
                        Insufficient active lens inputs to compute implied expectations.
                      </div>
                    )}
                  </div>
                )}

                {rightTab === "sensitivity" && (
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[10.5px] text-slate-400">
                      <span>Click any cell to stage &amp; apply scenario</span>
                      <span>
                        <InfoTooltip term="sensitivity_grid" showIcon>
                          {(inputs.valuation_mode || "multiples") === "dcf_evidence"
                            ? "Rows: g0 Δ (pp) · Cols: Hurdle r Δ (pp)"
                            : "Rows: Metric Δ · Cols: Mult Δ"}
                        </InfoTooltip>
                      </span>
                    </div>
                    {selectedScenario &&
                      (selectedScenario.growthDeltaPct !== 0 ||
                        selectedScenario.multipleDelta !== 0) && (
                        <div className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-indigo-500/15 border border-indigo-400/40 text-[11px] tabular-nums">
                          <span className="text-indigo-100">
                            {(inputs.valuation_mode || "multiples") === "dcf_evidence" ? (
                              <>
                                g0 {selectedScenario.growthDeltaPct >= 0 ? "+" : ""}
                                {selectedScenario.growthDeltaPct}pp, r{" "}
                                {selectedScenario.multipleDelta >= 0 ? "+" : ""}
                                {selectedScenario.multipleDelta}pp
                              </>
                            ) : (
                              <>
                                {selectedScenario.growthDeltaPct >= 0 ? "+" : ""}
                                {selectedScenario.growthDeltaPct}%,{" "}
                                {selectedScenario.multipleDelta >= 0 ? "+" : ""}
                                {selectedScenario.multipleDelta}x
                              </>
                            )}
                            {selectedScenario.pt != null && (
                              <>
                                {" "}
                                → <strong>{fmtPrice(selectedScenario.pt)}</strong>
                              </>
                            )}
                            {selectedScenario.upsidePct != null && (
                              <>
                                {" "}
                                ({selectedScenario.upsidePct >= 0 ? "+" : ""}
                                {(selectedScenario.upsidePct * 100).toFixed(1)}%)
                              </>
                            )}
                          </span>
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={handleApplySensitivityScenario}
                              className="px-2 py-0.5 rounded bg-indigo-500 hover:bg-indigo-400 text-slate-950 font-bold text-[10px]"
                            >
                              Apply
                            </button>
                            <button
                              type="button"
                              onClick={() => setSelectedScenario(null)}
                              className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 text-[10px]"
                            >
                              Clear
                            </button>
                          </div>
                        </div>
                      )}
                    {preview.sensitivity.cells.length > 0 ? (
                      <div className="overflow-x-auto">
                        <table className="w-full border-collapse text-[11px] tabular-nums">
                          <thead>
                            <tr>
                              <th className="p-1 text-left text-slate-500 font-medium">
                                {(inputs.valuation_mode || "multiples") === "dcf_evidence"
                                  ? "g Δ \\ r Δ"
                                  : "Δ \\ Mult"}
                              </th>
                              {preview.sensitivity.multiple_deltas.map((md) => (
                                <th
                                  key={md}
                                  className={`p-1 text-center font-semibold ${
                                    md === 0 ? "text-cyan-300" : "text-slate-400"
                                  }`}
                                >
                                  {(inputs.valuation_mode || "multiples") === "dcf_evidence"
                                    ? md > 0
                                      ? `+${md}pp`
                                      : `${md}pp`
                                    : md > 0
                                    ? `+${md}x`
                                    : `${md}x`}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {preview.sensitivity.cells.map((rowCells, rIdx) => {
                              const gd = preview.sensitivity.growth_deltas[rIdx];
                              return (
                                <tr key={gd}>
                                  <td
                                    className={`p-1 font-semibold ${
                                      gd === 0 ? "text-cyan-300" : "text-slate-400"
                                    }`}
                                  >
                                    {(inputs.valuation_mode || "multiples") === "dcf_evidence"
                                      ? gd > 0
                                        ? `+${gd}pp`
                                        : `${gd}pp`
                                      : gd > 0
                                      ? `+${gd}%`
                                      : `${gd}%`}
                                  </td>
                                  {rowCells.map((cell) => {
                                    const isCenter = gd === 0 && cell.multiple_delta === 0;
                                    const isSelected =
                                      selectedScenario?.growthDeltaPct === gd &&
                                      selectedScenario?.multipleDelta === cell.multiple_delta;
                                    return (
                                      <td key={`${gd}_${cell.multiple_delta}`} className="p-0.5">
                                        <button
                                          type="button"
                                          onClick={() => {
                                            if (isCenter || cell.pt == null) {
                                              setSelectedScenario(null);
                                              return;
                                            }
                                            setSelectedScenario(
                                              isSelected
                                                ? null
                                                : {
                                                    growthDeltaPct: gd,
                                                    multipleDelta: cell.multiple_delta,
                                                    pt: cell.pt,
                                                    upsidePct: cell.upside_pct ?? null,
                                                  }
                                            );
                                          }}
                                          className={`w-full px-1.5 py-1 rounded border text-center leading-tight transition cursor-pointer hover:brightness-110 ${cellZoneCls(
                                            cell.zone,
                                            isCenter
                                          )} ${isSelected ? "ring-2 ring-indigo-400" : ""}`}
                                          title={
                                            cell.upside_pct != null
                                              ? `${(cell.upside_pct * 100).toFixed(1)}% vs spot — click to stage scenario`
                                              : undefined
                                          }
                                        >
                                          <div>{cell.pt != null ? `$${cell.pt.toFixed(0)}` : "--"}</div>
                                        </button>
                                      </td>
                                    );
                                  })}
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <div className="text-xs text-slate-400 py-4 text-center">
                        No sensitivity data available.
                      </div>
                    )}
                  </div>
                )}

                {rightTab === "bridge" && (
                  <div className="space-y-1.5">
                    {preview.waterfall.length > 0 ? (
                      preview.waterfall.map((step, idx) => {
                        const isFinal = step.id === "final_base";
                        const hasNegDelta = (step.delta ?? 0) < 0;
                        return (
                          <div
                            key={step.id}
                            className={`px-2.5 py-1.5 rounded-lg border flex items-center justify-between gap-2 text-xs ${
                              isFinal
                                ? "bg-cyan-500/10 border-cyan-500/35"
                                : "bg-slate-950/60 border-slate-800/90"
                            }`}
                          >
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5">
                                <span className="text-[10px] text-slate-500 font-mono">
                                  {idx + 1}.
                                </span>
                                <span className="font-semibold text-slate-200">{step.label}</span>
                              </div>
                              <div className="text-[10px] text-slate-400 truncate pl-4">
                                {step.note}
                              </div>
                            </div>
                            <div className="text-right shrink-0 tabular-nums">
                              <div className="font-bold text-slate-100">
                                {step.value != null ? fmtPrice(step.value) : "--"}
                              </div>
                              {idx > 0 && step.delta != null && step.delta !== 0 && (
                                <div
                                  className={`text-[10px] ${
                                    hasNegDelta ? "text-amber-300" : "text-emerald-300"
                                  }`}
                                >
                                  {step.delta >= 0 ? "+" : ""}
                                  {fmtPrice(step.delta)} ({step.delta_pct?.toFixed(1)}%)
                                </div>
                              )}
                            </div>
                          </div>
                        );
                      })
                    ) : (
                      <div className="text-xs text-slate-400 py-4 text-center">
                        No waterfall steps available.
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
