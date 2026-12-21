import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowLeftRight,
  ArrowRight,
  ArrowUpRight,
  Check,
  ChevronDown,
  Compass,
  Copy,
  Download,
  ExternalLink,
  FileText,
  Info,
  Printer,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  SlidersHorizontal,
  Sparkles,
  Target,
} from "lucide-react";
import { api } from "../api";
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
  initialSymbol?: string;
  openNonce?: number;
  onSelectStock: (symbol: string) => void;
  onOpenSwapSimulator?: (seed?: Partial<SwapSimulatorSeed>) => void;
  onOpenMacroHorizon?: () => void;
  onPtPublished: () => Promise<void> | void;
}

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
  initialSymbol,
  openNonce,
  onSelectStock,
  onOpenSwapSimulator,
  onOpenMacroHorizon,
  onPtPublished,
}) => {
  const [customList, setCustomList] = useState<PtCustomSummaryItem[]>([]);
  const [auditQueue, setAuditQueue] = useState<PtCalibrationAuditItem[]>([]);
  const [auditOpen, setAuditOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [exportCopied, setExportCopied] = useState(false);
  const exportRef = useRef<HTMLDivElement | null>(null);
  const [macroHorizon, setMacroHorizon] = useState<MacroHorizonResponse | null>(null);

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
  const [statusBanner, setStatusBanner] = useState<{
    tone: "ok" | "err" | "info";
    text: string;
  } | null>(null);

  const haircutNoteRef = useRef<HTMLInputElement | null>(null);
  const searchWrapRef = useRef<HTMLDivElement | null>(null);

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

  const loadSymbol = useCallback(
    async (sym: string, liveRefresh = false) => {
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
    },
    []
  );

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

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (searchWrapRef.current && !searchWrapRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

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

  const preview = useMemo(() => {
    if (!ctx || !inputs) return ctx?.preview ?? null;
    return calculatePtPreviewLocal(
      ctx.current_price,
      inputs,
      ctx.algo_pt?.base_target ?? null,
      ctx.algo_haircut_pct,
      investorProfile?.min_upside_to_base_pct ?? 18,
      investorProfile?.min_asymmetry_rr ?? 1.75
    );
  }, [ctx, inputs, investorProfile]);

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

  const selectedPeerGroup = useMemo(() => {
    if (!ctx || !inputs) return null;
    return (
      ctx.peer_groups.find((pg) => pg.key === inputs.override_group) ??
      ctx.raw_peer_group
    );
  }, [ctx, inputs]);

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
                  target_multiple: Number(Math.max(8, Math.min(42, pg.median_pcf * 1.15)).toFixed(1)),
                };
              }
              if (m.id === "forward_pe") {
                return { ...m, target_multiple: Number(pg.median_pe.toFixed(1)) };
              }
              if (m.id === "ev_ebitda") {
                return { ...m, target_multiple: Number(pg.median_ev_ebitda.toFixed(1)) };
              }
              return m;
            })
          : prev.methods,
      };
    });
  };

  const handlePublish = async () => {
    if (!ctx || !inputs || saving) return;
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
    field: "fcf_per_share" | "ntm_eps" | "ebitda_per_share" | "street_target",
    sourceField: "fcf_source" | "eps_source" | "ebitda_source" | null,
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
    fieldKey: "fcf_per_share" | "ntm_eps" | "ebitda_per_share" | "street_target",
    sourceField: "fcf_source" | "eps_source" | "ebitda_source" | null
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

  return (
    <div className="space-y-4">
      {/* Top Command Bar */}
      <div className="bg-slate-900/95 border border-slate-800 rounded-xl px-3.5 py-2.5 shadow-lg shadow-black/40 flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-cyan-500/15 border border-cyan-500/35 flex items-center justify-center text-cyan-300 shrink-0">
              <Target className="w-4 h-4" />
            </div>

            {/* Ticker Search Picker */}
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
                className="flex items-center bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 w-60 focus-within:border-cyan-500"
              >
                <Search className="w-3.5 h-3.5 text-slate-400 mr-2 shrink-0" />
                <input
                  type="text"
                  value={searchQuery}
                  onFocus={() => setSearchOpen(true)}
                  onChange={(e) => {
                    setSearchQuery(e.target.value);
                    setSearchOpen(true);
                  }}
                  placeholder={`Load ticker (${ctx?.symbol || selectedSymbol})...`}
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
                        <div className="text-[11px] text-slate-400 truncate">{s.name || s.sector}</div>
                      </div>
                      <div className="text-right shrink-0 tabular-nums">
                        <div className="text-xs text-slate-200">{fmtPrice(s.price)}</div>
                        {s.model_base_target != null && (
                          <div className="text-[10px] text-indigo-300">PT {fmtPrice(s.model_base_target)}</div>
                        )}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Right Header Controls */}
          <div className="flex flex-wrap items-center gap-2">
            {ctx && (
              <>
                <div className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs flex items-center gap-2">
                  <span className="font-bold text-slate-100">{ctx.symbol}</span>
                  <span className="text-slate-400 tabular-nums">{fmtPrice(ctx.current_price)}</span>
                  {ctx.algo_pt?.base_target != null && (
                    <span className="text-[11px] text-slate-400 tabular-nums border-l border-slate-800 pl-2">
                      Algo PT:{" "}
                      <span className="text-slate-200 font-semibold">
                        {fmtPrice(ctx.algo_pt.base_target)}
                      </span>
                    </span>
                  )}
                </div>

                {ctx.is_custom_published ? (
                  <span className="px-2 py-1 rounded-lg text-[11px] font-semibold bg-indigo-500/20 border border-indigo-500/45 text-indigo-300">
                    Custom PT Published
                  </span>
                ) : (
                  <span className="px-2 py-1 rounded-lg text-[11px] font-medium bg-slate-800 border border-slate-700 text-slate-300">
                    Algo PT Active
                  </span>
                )}

                <button
                  type="button"
                  onClick={() => void loadSymbol(ctx.symbol, true)}
                  disabled={liveRefreshing || loading}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 flex items-center gap-1.5 transition disabled:opacity-50"
                  title="Pull live Yahoo FCF, EBITDA, Net Debt, and Analyst Targets"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${liveRefreshing ? "animate-spin text-cyan-400" : ""}`} />
                  {liveRefreshing ? "Fetching..." : "Fetch Live Fundamentals"}
                </button>

                {onOpenSwapSimulator && (
                  <button
                    type="button"
                    onClick={() => onOpenSwapSimulator({ buySymbol: ctx.symbol })}
                    className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/40 text-indigo-200 flex items-center gap-1 transition"
                    title={`Simulate swapping or trimming an existing holding into ${ctx.symbol}`}
                  >
                    <ArrowLeftRight className="w-3.5 h-3.5" />
                    Simulate Swap
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => onSelectStock(ctx.symbol)}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-800/70 hover:bg-slate-800 border border-slate-700/80 text-slate-300 flex items-center gap-1 transition"
                >
                  Stock Detail
                  <ExternalLink className="w-3 h-3" />
                </button>

                {inputs && preview && (
                  <div className="relative" ref={exportRef}>
                    <button
                      type="button"
                      onClick={() => setExportOpen((v) => !v)}
                      className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-800/70 hover:bg-slate-800 border border-slate-700/80 text-slate-200 flex items-center gap-1 transition"
                      title="Export Target Lock Brief"
                    >
                      <FileText className="w-3.5 h-3.5 text-cyan-400" />
                      {exportCopied ? "Copied!" : "Export"}
                      <ChevronDown className="w-3 h-3 text-slate-400" />
                    </button>
                    {exportOpen && (
                      <div className="absolute right-0 mt-1.5 w-52 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl p-1.5 z-40 space-y-0.5 text-xs">
                        <button
                          type="button"
                          onClick={() => {
                            setExportOpen(false);
                            downloadTextFile(
                              `${ctx.symbol}-target-lock.md`,
                              buildTargetLockMarkdown(ctx, inputs, preview)
                            );
                          }}
                          className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800 font-medium"
                        >
                          <Download className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                          Download Target Lock (.md)
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setExportOpen(false);
                            void copyTextToClipboard(buildTargetLockMarkdown(ctx, inputs, preview)).then(
                              (ok) => {
                                if (ok) {
                                  setExportCopied(true);
                                  window.setTimeout(() => setExportCopied(false), 1800);
                                }
                              }
                            );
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
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </div>

        {/* Published Custom PTs & Calibration Queue Switcher Strips */}
        {(customList.length > 0 || auditQueue.length > 0) && (
          <div className="space-y-1.5 pt-2 border-t border-slate-800/80">
            <div className="flex flex-wrap items-center gap-1.5">
              {customList.length > 0 && (
                <>
                  <span className="text-[11px] text-slate-400 font-medium mr-1">
                    Published Custom PTs ({customList.length}):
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
                        onClick={() => void loadSymbol(item.symbol, false)}
                        className={`px-2 py-0.5 rounded-md text-[11px] border transition flex items-center gap-1.5 tabular-nums ${
                          active
                            ? "bg-indigo-500/25 border-indigo-400/60 text-indigo-200 font-semibold"
                            : "bg-slate-950/70 border-slate-800 text-slate-300 hover:border-slate-700"
                        }`}
                      >
                        <span>{item.symbol}</span>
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
                </>
              )}

              {auditQueue.length > 0 && (
                <button
                  type="button"
                  onClick={() => setAuditOpen((v) => !v)}
                  className={`ml-auto px-2 py-0.5 rounded-md text-[11px] border transition flex items-center gap-1 tabular-nums ${
                    auditOpen
                      ? "bg-amber-500/20 border-amber-400/50 text-amber-200 font-semibold"
                      : "bg-amber-500/10 border-amber-500/30 text-amber-300 hover:border-amber-400/50"
                  }`}
                  title="Portfolio & Antechamber tickers with wide Street divergence, stale Custom PTs, or missing PTs"
                >
                  <AlertTriangle className="w-3 h-3" />
                  Calibration Queue ({auditQueue.length})
                </button>
              )}
            </div>

            {auditOpen && auditQueue.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-1">
                {auditQueue.map((item) => {
                  const active = ctx?.symbol === item.symbol;
                  return (
                    <button
                      key={item.symbol}
                      type="button"
                      onClick={() => void loadSymbol(item.symbol, false)}
                      title={item.summary}
                      className={`px-2 py-0.5 rounded-md text-[11px] border transition flex items-center gap-1.5 tabular-nums ${
                        active
                          ? "bg-amber-500/25 border-amber-400 text-amber-100 font-semibold"
                          : "bg-slate-950/80 border-amber-500/25 text-slate-200 hover:border-amber-400/50"
                      }`}
                    >
                      <span className="font-bold">{item.symbol}</span>
                      {item.in_portfolio && (
                        <span className="text-[9.5px] px-1 rounded bg-slate-800 text-cyan-300">PORT</span>
                      )}
                      {item.in_prebuy && (
                        <span className="text-[9.5px] px-1 rounded bg-slate-800 text-emerald-300">PRE</span>
                      )}
                      <span className="text-[10px] text-amber-300">{item.summary}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {ctx && macroContext && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2.5 tabular-nums">
            <span className="inline-flex items-center gap-1.5 font-bold text-slate-200">
              <Compass className="w-3.5 h-3.5 text-cyan-400" />
              Macro Regime:
            </span>
            <span className="px-2 py-0.5 rounded-full border border-cyan-500/40 bg-cyan-500/12 text-[11px] font-bold text-cyan-200">
              {macroContext.quadrant} {macroContext.score >= 0 ? `+${macroContext.score}` : macroContext.score}
            </span>
            <span
              className={`px-2 py-0.5 rounded border text-[10.5px] font-semibold ${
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
            <span className="text-[11px] text-slate-300">
              Buy Hurdle{" "}
              <strong>
                {macroContext.baseHurdle.toFixed(0)}% → {macroContext.adjHurdle.toFixed(0)}%
              </strong>
              {macroContext.liveUpsidePct != null && (
                <span
                  className={`ml-1.5 font-semibold ${
                    macroContext.meetsHurdle ? "text-emerald-300" : "text-amber-300"
                  }`}
                >
                  {macroContext.meetsHurdle
                    ? `✓ +${macroContext.liveUpsidePct.toFixed(1)}% clears`
                    : `(${macroContext.liveUpsidePct >= 0 ? "+" : ""}${macroContext.liveUpsidePct.toFixed(1)}% vs ${macroContext.adjHurdle.toFixed(0)}%)`}
                </span>
              )}
            </span>
            <span className="text-[11px] text-slate-400">
              Tranche {Math.round(macroContext.trancheModifier * 100)}%
            </span>
          </div>
          <div className="flex items-center gap-2.5">
            <span className="text-[10px] text-slate-500">Advisory only</span>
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
        </div>
      )}

      {statusBanner && (
        <div
          className={`px-3.5 py-2 rounded-lg border text-xs flex items-center justify-between ${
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
          {/* LEFT COLUMN: Inputs, Peer Override, Fallbacks, Methods */}
          <div className="xl:col-span-7 space-y-4">
            {/* 1. Peer Classification & Haircut Controls */}
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <SlidersHorizontal className="w-4 h-4 text-cyan-400" />
                  <h2 className="text-sm font-bold text-slate-100">
                    1. Archetype, Peer Challenge &amp; Haircuts
                  </h2>
                </div>
                <div className="text-[11px] text-slate-400">
                  Raw SIC:{" "}
                  <span className="text-slate-200 font-medium">
                    {ctx.sector || "N/A"} / {ctx.industry || "N/A"}
                  </span>
                  {ctx.cycle_risk_level && (
                    <span className="ml-2 px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
                      {ctx.cycle_risk_level} Cycle
                    </span>
                  )}
                </div>
              </div>

              {(ctx.archetype_presets?.length ?? 0) > 0 && (
                <div
                  className="flex flex-wrap items-center gap-1.5 text-[11px]"
                  title={ctx.detected_archetype_reason || ""}
                >
                  <span className="text-slate-400 mr-0.5">Archetype:</span>
                  {ctx.archetype_presets?.map((preset) => {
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
                          <span className="px-1 rounded bg-cyan-500/20 text-[9px] uppercase text-cyan-300">
                            Auto
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
                <div className="md:col-span-7">
                  <label className="block text-[11px] text-slate-400 mb-1">
                    Peer Valuation Benchmark Override
                  </label>
                  <select
                    value={inputs.override_group || ctx.raw_peer_group.key}
                    onChange={(e) => handleSelectPeerGroup(e.target.value, true)}
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-cyan-500"
                  >
                    {!ctx.peer_groups.some((p) => p.key === ctx.raw_peer_group.key) && (
                      <option value={ctx.raw_peer_group.key}>
                        {ctx.raw_peer_group.label} · {ctx.raw_peer_group.median_pe.toFixed(1)}x P/E
                      </option>
                    )}
                    {ctx.peer_groups.map((pg) => (
                      <option key={pg.key} value={pg.key}>
                        {pg.label} ({pg.count}) · {pg.median_pe.toFixed(1)}x P/E ·{" "}
                        {pg.median_pcf.toFixed(1)}x P/CF · {pg.median_ev_ebitda.toFixed(1)}x EV/EBITDA
                      </option>
                    ))}
                  </select>
                </div>
                <div className="md:col-span-5 flex items-center justify-between gap-2 bg-slate-950/70 border border-slate-800 rounded-lg px-2.5 py-1.5 text-[11px] tabular-nums">
                  <div>
                    <span className="text-slate-400">Peer P/E:</span>{" "}
                    <span className="text-slate-100 font-semibold">
                      {selectedPeerGroup?.median_pe.toFixed(1)}x
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">P/CF:</span>{" "}
                    <span className="text-slate-100 font-semibold">
                      {selectedPeerGroup?.median_pcf.toFixed(1)}x
                    </span>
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
                    title="Re-apply peer multiples to the 3 multiple lenses"
                  >
                    Apply
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
                <div className="bg-slate-950/60 border border-slate-800/90 rounded-lg p-2.5 space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-slate-300 font-medium">
                      Sector / Cyclical Haircut
                    </span>
                    <div className="flex items-center gap-1.5">
                      <span className="font-bold text-amber-300 tabular-nums">
                        -{inputs.cyclical_haircut_pct.toFixed(1)}%
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setInputs((p) => (p ? { ...p, cyclical_haircut_pct: 0 } : p))
                        }
                        className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300"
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
                          className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300"
                        >
                          Algo ({ctx.algo_haircut_pct.toFixed(0)}%)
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

                <div className="bg-slate-950/60 border border-slate-800/90 rounded-lg p-2.5 space-y-1.5">
                  <div className="flex items-center justify-between text-xs gap-1.5">
                    <span className="text-slate-300 font-medium">Margin-of-Safety Buffer</span>
                    <div className="flex items-center gap-1.5">
                      {(ctx.macro_mos_suggested_pct ?? 0) > 0 && (
                        <button
                          type="button"
                          onClick={() =>
                            setInputs((p) =>
                              p ? { ...p, mos_discount_pct: ctx.macro_mos_suggested_pct ?? 0 } : p
                            )
                          }
                          title={ctx.macro_mos_reason || "Apply Macro Horizon MOS suggestion"}
                          className="px-1.5 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-[10px] text-cyan-300 font-semibold"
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
              </div>

              <div>
                <input
                  ref={haircutNoteRef}
                  type="text"
                  value={inputs.haircut_note}
                  onChange={(e) =>
                    setInputs((p) => (p ? { ...p, haircut_note: e.target.value } : p))
                  }
                  placeholder="1-line rationale for peer override or cyclical haircut waiver (e.g. Secular AI switching demand, not commodity cycle)..."
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-cyan-500"
                />
              </div>
            </div>

            {/* 2. Input Fallback Cascade */}
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-bold text-slate-100">
                  2. Input Fallback Cascade & Overrides
                </h2>
                <span className="text-[11px] text-slate-400">
                  Per-share basis · auto-cascades NTM → TTM → Normalized
                </span>
              </div>

              <div className="divide-y divide-slate-800/80 border border-slate-800 rounded-lg overflow-hidden bg-slate-950/50">
                {(
                  [
                    {
                      key: "fcf_per_share" as const,
                      sourceKey: "fcf_source" as const,
                      label: "Free Cash Flow / sh",
                      val: inputs.fcf_per_share,
                      source: inputs.fcf_source,
                      meta: ctx.metrics.fcf_per_share,
                    },
                    {
                      key: "ntm_eps" as const,
                      sourceKey: "eps_source" as const,
                      label: "Forward / Norm EPS",
                      val: inputs.ntm_eps,
                      source: inputs.eps_source,
                      meta: ctx.metrics.ntm_eps,
                    },
                    {
                      key: "ebitda_per_share" as const,
                      sourceKey: "ebitda_source" as const,
                      label: "EBITDA / share",
                      val: inputs.ebitda_per_share,
                      source: inputs.ebitda_source,
                      meta: ctx.metrics.ebitda_per_share,
                    },
                    {
                      key: "street_target" as const,
                      sourceKey: null,
                      label: "Wall Street Mean PT",
                      val: inputs.street_target,
                      source:
                        inputs.street_target != null && inputs.street_target > 0
                          ? ctx.metrics.street_target?.value === inputs.street_target
                            ? "Street Consensus"
                            : "Manual Override"
                          : "Unavailable",
                      meta: ctx.metrics.street_target,
                    },
                  ] as const
                ).map((row) => {
                  const cands = row.meta?.candidates ?? [];
                  return (
                    <div
                      key={row.key}
                      className="px-3 py-2 grid grid-cols-1 md:grid-cols-12 gap-2 items-center"
                    >
                      <div className="md:col-span-4">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-semibold text-slate-200">{row.label}</span>
                          <span
                            className={`text-[10px] px-1.5 py-0.5 rounded border font-medium ${sourceBadgeCls(
                              row.source
                            )}`}
                          >
                            {row.source}
                          </span>
                        </div>
                        {row.meta?.note && (
                          <div className="text-[10px] text-slate-500 mt-0.5 truncate">
                            {row.meta.note}
                          </div>
                        )}
                      </div>

                      <div className="md:col-span-5 flex flex-wrap items-center gap-1">
                        {cands.slice(0, 3).map((c) => {
                          const isSel =
                            row.val != null && Math.abs(row.val - c.value) < 0.005;
                          return (
                            <button
                              key={c.label}
                              type="button"
                              onClick={() =>
                                setInputs((prev) =>
                                  prev
                                    ? {
                                        ...prev,
                                        [row.key]: c.value,
                                        ...(row.sourceKey
                                          ? { [row.sourceKey]: c.source }
                                          : {}),
                                      }
                                    : prev
                                )
                              }
                              title={c.note}
                              className={`px-1.5 py-0.5 rounded text-[10px] border transition tabular-nums ${
                                isSel
                                  ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200 font-semibold"
                                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                              }`}
                            >
                              {c.label}
                            </button>
                          );
                        })}
                      </div>

                      <div className="md:col-span-3 flex items-center justify-end gap-1.5">
                        <div className="flex items-center bg-slate-900 border border-slate-700 rounded-md px-2 py-1 w-24 focus-within:border-cyan-500">
                          <span className="text-[11px] text-slate-500 mr-1">$</span>
                          <input
                            type="number"
                            step="0.01"
                            value={row.val ?? ""}
                            onChange={(e) =>
                              handleMetricOverride(row.key, row.sourceKey, e.target.value)
                            }
                            placeholder="N/A"
                            className="bg-transparent text-xs text-slate-100 tabular-nums w-full focus:outline-none text-right"
                          />
                        </div>
                        <button
                          type="button"
                          onClick={() => restoreMetricDefault(row.key, row.sourceKey)}
                          title="Reset to auto-cascaded value"
                          className="p-1 rounded text-slate-500 hover:text-slate-200 hover:bg-slate-800"
                        >
                          <RotateCcw className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  );
                })}

                {/* Net Debt / Share row */}
                <div className="px-3 py-2 grid grid-cols-1 md:grid-cols-12 gap-2 items-center bg-slate-950/80">
                  <div className="md:col-span-6">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-medium text-slate-300">
                        Net Debt / share (for EV/EBITDA)
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-400">
                        {ctx.net_debt_source}
                      </span>
                    </div>
                  </div>
                  <div className="md:col-span-6 flex items-center justify-end gap-1.5">
                    <span className="text-[10px] text-slate-500">(negative = net cash)</span>
                    <div className="flex items-center bg-slate-900 border border-slate-700 rounded-md px-2 py-1 w-24 focus-within:border-cyan-500">
                      <span className="text-[11px] text-slate-500 mr-1">$</span>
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
              </div>
            </div>

            {/* 3. Multi-Method Weighted Blend */}
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-bold text-slate-100">
                  3. Valuation Methods & Weighting Blend
                </h2>
                <span className="text-[11px] text-slate-400">
                  Unavailable lenses auto-reweight to 100% across active methods
                </span>
              </div>

              <div className="space-y-2.5">
                {inputs.methods.map((m, idx) => {
                  const res = preview.methods.find((r) => r.id === m.id);
                  const isStreet = m.id === "street_anchor";
                  return (
                    <div
                      key={m.id}
                      className={`border rounded-lg p-3 transition ${
                        m.enabled && res?.available
                          ? "bg-slate-950/70 border-slate-800"
                          : "bg-slate-950/35 border-slate-800/50 opacity-75"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2.5">
                          <input
                            type="checkbox"
                            checked={m.enabled}
                            onChange={(e) => {
                              const checked = e.target.checked;
                              setInputs((prev) =>
                                prev
                                  ? {
                                      ...prev,
                                      methods: prev.methods.map((item, i) =>
                                        i === idx ? { ...item, enabled: checked } : item
                                      ),
                                    }
                                  : prev
                              );
                            }}
                            className="rounded border-slate-600 bg-slate-900 text-cyan-500 focus:ring-0"
                          />
                          <div>
                            <div className="flex items-center gap-2">
                              <span className="text-xs font-bold text-slate-100">{m.label}</span>
                              {res && (
                                <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 tabular-nums">
                                  Eff Wt: {res.effective_weight_pct.toFixed(1)}%
                                </span>
                              )}
                            </div>
                            <div className="text-[11px] text-slate-400">
                              {res?.available ? res.formula_text : res?.unavailable_reason || "Disabled"}
                            </div>
                          </div>
                        </div>

                        <div className="text-right tabular-nums">
                          {res?.available && res.implied_price != null ? (
                            <div className="text-sm font-bold text-cyan-300">
                              {fmtPrice(res.implied_price)}
                            </div>
                          ) : (
                            <div className="text-xs font-semibold text-amber-400">N/A</div>
                          )}
                        </div>
                      </div>

                      <div className="mt-2.5 grid grid-cols-1 sm:grid-cols-12 gap-3 items-center">
                        <div className="sm:col-span-7 flex items-center gap-2">
                          <span className="text-[11px] text-slate-400 w-16 shrink-0">
                            Weight {m.weight.toFixed(0)}%
                          </span>
                          <input
                            type="range"
                            min={0}
                            max={100}
                            step={5}
                            disabled={!m.enabled}
                            value={m.weight}
                            onChange={(e) => {
                              const w = Number(e.target.value);
                              setInputs((prev) =>
                                prev
                                  ? {
                                      ...prev,
                                      methods: prev.methods.map((item, i) =>
                                        i === idx ? { ...item, weight: w } : item
                                      ),
                                    }
                                  : prev
                              );
                            }}
                            className="w-full accent-cyan-400"
                          />
                        </div>

                        {!isStreet && (
                          <div className="sm:col-span-5 flex items-center justify-end gap-1.5">
                            <span className="text-[11px] text-slate-400">Target Mult:</span>
                            <div className="flex items-center bg-slate-900 border border-slate-700 rounded-md px-2 py-1 w-24 focus-within:border-cyan-500">
                              <input
                                type="number"
                                step="0.5"
                                min="3"
                                max="80"
                                disabled={!m.enabled}
                                value={m.target_multiple ?? ""}
                                onChange={(e) => {
                                  const mult = Number(e.target.value);
                                  if (Number.isNaN(mult)) return;
                                  setInputs((prev) =>
                                    prev
                                      ? {
                                          ...prev,
                                          methods: prev.methods.map((item, i) =>
                                            i === idx ? { ...item, target_multiple: mult } : item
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
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Bear / Bull Spreads */}
              <div className="pt-2 border-t border-slate-800/80 grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="bg-slate-950/60 border border-slate-800 rounded-lg px-3 py-2 flex items-center justify-between gap-2">
                  <div>
                    <div className="text-[11px] text-slate-400">Bear Case Spread</div>
                    <div className="text-xs font-semibold text-rose-300 tabular-nums">
                      -{inputs.bear_spread_pct.toFixed(0)}% vs Base
                    </div>
                  </div>
                  <input
                    type="range"
                    min={8}
                    max={45}
                    step={1}
                    value={inputs.bear_spread_pct}
                    onChange={(e) =>
                      setInputs((p) =>
                        p ? { ...p, bear_spread_pct: Number(e.target.value), manual_bear_pt: null } : p
                      )
                    }
                    className="w-28 accent-rose-400"
                  />
                </div>
                <div className="bg-slate-950/60 border border-slate-800 rounded-lg px-3 py-2 flex items-center justify-between gap-2">
                  <div>
                    <div className="text-[11px] text-slate-400">Bull Case Spread</div>
                    <div className="text-xs font-semibold text-emerald-300 tabular-nums">
                      +{inputs.bull_spread_pct.toFixed(0)}% vs Base
                    </div>
                  </div>
                  <input
                    type="range"
                    min={10}
                    max={60}
                    step={1}
                    value={inputs.bull_spread_pct}
                    onChange={(e) =>
                      setInputs((p) =>
                        p ? { ...p, bull_spread_pct: Number(e.target.value), manual_bull_pt: null } : p
                      )
                    }
                    className="w-28 accent-emerald-400"
                  />
                </div>
              </div>
            </div>
          </div>

          {/* RIGHT COLUMN: Live Output, Waterfall, Guardrails, Sensitivity, Publish */}
          <div className="xl:col-span-5 space-y-4 xl:sticky xl:top-4">
            {/* Hero Bear / Base / Bull Card */}
            <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-cyan-300 font-semibold">
                    Custom Base Price Target
                  </div>
                  <div className="flex items-baseline gap-2.5 mt-0.5 tabular-nums">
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

                <div className="text-right tabular-nums space-y-0.5">
                  <div className="text-[11px] text-slate-400">
                    Asymmetry R/R:{" "}
                    <span className="text-slate-100 font-bold">
                      {preview.asymmetry_rr != null ? `${preview.asymmetry_rr.toFixed(2)}x` : "N/A"}
                    </span>
                  </div>
                  {preview.vs_algo_pct != null && ctx.algo_pt?.base_target != null && (
                    <div className="text-[11px] text-slate-400">
                      vs Algo ({fmtPrice(ctx.algo_pt.base_target)}):{" "}
                      <span className="text-indigo-300 font-semibold">
                        {preview.vs_algo_pct >= 0 ? "+" : ""}
                        {(preview.vs_algo_pct * 100).toFixed(1)}%
                      </span>
                    </div>
                  )}
                  {preview.vs_street_pct != null && (
                    <div className="text-[11px] text-slate-400">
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
                <div className="bg-rose-500/10 border border-rose-500/25 rounded-lg px-2 py-2">
                  <div className="text-[10px] uppercase tracking-wider text-rose-300 font-semibold">
                    Bear Case
                  </div>
                  <div className="text-sm font-bold text-slate-100 mt-0.5">
                    {preview.bear_pt != null ? fmtPrice(preview.bear_pt) : "--"}
                  </div>
                  <div className="text-[10px] text-rose-300">
                    {preview.downside_to_bear_pct != null
                      ? `${(preview.downside_to_bear_pct * 100).toFixed(1)}%`
                      : "--"}
                  </div>
                </div>

                <div className="bg-cyan-500/10 border border-cyan-500/35 rounded-lg px-2 py-2">
                  <div className="text-[10px] uppercase tracking-wider text-cyan-300 font-semibold">
                    Base Case
                  </div>
                  <div className="text-sm font-bold text-slate-100 mt-0.5">
                    {preview.final_base_pt != null ? fmtPrice(preview.final_base_pt) : "--"}
                  </div>
                  <div className="text-[10px] text-cyan-300">
                    Spot {fmtPrice(preview.current_price)}
                  </div>
                </div>

                <div className="bg-emerald-500/10 border border-emerald-500/25 rounded-lg px-2 py-2">
                  <div className="text-[10px] uppercase tracking-wider text-emerald-300 font-semibold">
                    Bull Case
                  </div>
                  <div className="text-sm font-bold text-slate-100 mt-0.5">
                    {preview.bull_pt != null ? fmtPrice(preview.bull_pt) : "--"}
                  </div>
                  <div className="text-[10px] text-emerald-300">
                    {preview.upside_to_bull_pct != null
                      ? `+${(preview.upside_to_bull_pct * 100).toFixed(1)}%`
                      : "--"}
                  </div>
                </div>
              </div>

              {preview.suggested_entry_low != null && preview.suggested_entry_high != null && (
                <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2 space-y-1 text-xs tabular-nums">
                  {preview.hurdle_max_buy_price != null && (
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-slate-400">
                        Playbook Max Buy (
                        {preview.hurdle_limiting_factor === "rr"
                          ? `${preview.hurdle_min_rr ?? 1.75}x R/R cap`
                          : preview.hurdle_limiting_factor === "both"
                          ? "Upside & R/R"
                          : `+${(preview.hurdle_min_upside_pct ?? 18).toFixed(0)}% upside cap`}
                        )
                      </span>
                      <div className="flex items-center gap-1.5">
                        <span className="font-bold text-cyan-300">
                          ≤ {fmtPrice(preview.hurdle_max_buy_price)}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                            preview.hurdle_clears_now
                              ? "bg-emerald-500/20 border border-emerald-500/40 text-emerald-300"
                              : "bg-amber-500/15 border border-amber-500/35 text-amber-300"
                          }`}
                        >
                          {preview.hurdle_clears_now
                            ? "✓ Spot Clears"
                            : preview.hurdle_gap_pct != null
                            ? `Wait ${(preview.hurdle_gap_pct * 100).toFixed(1)}%`
                            : "Wait"}
                        </span>
                      </div>
                    </div>
                  )}
                  <div className="flex items-center justify-between">
                    <span className="text-slate-400">Pullback Pre-Buy Band</span>
                    <span className="font-semibold text-emerald-300">
                      {fmtPrice(preview.suggested_entry_low)} – {fmtPrice(preview.suggested_entry_high)}
                    </span>
                  </div>
                </div>
              )}
            </div>

            {/* PT Waterfall */}
            {preview.waterfall.length > 0 && (
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2.5">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                  PT Bridge Waterfall
                </h3>
                <div className="space-y-1.5">
                  {preview.waterfall.map((step, idx) => {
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
                            <span className="text-[10px] text-slate-500 font-mono">{idx + 1}.</span>
                            <span className="font-semibold text-slate-200">{step.label}</span>
                          </div>
                          <div className="text-[10px] text-slate-400 truncate pl-4">{step.note}</div>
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
                  })}
                </div>
              </div>
            )}

            {/* Exception & Guardrail Log */}
            {preview.exceptions.length > 0 && (
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                  Exceptions & Audit Log ({preview.exceptions.length})
                </h3>
                <div className="space-y-1.5">
                  {preview.exceptions.map((ex) => (
                    <div
                      key={ex.code}
                      className={`px-2.5 py-2 rounded-lg border text-xs flex items-start justify-between gap-2 ${
                        ex.severity === "error"
                          ? "bg-rose-500/10 border-rose-500/35 text-rose-200"
                          : ex.severity === "warning"
                          ? "bg-amber-500/10 border-amber-500/30 text-amber-200"
                          : "bg-sky-500/10 border-sky-500/30 text-sky-200"
                      }`}
                    >
                      <div className="flex items-start gap-2 min-w-0">
                        {ex.severity === "info" ? (
                          <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        ) : (
                          <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                        )}
                        <div>
                          <div className="font-semibold">{ex.title}</div>
                          <div className="text-[11px] opacity-85">{ex.detail}</div>
                        </div>
                      </div>
                      {ex.action_hint === "disable_na_methods" && (
                        <button
                          type="button"
                          onClick={disableUnavailableMethods}
                          className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-slate-200 shrink-0 hover:bg-slate-800"
                        >
                          Hide N/A
                        </button>
                      )}
                      {ex.action_hint === "focus_haircut_note" && (
                        <button
                          type="button"
                          onClick={() => haircutNoteRef.current?.focus()}
                          className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-semibold text-slate-200 shrink-0 hover:bg-slate-800"
                        >
                          Add Note
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* 2D Sensitivity Matrix */}
            {preview.sensitivity.cells.length > 0 && (
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2.5">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                    2D Sensitivity Matrix
                  </h3>
                  <span className="text-[10px] text-slate-400">
                    Metric Growth Δ (rows) × Multiple Δ (cols)
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-[11px] tabular-nums">
                    <thead>
                      <tr>
                        <th className="p-1 text-left text-slate-500 font-medium">FCF/EPS \ Mult</th>
                        {preview.sensitivity.multiple_deltas.map((md) => (
                          <th
                            key={md}
                            className={`p-1 text-center font-semibold ${
                              md === 0 ? "text-cyan-300" : "text-slate-400"
                            }`}
                          >
                            {md > 0 ? `+${md}x` : `${md}x`}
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
                              {gd > 0 ? `+${gd}%` : `${gd}%`}
                            </td>
                            {rowCells.map((cell) => {
                              const isCenter = gd === 0 && cell.multiple_delta === 0;
                              return (
                                <td key={`${gd}_${cell.multiple_delta}`} className="p-0.5">
                                  <div
                                    className={`px-1.5 py-1 rounded border text-center leading-tight ${cellZoneCls(
                                      cell.zone,
                                      isCenter
                                    )}`}
                                    title={
                                      cell.upside_pct != null
                                        ? `${(cell.upside_pct * 100).toFixed(1)}% vs spot`
                                        : undefined
                                    }
                                  >
                                    <div>{cell.pt != null ? `$${cell.pt.toFixed(0)}` : "--"}</div>
                                  </div>
                                </td>
                              );
                            })}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Thesis Note & Publish Actions */}
            <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-4 space-y-3">
              <div>
                <label className="block text-[11px] uppercase tracking-wider text-slate-400 font-semibold mb-1">
                  Valuation Thesis Note
                </label>
                <textarea
                  rows={2}
                  value={inputs.thesis_note}
                  onChange={(e) =>
                    setInputs((p) => (p ? { ...p, thesis_note: e.target.value } : p))
                  }
                  placeholder="Optional conviction note saved with this Custom PT (visible on Stock Detail)..."
                  className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-500 resize-none"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                {ctx.is_custom_published ? (
                  <button
                    type="button"
                    onClick={() => void handleResetToAlgo()}
                    disabled={resetting || saving}
                    className="px-3 py-2 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 flex items-center gap-1.5 transition disabled:opacity-50"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    {resetting ? "Resetting..." : "Reset to Algo"}
                  </button>
                ) : (
                  <div className="text-[11px] text-slate-400 flex items-center gap-1">
                    <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                    Publishing replaces Algo PT across Alpha
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => void handlePublish()}
                  disabled={saving || resetting || preview.final_base_pt == null}
                  className="px-4 py-2 rounded-lg text-xs font-bold bg-gradient-to-r from-cyan-500 to-emerald-500 hover:from-cyan-400 hover:to-emerald-400 text-slate-950 flex items-center gap-1.5 transition disabled:opacity-50 shadow-lg shadow-cyan-500/10"
                >
                  {saving ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      Publishing...
                    </>
                  ) : ctx.is_custom_published ? (
                    <>
                      <Check className="w-3.5 h-3.5" />
                      Update Published PT
                    </>
                  ) : (
                    <>
                      <Save className="w-3.5 h-3.5" />
                      Publish Custom PT to Alpha
                      <ArrowRight className="w-3.5 h-3.5" />
                    </>
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
