import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  Lock,
  Plus,
  Printer,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Undo2,
} from "lucide-react";
import { api } from "../api";
import type {
  InvestorProfileSettings,
  PriceTargetEvidenceItem,
  PriceTargetHistoryPoint,
  PriceTargetModel,
  PtBuilderContextResponse,
  PtBuilderInputs,
  PtDcfInputs,
  PtSotpSegment,
  PtValuationMode,
  StockSummary,
} from "../types";
import { fmtPct, fmtPrice } from "../utils/format";
import { calculatePtPreviewLocal } from "../utils/ptBuilderMath";
import {
  buildTargetLockMarkdown,
  copyTextToClipboard,
  downloadTextFile,
  openPrintableBrief,
} from "../utils/researchBriefExport";
import { PriceTargetCard } from "./PriceTargetCard";

interface Props {
  symbol: string;
  stock: StockSummary;
  priceTarget?: PriceTargetModel | null;
  targetHistory?: PriceTargetHistoryPoint[];
  durabilityLoading?: boolean;
  wallStreetTargetFallback?: number | null;
  plottedOnChart?: boolean;
  onTogglePlotOnChart?: () => void;
  onViewOnChart?: () => void;
  onOpenBookLedger?: () => void;
  onSynthesizeEvidence?: (force?: boolean) => Promise<void> | void;
  onClearSynthesis?: () => Promise<void> | void;
  synthesizing?: boolean;
  onStageFromModel?: (patch: {
    target_entry?: number | null;
    stop_loss?: number | null;
    price_target?: number | null;
    notes?: string;
  }) => Promise<void> | void;
  onPtPublished?: () => Promise<void> | void;
}

const clamp = (v: number, lo: number, hi: number): number => Math.max(lo, Math.min(hi, v));
const round1 = (v: number): number => Math.round(v * 10) / 10;

function cloneInputs(src: PtBuilderInputs): PtBuilderInputs {
  return JSON.parse(JSON.stringify(src)) as PtBuilderInputs;
}

function buildBaselineInputs(
  ctx: PtBuilderContextResponse,
  activePriceTarget?: PriceTargetModel | null
): PtBuilderInputs {
  const base = cloneInputs(ctx.inputs);
  if (ctx.is_custom_published) {
    return base;
  }

  // Exact parity on load: start un-customized DCF + Evidence models at 0% MoS / 0% haircut
  // so the studio matches Economic Fair Value on Stock Detail to the penny.
  const mode: PtValuationMode = (base.valuation_mode || "multiples") as PtValuationMode;
  if (mode === "dcf_evidence" && base.dcf_inputs) {
    base.mos_discount_pct = 0;
    base.cyclical_haircut_pct = 0;
    const refPt =
      (activePriceTarget && !activePriceTarget.is_custom ? activePriceTarget : null) ??
      ctx.algo_pt ??
      null;
    if (refPt && refPt.base_target > 0) {
      if (refPt.bear_target > 0) {
        base.bear_spread_pct = round1(
          clamp((1 - refPt.bear_target / refPt.base_target) * 100, 5, 65)
        );
      }
      if (refPt.bull_target > refPt.base_target) {
        base.bull_spread_pct = round1(
          clamp((refPt.bull_target / refPt.base_target - 1) * 100, 5, 65)
        );
      }
      base.manual_bear_pt = null;
      base.manual_bull_pt = null;
    }
  }
  return base;
}

function cellZoneClass(zone: string): string {
  switch (zone) {
    case "strong_upside":
      return "bg-emerald-500/20 border-emerald-500/35 text-emerald-200";
    case "entry_zone":
      return "bg-cyan-500/15 border-cyan-500/30 text-cyan-200";
    case "near_price":
      return "bg-slate-800/80 border-slate-700 text-slate-300";
    case "below_price":
      return "bg-rose-500/15 border-rose-500/30 text-rose-200";
    default:
      return "bg-slate-900 border-slate-800 text-slate-500";
  }
}

export const StockValuationStudio: React.FC<Props> = ({
  symbol,
  stock,
  priceTarget,
  targetHistory,
  durabilityLoading = false,
  wallStreetTargetFallback,
  plottedOnChart = false,
  onTogglePlotOnChart,
  onViewOnChart,
  onOpenBookLedger,
  onSynthesizeEvidence,
  onClearSynthesis,
  synthesizing = false,
  onStageFromModel,
  onPtPublished,
}) => {
  const mountedRef = useRef(true);
  const reqIdRef = useRef(0);

  const [ctx, setCtx] = useState<PtBuilderContextResponse | null>(null);
  const [baselineInputs, setBaselineInputs] = useState<PtBuilderInputs | null>(null);
  const [inputs, setInputs] = useState<PtBuilderInputs | null>(null);
  const [playbook, setPlaybook] = useState<InvestorProfileSettings | null>(null);
  const [ctxLoading, setCtxLoading] = useState(false);
  const [ctxError, setCtxError] = useState<string | null>(null);
  const [savingPt, setSavingPt] = useState(false);
  const [actionMsg, setActionMsg] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [sotpDrafting, setSotpDrafting] = useState(false);
  const [copiedBrief, setCopiedBrief] = useState(false);

  const evidenceCount = priceTarget?.evidence_adjustments?.length ?? 0;
  const ptIsCustomFlag = Boolean(priceTarget?.is_custom);
  const ptBaseKey = priceTarget?.base_target ?? 0;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    api
      .getInvestorPlaybook()
      .then((res) => {
        if (active && mountedRef.current) setPlaybook(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const loadContext = useCallback(
    async (preserveDirty = false) => {
      const reqId = ++reqIdRef.current;
      setCtxLoading(true);
      setCtxError(null);
      try {
        const res = await api.getPtBuilderContext(symbol, false);
        if (!mountedRef.current || reqIdRef.current !== reqId) return;
        const init = buildBaselineInputs(res, priceTarget);
        setCtx(res);
        setBaselineInputs(init);
        if (!preserveDirty) {
          setInputs(cloneInputs(init));
        }
      } catch (err) {
        if (!mountedRef.current || reqIdRef.current !== reqId) return;
        setCtxError(err instanceof Error ? err.message : "Failed to load valuation workbench");
      } finally {
        if (mountedRef.current && reqIdRef.current === reqId) {
          setCtxLoading(false);
        }
      }
    },
    [symbol, priceTarget]
  );

  useEffect(() => {
    setActionMsg(null);
    setCtx(null);
    setBaselineInputs(null);
    setInputs(null);
    setAdvancedOpen(false);
    void loadContext(false);
    // Intentionally keyed on symbol + server-side PT/evidence updates
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol, evidenceCount, ptIsCustomFlag, ptBaseKey]);

  const minUpsidePct = playbook?.min_upside_to_base_pct ?? 18;
  const minAsymmetryRr = playbook?.min_asymmetry_rr ?? 1.75;

  const currentPrice = ctx?.current_price || priceTarget?.current_price || stock.price || 0;
  const activeMode: PtValuationMode = ((inputs?.valuation_mode || "multiples") as PtValuationMode);

  const isDirty = useMemo(() => {
    if (!inputs || !baselineInputs) return false;
    return JSON.stringify(inputs) !== JSON.stringify(baselineInputs);
  }, [inputs, baselineInputs]);

  const draftPreview = useMemo(() => {
    if (!inputs || !ctx || currentPrice <= 0) return null;
    const hist5yPe = ctx.multiple_anchors?.forward_pe?.hist_5y ?? null;
    const peerMedianPe =
      ctx.multiple_anchors?.forward_pe?.peer ??
      ctx.raw_peer_group?.median_pe ??
      priceTarget?.peer_median_pe ??
      null;
    return calculatePtPreviewLocal(
      currentPrice,
      inputs,
      ctx.algo_pt?.base_target ?? null,
      ctx.algo_haircut_pct ?? 0,
      minUpsidePct,
      minAsymmetryRr,
      ctx.eps_growth_fwd ?? stock.eps_growth_fwd ?? null,
      hist5yPe,
      peerMedianPe,
      ctx.pe_fwd ?? stock.pe_fwd ?? null
    );
  }, [inputs, ctx, currentPrice, minUpsidePct, minAsymmetryRr, stock.eps_growth_fwd, stock.pe_fwd, priceTarget?.peer_median_pe]);

  const disabledEvidenceIds = useMemo(
    () => inputs?.dcf_inputs?.disabled_evidence_ids ?? [],
    [inputs?.dcf_inputs?.disabled_evidence_ids]
  );

  const effectivePriceTarget: PriceTargetModel | null = useMemo(() => {
    const baseModel: PriceTargetModel | null = priceTarget ?? ctx?.algo_pt ?? null;

    if (!draftPreview || draftPreview.final_base_pt == null) {
      return baseModel;
    }

    const dcfItems: PriceTargetEvidenceItem[] = (inputs?.dcf_inputs?.evidence_items ?? []).map(
      (ev) => {
        const delta = Number(ev.delta_usd ?? 0);
        return {
          id: String(ev.id ?? ""),
          source: String(ev.source ?? "Signal"),
          sentiment: String(ev.sentiment ?? (delta >= 0 ? "positive" : "negative")),
          delta_usd: delta,
          lever_summary: String(ev.lever_summary ?? ""),
          detail: String(ev.detail ?? ""),
          age_days: typeof ev.age_days === "number" ? ev.age_days : null,
          decay: typeof ev.decay === "number" ? ev.decay : undefined,
        };
      }
    );

    // When NOT dirty and NOT a custom DCF PT, prefer exact server priceTarget so zero rounding drift occurs
    if (baseModel && !isDirty) {
      if (baseModel.is_custom && activeMode === "dcf_evidence" && inputs?.dcf_inputs) {
        const purePt = draftPreview.dcf_pure_quant_pt ?? baseModel.pure_quant_target ?? null;
        const deltaUsd = draftPreview.dcf_evidence_delta_usd ?? baseModel.evidence_delta_usd ?? 0;
        return {
          ...baseModel,
          pure_quant_target: purePt,
          evidence_delta_usd: deltaUsd,
          evidence_delta_pct: purePt && purePt > 0 ? deltaUsd / purePt : 0,
          evidence_adjustments:
            dcfItems.length > 0 ? dcfItems : baseModel.evidence_adjustments,
          reverse_dcf: draftPreview.reverse_dcf ?? baseModel.reverse_dcf,
        };
      }
      return baseModel;
    }

    const px = currentPrice > 0 ? currentPrice : draftPreview.final_base_pt;
    const basePt = draftPreview.final_base_pt;
    const bearPt = draftPreview.bear_pt ?? basePt * 0.8;
    const bullPt = draftPreview.bull_pt ?? basePt * 1.2;
    const purePt = draftPreview.dcf_pure_quant_pt ?? baseModel?.pure_quant_target ?? null;
    const evDeltaUsd =
      draftPreview.dcf_evidence_delta_usd ?? baseModel?.evidence_delta_usd ?? null;
    const evDeltaPct =
      purePt && purePt > 0 && evDeltaUsd != null ? evDeltaUsd / purePt : null;

    let anchors = baseModel?.anchors ?? [];
    if (activeMode === "multiples") {
      anchors = draftPreview.methods
        .filter((m) => m.enabled && m.available && m.effective_weight_pct > 0 && m.implied_price != null)
        .map((m) => ({
          id: m.id,
          name: m.label,
          implied_price: m.implied_price as number,
          weight_pct: m.effective_weight_pct,
          summary: m.formula_text,
        }));
    } else if (activeMode === "sotp") {
      const enSegs = (inputs?.sotp_segments ?? []).filter(
        (s) => s.enabled && s.value_b > 0 && s.multiple > 0
      );
      const totalEv = enSegs.reduce((sum, s) => sum + s.value_b * s.multiple, 0);
      anchors = enSegs.map((s) => {
        const segEv = s.value_b * s.multiple;
        const wt = totalEv > 0 ? (segEv / totalEv) * 100 : 0;
        const shares = inputs?.shares_out_m || 1;
        return {
          id: s.id,
          name: s.name || "Segment",
          implied_price: Number(((segEv * 1000) / shares).toFixed(2)),
          weight_pct: Number(wt.toFixed(1)),
          summary: `$${s.value_b.toFixed(1)}B ${s.metric_type.toUpperCase()} × ${s.multiple.toFixed(1)}x = $${segEv.toFixed(1)}B EV`,
        };
      });
    }

    const fallback: PriceTargetModel = baseModel ?? {
      current_price: px,
      bear_target: bearPt,
      base_target: basePt,
      bull_target: bullPt,
      upside_to_base_pct: px > 0 ? (basePt - px) / px : 0,
      downside_to_bear_pct: px > 0 ? (bearPt - px) / px : 0,
      upside_to_bull_pct: px > 0 ? (bullPt - px) / px : 0,
      asymmetry_rr: draftPreview.asymmetry_rr,
      weighting_regime:
        activeMode === "dcf_evidence"
          ? "DCF + Evidence"
          : activeMode === "sotp"
          ? "SOTP"
          : "Multiples Blend",
      confidence: "Medium",
      peer_median_pe: ctx?.raw_peer_group?.median_pe ?? 18,
      discount_rate: (inputs?.dcf_inputs?.hurdle_pct ?? 9.5) / 100,
      anchors,
      methodology_summary: "",
    };

    return {
      ...fallback,
      current_price: px,
      bear_target: bearPt,
      base_target: basePt,
      bull_target: bullPt,
      upside_to_base_pct: px > 0 ? (basePt - px) / px : 0,
      downside_to_bear_pct: px > 0 ? (bearPt - px) / px : 0,
      upside_to_bull_pct: px > 0 ? (bullPt - px) / px : 0,
      asymmetry_rr: draftPreview.asymmetry_rr,
      discount_rate:
        activeMode === "dcf_evidence" && inputs?.dcf_inputs
          ? inputs.dcf_inputs.hurdle_pct / 100
          : fallback.discount_rate,
      pure_quant_target: activeMode === "dcf_evidence" ? purePt : null,
      evidence_delta_usd: activeMode === "dcf_evidence" ? evDeltaUsd : null,
      evidence_delta_pct: activeMode === "dcf_evidence" ? evDeltaPct : null,
      evidence_adjustments:
        activeMode === "dcf_evidence"
          ? dcfItems.length > 0
            ? dcfItems
            : fallback.evidence_adjustments
          : fallback.evidence_adjustments,
      reverse_dcf:
        activeMode === "dcf_evidence"
          ? draftPreview.reverse_dcf ?? fallback.reverse_dcf
          : fallback.reverse_dcf,
      anchors,
    };
  }, [priceTarget, ctx, draftPreview, isDirty, inputs, activeMode, currentPrice]);

  const updateDcf = (patch: Partial<PtDcfInputs>) => {
    setInputs((prev) => {
      if (!prev || !prev.dcf_inputs) return prev;
      return {
        ...prev,
        dcf_inputs: {
          ...prev.dcf_inputs,
          ...patch,
        },
      };
    });
  };

  const handleToggleEvidence = (id: string) => {
    setInputs((prev) => {
      if (!prev || !prev.dcf_inputs) return prev;
      const cur = new Set(prev.dcf_inputs.disabled_evidence_ids ?? []);
      if (cur.has(id)) cur.delete(id);
      else cur.add(id);
      return {
        ...prev,
        valuation_mode: "dcf_evidence",
        dcf_inputs: {
          ...prev.dcf_inputs,
          disabled_evidence_ids: Array.from(cur),
        },
      };
    });
  };

  const handleDiscardDraft = () => {
    if (!baselineInputs) return;
    setInputs(cloneInputs(baselineInputs));
    setActionMsg(null);
  };

  const handleLockPt = async () => {
    if (!inputs || savingPt) return;
    setSavingPt(true);
    setActionMsg(null);
    try {
      const updated = await api.publishCustomPt(symbol, inputs);
      if (!mountedRef.current) return;
      const nextInit = cloneInputs(updated.inputs);
      setCtx(updated);
      setBaselineInputs(nextInit);
      setInputs(cloneInputs(nextInit));
      setActionMsg({ tone: "ok", text: `Locked Custom PT for ${symbol} at ${fmtPrice(updated.preview.final_base_pt)}.` });
      if (onPtPublished) await onPtPublished();
    } catch (err) {
      if (!mountedRef.current) return;
      setActionMsg({ tone: "err", text: err instanceof Error ? err.message : "Failed to lock Custom PT" });
    } finally {
      if (mountedRef.current) setSavingPt(false);
    }
  };

  const handleResetToAuto = async () => {
    if (savingPt) return;
    setSavingPt(true);
    setActionMsg(null);
    try {
      const updated = await api.resetCustomPt(symbol);
      if (!mountedRef.current) return;
      const nextInit = buildBaselineInputs(updated, updated.algo_pt);
      setCtx(updated);
      setBaselineInputs(nextInit);
      setInputs(cloneInputs(nextInit));
      setActionMsg({ tone: "ok", text: `Reverted ${symbol} to live Auto Economic Fair Value.` });
      if (onPtPublished) await onPtPublished();
    } catch (err) {
      if (!mountedRef.current) return;
      setActionMsg({ tone: "err", text: err instanceof Error ? err.message : "Failed to reset Custom PT" });
    } finally {
      if (mountedRef.current) setSavingPt(false);
    }
  };

  const handleDraftSotp = async () => {
    if (sotpDrafting) return;
    setSotpDrafting(true);
    setActionMsg(null);
    try {
      const draft = await api.draftPtSotp(symbol);
      if (!mountedRef.current) return;
      setInputs((prev) =>
        prev
          ? {
              ...prev,
              valuation_mode: "sotp",
              shares_out_m: draft.shares_out_m || prev.shares_out_m,
              sotp_segments: draft.segments,
            }
          : prev
      );
      setActionMsg({ tone: "ok", text: `AI drafted ${draft.segments.length} SOTP segments.` });
    } catch (err) {
      if (!mountedRef.current) return;
      setActionMsg({ tone: "err", text: err instanceof Error ? err.message : "Failed to draft SOTP segments" });
    } finally {
      if (mountedRef.current) setSotpDrafting(false);
    }
  };

  const handleExportBrief = (kind: "copy" | "download" | "print") => {
    if (!ctx || !inputs || !draftPreview) return;
    const md = buildTargetLockMarkdown(ctx, inputs, draftPreview);
    if (kind === "download") {
      downloadTextFile(`${symbol}-target-lock.md`, md);
    } else if (kind === "print") {
      openPrintableBrief(`${symbol} — Target Lock Valuation Brief`, md);
    } else {
      void copyTextToClipboard(md).then((ok) => {
        if (ok) {
          setCopiedBrief(true);
          window.setTimeout(() => setCopiedBrief(false), 1800);
        }
      });
    }
  };

  const addSotpSegment = () => {
    const seg: PtSotpSegment = {
      id: `seg_${Date.now()}`,
      name: "New Segment",
      metric_type: "ebitda",
      value_b: 5,
      multiple: 12,
      enabled: true,
    };
    setInputs((prev) =>
      prev
        ? {
            ...prev,
            valuation_mode: "sotp",
            sotp_segments: [...(prev.sotp_segments ?? []), seg],
          }
        : prev
    );
  };

  const macroMos = ctx?.macro_mos_suggested_pct ?? 0;

  return (
    <div className="space-y-4">
      {/* Layer 1: Unified Top Card (live-linked to Tune & Lock Model below) */}
      <PriceTargetCard
        symbol={symbol}
        priceTarget={effectivePriceTarget}
        targetHistory={targetHistory}
        loading={durabilityLoading && !effectivePriceTarget}
        wallStreetTargetFallback={wallStreetTargetFallback}
        plottedOnChart={plottedOnChart}
        onTogglePlotOnChart={onTogglePlotOnChart}
        onViewOnChart={onViewOnChart}
        onOpenBookLedger={onOpenBookLedger}
        isDraft={isDirty}
        savingPt={savingPt}
        onLockPt={handleLockPt}
        onDiscardDraft={handleDiscardDraft}
        onResetToAuto={handleResetToAuto}
        activeValuationMode={activeMode}
        disabledEvidenceIds={disabledEvidenceIds}
        onToggleEvidence={inputs?.dcf_inputs ? handleToggleEvidence : undefined}
        mosDiscountPct={inputs?.mos_discount_pct ?? 0}
        onSynthesizeEvidence={onSynthesizeEvidence}
        onClearSynthesis={onClearSynthesis}
        synthesizing={synthesizing}
        onStageFromModel={onStageFromModel}
      />

      {/* Layer 2: Tune & Lock Model Studio */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-1.5">
              <SlidersHorizontal className="w-4 h-4 text-indigo-400" />
              <h3 className="text-sm font-bold text-slate-100">Tune &amp; Lock Model</h3>
            </div>

            {inputs && (
              <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-xs">
                {(
                  [
                    { id: "dcf_evidence", label: "DCF + Evidence" },
                    { id: "multiples", label: "Multiples" },
                    { id: "sotp", label: "SOTP" },
                  ] as const
                ).map((tab) => {
                  const active = activeMode === tab.id;
                  const disabled = tab.id === "dcf_evidence" && !inputs.dcf_inputs;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      disabled={disabled}
                      onClick={() =>
                        setInputs((prev) => (prev ? { ...prev, valuation_mode: tab.id } : prev))
                      }
                      className={`px-2.5 py-1 rounded-md font-semibold transition disabled:opacity-40 ${
                        active
                          ? "bg-indigo-500/25 text-indigo-200 border border-indigo-500/40"
                          : "text-slate-400 hover:text-slate-200 border border-transparent"
                      }`}
                    >
                      {tab.label}
                    </button>
                  );
                })}
              </div>
            )}

            {isDirty ? (
              <span className="px-2 py-0.5 rounded border text-[10.5px] font-semibold bg-amber-500/15 border-amber-400/40 text-amber-200">
                Unsaved Draft
              </span>
            ) : ctx?.is_custom_published ? (
              <span className="px-2 py-0.5 rounded border text-[10.5px] font-semibold bg-indigo-500/15 border-indigo-400/40 text-indigo-200">
                Custom PT Locked
              </span>
            ) : ctx ? (
              <span className="px-2 py-0.5 rounded border text-[10.5px] font-semibold bg-emerald-500/10 border-emerald-500/30 text-emerald-300">
                Matched to Auto Model
              </span>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {inputs && macroMos > 0 && (inputs.mos_discount_pct || 0) === 0 && (
              <button
                type="button"
                onClick={() =>
                  setInputs((prev) =>
                    prev ? { ...prev, mos_discount_pct: round1(macroMos) } : prev
                  )
                }
                title={ctx?.macro_mos_reason || `Apply Macro Margin of Safety (-${macroMos.toFixed(1)}%)`}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border bg-amber-500/10 hover:bg-amber-500/20 border-amber-500/35 text-amber-200 font-semibold transition"
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                Apply Macro MoS (-{macroMos.toFixed(0)}%)
              </button>
            )}

            {isDirty && (
              <>
                <button
                  type="button"
                  disabled={savingPt}
                  onClick={handleDiscardDraft}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-300 font-semibold disabled:opacity-50"
                >
                  <Undo2 className="w-3.5 h-3.5" /> Discard
                </button>
                <button
                  type="button"
                  disabled={savingPt}
                  onClick={() => void handleLockPt()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border bg-emerald-500/20 hover:bg-emerald-500/30 border-emerald-400/50 text-emerald-200 font-bold disabled:opacity-50"
                >
                  <Lock className="w-3.5 h-3.5" />
                  {savingPt ? "Locking..." : "Lock PT"}
                </button>
              </>
            )}

            {!isDirty && ctx?.is_custom_published && (
              <button
                type="button"
                disabled={savingPt}
                onClick={() => void handleResetToAuto()}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border bg-slate-900 hover:bg-rose-500/15 border-slate-700 hover:border-rose-500/40 text-slate-300 hover:text-rose-200 font-semibold disabled:opacity-50"
              >
                <RotateCcw className="w-3.5 h-3.5" /> Reset to Auto
              </button>
            )}
          </div>
        </div>

        {actionMsg && (
          <div
            className={`px-3 py-2 rounded-lg border text-xs font-medium ${
              actionMsg.tone === "ok"
                ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-200"
                : "bg-rose-500/10 border-rose-500/35 text-rose-200"
            }`}
          >
            {actionMsg.text}
          </div>
        )}

        {ctxError && (
          <div className="px-3 py-2 rounded-lg border bg-rose-500/10 border-rose-500/35 text-xs text-rose-200">
            {ctxError}
          </div>
        )}

        {ctxLoading && !inputs && (
          <div className="py-6 text-center text-xs text-slate-400 animate-pulse">
            Loading valuation levers for {symbol}...
          </div>
        )}

        {inputs && ctx && (
          <>
            {/* MODE 1: DCF + Evidence */}
            {activeMode === "dcf_evidence" && inputs.dcf_inputs && (
              <div className="space-y-3">
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs">
                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Accounting Lens
                    </span>
                    <select
                      value={inputs.dcf_inputs.accounting_lens}
                      onChange={(e) =>
                        updateDcf({
                          accounting_lens: e.target.value as PtDcfInputs["accounting_lens"],
                        })
                      }
                      className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-indigo-500"
                    >
                      <option value="operating_dcf">Operating DCF</option>
                      <option value="reit_affo">REIT AFFO</option>
                      <option value="financials_excess_return">Financials ER</option>
                      <option value="hypergrowth_rev_dcf">Hypergrowth Rev</option>
                    </select>
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      {inputs.dcf_inputs.metric_label || "Start Metric"} ($)
                    </span>
                    <input
                      type="number"
                      step="0.05"
                      value={inputs.dcf_inputs.metric0}
                      onChange={(e) => updateDcf({ metric0: Number(e.target.value) || 0 })}
                      className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                    />
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Initial Growth %
                    </span>
                    <input
                      type="number"
                      step="0.5"
                      value={inputs.dcf_inputs.g0_pct}
                      onChange={(e) => updateDcf({ g0_pct: Number(e.target.value) || 0 })}
                      className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                    />
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Terminal Growth %
                    </span>
                    <input
                      type="number"
                      step="0.25"
                      min="0.5"
                      max="6"
                      value={inputs.dcf_inputs.g_term_pct}
                      onChange={(e) => updateDcf({ g_term_pct: Number(e.target.value) || 0 })}
                      className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                    />
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Hurdle Rate %
                    </span>
                    <input
                      type="number"
                      step="0.25"
                      min="5"
                      max="22"
                      value={inputs.dcf_inputs.hurdle_pct}
                      onChange={(e) => updateDcf({ hurdle_pct: Number(e.target.value) || 9.5 })}
                      className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                    />
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Growth Decay
                    </span>
                    <input
                      type="number"
                      step="0.02"
                      min="0.3"
                      max="0.92"
                      value={inputs.dcf_inputs.decay}
                      onChange={(e) => updateDcf({ decay: Number(e.target.value) || 0.72 })}
                      className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                    />
                  </label>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                  {inputs.dcf_inputs.accounting_lens === "hypergrowth_rev_dcf" ? (
                    <>
                      <label className="space-y-1">
                        <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                          Current OPM %
                        </span>
                        <input
                          type="number"
                          step="1"
                          value={inputs.dcf_inputs.cur_opm_pct ?? -10}
                          onChange={(e) => updateDcf({ cur_opm_pct: Number(e.target.value) })}
                          className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                          Target OPM %
                        </span>
                        <input
                          type="number"
                          step="1"
                          value={inputs.dcf_inputs.target_opm_pct ?? 25}
                          onChange={(e) => updateDcf({ target_opm_pct: Number(e.target.value) })}
                          className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                        />
                      </label>
                    </>
                  ) : inputs.dcf_inputs.accounting_lens === "financials_excess_return" ? (
                    <>
                      <label className="space-y-1">
                        <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                          Book Value / Sh ($)
                        </span>
                        <input
                          type="number"
                          step="0.5"
                          value={inputs.dcf_inputs.bv0 ?? 0}
                          onChange={(e) => updateDcf({ bv0: Number(e.target.value) })}
                          className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                          ROE %
                        </span>
                        <input
                          type="number"
                          step="0.5"
                          value={inputs.dcf_inputs.roe0_pct ?? 12}
                          onChange={(e) => updateDcf({ roe0_pct: Number(e.target.value) })}
                          className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                        />
                      </label>
                    </>
                  ) : (
                    <label className="space-y-1">
                      <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                        Owner Earnings Conv
                      </span>
                      <input
                        type="number"
                        step="0.02"
                        min="0.1"
                        max="1.1"
                        value={inputs.dcf_inputs.oe_conv}
                        onChange={(e) => updateDcf({ oe_conv: Number(e.target.value) || 0.85 })}
                        className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                      />
                    </label>
                  )}

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Margin of Safety %
                    </span>
                    <input
                      type="number"
                      step="1"
                      min="0"
                      max="50"
                      value={inputs.mos_discount_pct}
                      onChange={(e) =>
                        setInputs((prev) =>
                          prev ? { ...prev, mos_discount_pct: clamp(Number(e.target.value) || 0, 0, 50) } : prev
                        )
                      }
                      className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                    />
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Bear Spread %
                    </span>
                    <input
                      type="number"
                      step="1"
                      min="5"
                      max="65"
                      value={inputs.bear_spread_pct}
                      onChange={(e) =>
                        setInputs((prev) =>
                          prev
                            ? { ...prev, bear_spread_pct: clamp(Number(e.target.value) || 20, 5, 65), manual_bear_pt: null }
                            : prev
                        )
                      }
                      className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                    />
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Bull Spread %
                    </span>
                    <input
                      type="number"
                      step="1"
                      min="5"
                      max="65"
                      value={inputs.bull_spread_pct}
                      onChange={(e) =>
                        setInputs((prev) =>
                          prev
                            ? { ...prev, bull_spread_pct: clamp(Number(e.target.value) || 20, 5, 65), manual_bull_pt: null }
                            : prev
                        )
                      }
                      className="w-full px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-indigo-500"
                    />
                  </label>
                </div>

                <div className="text-[11px] text-slate-400">
                  Tip: Click any signal row in the <span className="text-slate-200 font-medium">Fair Value Bridge</span> above to toggle it on/off and preview the impact live.
                </div>
              </div>
            )}

            {/* MODE 2: Multiples Workbench */}
            {activeMode === "multiples" && (
              <div className="space-y-3 text-xs">
                {ctx.archetype_presets && ctx.archetype_presets.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">
                      Presets:
                    </span>
                    {ctx.archetype_presets.map((p) => (
                      <button
                        key={p.key}
                        type="button"
                        onClick={() =>
                          setInputs((prev) =>
                            prev
                              ? {
                                  ...prev,
                                  methods: p.methods.map((m) => ({ ...m })),
                                  bear_spread_pct: p.recommended_bear_spread_pct,
                                  bull_spread_pct: p.recommended_bull_spread_pct,
                                }
                              : prev
                          )
                        }
                        title={p.description}
                        className="px-2 py-1 rounded-md bg-slate-950 hover:bg-slate-800 border border-slate-800 text-slate-300 font-medium transition"
                      >
                        {p.label}
                      </button>
                    ))}
                  </div>
                )}

                {(() => {
                  const evPerShare = currentPrice + (inputs.net_debt_per_share ?? 0);
                  const activeMethods = (draftPreview?.methods ?? []).filter(
                    (r) => r.enabled && r.available && r.raw_weight > 0 && r.implied_price != null
                  );
                  const rawWeightSum = inputs.methods.reduce(
                    (acc, m) => acc + (m.enabled ? Number(m.weight) || 0 : 0),
                    0
                  );
                  let minM: (typeof activeMethods)[number] | null = null;
                  let maxM: (typeof activeMethods)[number] | null = null;
                  for (const am of activeMethods) {
                    if (!minM || (am.implied_price ?? 0) < (minM.implied_price ?? 0)) minM = am;
                    if (!maxM || (am.implied_price ?? 0) > (maxM.implied_price ?? 0)) maxM = am;
                  }
                  const spreadRatio =
                    minM && maxM && (minM.implied_price ?? 0) > 0
                      ? (maxM.implied_price ?? 0) / (minM.implied_price ?? 1)
                      : 1;
                  const finalPt = draftPreview?.final_base_pt ?? null;
                  const finalUpsidePct =
                    finalPt != null && currentPrice > 0
                      ? ((finalPt - currentPrice) / currentPrice) * 100
                      : null;

                  return (
                    <>
                      <div className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950/60">
                        <table className="w-full text-xs">
                          <thead className="bg-slate-950 text-[10px] uppercase tracking-wider text-slate-400 border-b border-slate-800">
                            <tr>
                              <th className="py-2 px-2.5 text-left">Method</th>
                              <th className="py-2 px-2 text-right">Weight %</th>
                              <th className="py-2 px-2 text-right">Target Mult</th>
                              <th className="py-2 px-2 text-right">Current</th>
                              <th className="py-2 px-2 text-right">Implied</th>
                              <th className="py-2 px-2 text-right">Contrib</th>
                              <th className="py-2 px-2.5 text-left">Basis</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-800/60">
                            {inputs.methods.map((m, idx) => {
                              const res = draftPreview?.methods.find((r) => r.id === m.id);
                              const basisVal = res?.input_value ?? null;
                              let curMult: number | null = null;
                              if (currentPrice > 0 && basisVal != null && basisVal > 0) {
                                if (m.id === "ev_ebitda" || m.id === "ev_sales") {
                                  curMult = evPerShare > 0 ? evPerShare / basisVal : null;
                                } else if (m.id !== "street_anchor") {
                                  curMult = currentPrice / basisVal;
                                }
                              }
                              const rowVsNow =
                                res?.implied_price != null && currentPrice > 0
                                  ? ((res.implied_price - currentPrice) / currentPrice) * 100
                                  : null;
                              const isActiveRow = Boolean(
                                res?.enabled && res.available && res.effective_weight_pct > 0 && res.implied_price != null
                              );
                              const contribUsd = isActiveRow
                                ? ((res?.implied_price ?? 0) * (res?.effective_weight_pct ?? 0)) / 100
                                : null;

                              return (
                                <tr key={m.id} className={m.enabled ? "" : "opacity-55"}>
                                  <td className="py-1.5 px-2.5">
                                    <label className="inline-flex items-center gap-2 cursor-pointer">
                                      <input
                                        type="checkbox"
                                        checked={m.enabled}
                                        onChange={(e) =>
                                          setInputs((prev) => {
                                            if (!prev) return prev;
                                            const next = [...prev.methods];
                                            next[idx] = { ...next[idx], enabled: e.target.checked };
                                            return { ...prev, methods: next };
                                          })
                                        }
                                        className="rounded border-slate-700 bg-slate-900 accent-indigo-500"
                                      />
                                      <span className="font-semibold text-slate-200">{m.label}</span>
                                    </label>
                                  </td>
                                  <td className="py-1.5 px-2 text-right">
                                    <input
                                      type="number"
                                      min="0"
                                      max="100"
                                      step="5"
                                      value={m.weight}
                                      onChange={(e) =>
                                        setInputs((prev) => {
                                          if (!prev) return prev;
                                          const next = [...prev.methods];
                                          next[idx] = { ...next[idx], weight: Number(e.target.value) || 0 };
                                          return { ...prev, methods: next };
                                        })
                                      }
                                      className="w-16 px-1.5 py-1 rounded bg-slate-900 border border-slate-700 text-right tabular-nums text-slate-100"
                                    />
                                  </td>
                                  <td className="py-1.5 px-2 text-right">
                                    {m.id === "street_anchor" ? (
                                      <span className="text-slate-500">—</span>
                                    ) : (
                                      <input
                                        type="number"
                                        min="0.5"
                                        max="120"
                                        step="0.5"
                                        value={m.target_multiple ?? ""}
                                        onChange={(e) =>
                                          setInputs((prev) => {
                                            if (!prev) return prev;
                                            const next = [...prev.methods];
                                            const raw = e.target.value.trim();
                                            next[idx] = {
                                              ...next[idx],
                                              target_multiple: raw ? Number(raw) : null,
                                            };
                                            return { ...prev, methods: next };
                                          })
                                        }
                                        className="w-16 px-1.5 py-1 rounded bg-slate-900 border border-slate-700 text-right tabular-nums text-slate-100"
                                      />
                                    )}
                                  </td>
                                  <td className="py-1.5 px-2 text-right tabular-nums text-slate-400">
                                    {curMult != null ? `${curMult.toFixed(1)}x` : "—"}
                                  </td>
                                  <td className="py-1.5 px-2 text-right tabular-nums">
                                    <div className="font-bold text-slate-100">
                                      {res?.implied_price != null ? fmtPrice(res.implied_price) : "—"}
                                    </div>
                                    {rowVsNow != null && (
                                      <div className={`text-[10px] ${rowVsNow >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                                        {rowVsNow >= 0 ? "+" : ""}{rowVsNow.toFixed(0)}%
                                      </div>
                                    )}
                                  </td>
                                  <td className="py-1.5 px-2 text-right tabular-nums">
                                    {contribUsd != null ? (
                                      <div>
                                        <div className="font-semibold text-cyan-200">{fmtPrice(contribUsd)}</div>
                                        <div className="text-[10px] text-slate-500">{res?.effective_weight_pct.toFixed(0)}% wt</div>
                                      </div>
                                    ) : (
                                      <span className="text-slate-600">—</span>
                                    )}
                                  </td>
                                  <td className="py-1.5 px-2.5 text-[11px] text-slate-400">
                                    {res?.available ? res.formula_text : res?.unavailable_reason || "—"}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                          <tfoot className="bg-slate-950 border-t border-slate-700/80 text-xs">
                            <tr>
                              <td className="py-2 px-2.5 font-bold text-slate-200">
                                Blended Multiples PT
                              </td>
                              <td className="py-2 px-2 text-right tabular-nums">
                                <span className={`font-bold ${Math.abs(rawWeightSum - 100) < 0.1 ? "text-emerald-300" : "text-amber-300"}`}>
                                  {rawWeightSum.toFixed(0)}%
                                </span>
                                {Math.abs(rawWeightSum - 100) >= 0.1 && (
                                  <div className="text-[9.5px] text-amber-300/90">Auto-norm</div>
                                )}
                              </td>
                              <td colSpan={2} className="py-2 px-2 text-right text-[11px] text-slate-400">
                                {draftPreview?.raw_blended_pt != null && (inputs.cyclical_haircut_pct > 0 || inputs.mos_discount_pct > 0) ? (
                                  <span>Raw <strong className="text-slate-200 tabular-nums">{fmtPrice(draftPreview.raw_blended_pt)}</strong> →</span>
                                ) : (
                                  <span>Base PT</span>
                                )}
                              </td>
                              <td className="py-2 px-2 text-right tabular-nums">
                                <div className="text-sm font-bold text-emerald-300">
                                  {finalPt != null ? fmtPrice(finalPt) : "—"}
                                </div>
                                {finalUpsidePct != null && (
                                  <div className={`text-[10px] font-semibold ${finalUpsidePct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                                    {finalUpsidePct >= 0 ? "+" : ""}{finalUpsidePct.toFixed(1)}%
                                  </div>
                                )}
                              </td>
                              <td colSpan={2} className="py-2 px-2.5 text-[11px] text-slate-300 tabular-nums">
                                {draftPreview?.bear_pt != null && draftPreview?.bull_pt != null ? (
                                  <span>
                                    Bear <strong className="text-rose-300">{fmtPrice(draftPreview.bear_pt)}</strong>
                                    {" · "}Base <strong className="text-emerald-300">{fmtPrice(finalPt)}</strong>
                                    {" · "}Bull <strong className="text-cyan-300">{fmtPrice(draftPreview.bull_pt)}</strong>
                                  </span>
                                ) : (
                                  <span className="text-slate-500">—</span>
                                )}
                              </td>
                            </tr>
                          </tfoot>
                        </table>
                      </div>

                      {spreadRatio >= 2.2 && minM && maxM && (
                        <div className="rounded-lg border border-amber-500/35 bg-amber-950/25 px-3 py-2 text-[11px] text-amber-200">
                          <strong>Wide method spread ({spreadRatio.toFixed(1)}×):</strong>{" "}
                          {minM.label} ({fmtPrice(minM.implied_price)}) vs. {maxM.label} ({fmtPrice(maxM.implied_price)}).
                          Heavy CapEx, cyclical margins, or balance-sheet shifts can skew one multiple sharply—review weights or cross-check with DCF / SOTP.
                        </div>
                      )}
                    </>
                  );
                })()}

                <div className="flex flex-wrap items-end gap-3">
                  <label className="inline-flex items-center gap-2 text-slate-300 pb-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={Boolean(inputs.subtract_sbc_from_fcf)}
                      onChange={(e) =>
                        setInputs((prev) =>
                          prev ? { ...prev, subtract_sbc_from_fcf: e.target.checked } : prev
                        )
                      }
                      className="rounded border-slate-700 bg-slate-900 accent-indigo-500"
                    />
                    <span>Subtract SBC from FCF</span>
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Cyclical Haircut %
                    </span>
                    <input
                      type="number"
                      min="0"
                      max="60"
                      step="1"
                      value={inputs.cyclical_haircut_pct}
                      onChange={(e) =>
                        setInputs((prev) =>
                          prev
                            ? { ...prev, cyclical_haircut_pct: clamp(Number(e.target.value) || 0, 0, 60) }
                            : prev
                        )
                      }
                      className="w-20 px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 tabular-nums text-slate-100"
                    />
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      MoS %
                    </span>
                    <input
                      type="number"
                      min="0"
                      max="50"
                      step="1"
                      value={inputs.mos_discount_pct}
                      onChange={(e) =>
                        setInputs((prev) =>
                          prev ? { ...prev, mos_discount_pct: clamp(Number(e.target.value) || 0, 0, 50) } : prev
                        )
                      }
                      className="w-20 px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 tabular-nums text-slate-100"
                    />
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Bear %
                    </span>
                    <input
                      type="number"
                      min="5"
                      max="65"
                      step="1"
                      value={inputs.bear_spread_pct}
                      onChange={(e) =>
                        setInputs((prev) =>
                          prev
                            ? { ...prev, bear_spread_pct: clamp(Number(e.target.value) || 20, 5, 65), manual_bear_pt: null }
                            : prev
                        )
                      }
                      className="w-20 px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 tabular-nums text-slate-100"
                    />
                  </label>

                  <label className="space-y-1">
                    <span className="text-[10px] uppercase tracking-wider text-slate-400 block">
                      Bull %
                    </span>
                    <input
                      type="number"
                      min="5"
                      max="65"
                      step="1"
                      value={inputs.bull_spread_pct}
                      onChange={(e) =>
                        setInputs((prev) =>
                          prev
                            ? { ...prev, bull_spread_pct: clamp(Number(e.target.value) || 20, 5, 65), manual_bull_pt: null }
                            : prev
                        )
                      }
                      className="w-20 px-2 py-1.5 rounded-md bg-slate-950 border border-slate-700 tabular-nums text-slate-100"
                    />
                  </label>
                </div>
              </div>
            )}

            {/* MODE 3: SOTP */}
            {activeMode === "sotp" && (
              <div className="space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-3">
                    <label className="inline-flex items-center gap-1.5 text-slate-400">
                      <span>Shares (M):</span>
                      <input
                        type="number"
                        step="1"
                        value={inputs.shares_out_m ?? ""}
                        onChange={(e) =>
                          setInputs((prev) =>
                            prev ? { ...prev, shares_out_m: Number(e.target.value) || null } : prev
                          )
                        }
                        className="w-24 px-2 py-1 rounded bg-slate-950 border border-slate-700 tabular-nums text-slate-100"
                      />
                    </label>
                    <label className="inline-flex items-center gap-1.5 text-slate-400">
                      <span>Net Debt/sh ($):</span>
                      <input
                        type="number"
                        step="0.5"
                        value={inputs.net_debt_per_share}
                        onChange={(e) =>
                          setInputs((prev) =>
                            prev ? { ...prev, net_debt_per_share: Number(e.target.value) || 0 } : prev
                          )
                        }
                        className="w-24 px-2 py-1 rounded bg-slate-950 border border-slate-700 tabular-nums text-slate-100"
                      />
                    </label>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={sotpDrafting}
                      onClick={() => void handleDraftSotp()}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/40 text-indigo-200 font-semibold disabled:opacity-50"
                    >
                      <Sparkles className={`w-3.5 h-3.5 ${sotpDrafting ? "animate-spin" : ""}`} />
                      {sotpDrafting ? "Drafting..." : "AI Draft SOTP"}
                    </button>
                    <button
                      type="button"
                      onClick={addSotpSegment}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold"
                    >
                      <Plus className="w-3.5 h-3.5" /> Add Segment
                    </button>
                  </div>
                </div>

                {(inputs.sotp_segments?.length ?? 0) === 0 ? (
                  <div className="py-5 text-center text-slate-500 border border-dashed border-slate-800 rounded-lg">
                    No segments yet. Click <strong className="text-indigo-300">AI Draft SOTP</strong> or{" "}
                    <strong className="text-slate-300">Add Segment</strong> to value business units separately.
                  </div>
                ) : (
                  <div className="space-y-2">
                    {(inputs.sotp_segments ?? []).map((seg, idx) => (
                      <div
                        key={seg.id}
                        className={`flex flex-wrap items-center gap-2 p-2 rounded-lg bg-slate-950/75 border border-slate-800 ${
                          seg.enabled ? "" : "opacity-50"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={seg.enabled}
                          onChange={(e) =>
                            setInputs((prev) => {
                              if (!prev) return prev;
                              const next = [...(prev.sotp_segments ?? [])];
                              next[idx] = { ...next[idx], enabled: e.target.checked };
                              return { ...prev, sotp_segments: next };
                            })
                          }
                          className="accent-indigo-500"
                        />
                        <input
                          type="text"
                          value={seg.name}
                          onChange={(e) =>
                            setInputs((prev) => {
                              if (!prev) return prev;
                              const next = [...(prev.sotp_segments ?? [])];
                              next[idx] = { ...next[idx], name: e.target.value };
                              return { ...prev, sotp_segments: next };
                            })
                          }
                          className="flex-1 min-w-[140px] px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                        />
                        <select
                          value={seg.metric_type}
                          onChange={(e) =>
                            setInputs((prev) => {
                              if (!prev) return prev;
                              const next = [...(prev.sotp_segments ?? [])];
                              next[idx] = {
                                ...next[idx],
                                metric_type: e.target.value as PtSotpSegment["metric_type"],
                              };
                              return { ...prev, sotp_segments: next };
                            })
                          }
                          className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                        >
                          <option value="revenue">Revenue</option>
                          <option value="ebitda">EBITDA</option>
                          <option value="ebit">EBIT</option>
                          <option value="fcf">FCF</option>
                        </select>
                        <input
                          type="number"
                          step="0.5"
                          value={seg.value_b}
                          onChange={(e) =>
                            setInputs((prev) => {
                              if (!prev) return prev;
                              const next = [...(prev.sotp_segments ?? [])];
                              next[idx] = { ...next[idx], value_b: Number(e.target.value) || 0 };
                              return { ...prev, sotp_segments: next };
                            })
                          }
                          className="w-20 px-2 py-1 rounded bg-slate-900 border border-slate-700 tabular-nums text-right text-slate-100"
                          title="Segment metric value ($B)"
                        />
                        <span className="text-slate-500">×</span>
                        <input
                          type="number"
                          step="0.5"
                          value={seg.multiple}
                          onChange={(e) =>
                            setInputs((prev) => {
                              if (!prev) return prev;
                              const next = [...(prev.sotp_segments ?? [])];
                              next[idx] = { ...next[idx], multiple: Number(e.target.value) || 0 };
                              return { ...prev, sotp_segments: next };
                            })
                          }
                          className="w-16 px-2 py-1 rounded bg-slate-900 border border-slate-700 tabular-nums text-right text-slate-100"
                        />
                        <span className="w-24 text-right tabular-nums font-bold text-indigo-200">
                          ${(seg.value_b * seg.multiple).toFixed(1)}B
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setInputs((prev) =>
                              prev
                                ? {
                                    ...prev,
                                    sotp_segments: (prev.sotp_segments ?? []).filter(
                                      (_, i) => i !== idx
                                    ),
                                  }
                                : prev
                            )
                          }
                          className="p-1 rounded hover:bg-rose-500/20 text-slate-500 hover:text-rose-300"
                          title="Remove segment"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                {draftPreview && draftPreview.sotp_total_ev_b != null && (
                  <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-300 tabular-nums">
                    <span>Total EV: <strong>${draftPreview.sotp_total_ev_b.toFixed(1)}B</strong></span>
                    <span>Equity Value: <strong>${(draftPreview.sotp_equity_b ?? 0).toFixed(1)}B</strong></span>
                    <span>Implied Base PT: <strong className="text-emerald-300">{fmtPrice(draftPreview.final_base_pt)}</strong></span>
                  </div>
                )}
              </div>
            )}

            {/* Collapsible Advanced Drawer */}
            <div className="border-t border-slate-800/80 pt-3">
              <button
                type="button"
                onClick={() => setAdvancedOpen((v) => !v)}
                className="w-full flex items-center justify-between text-xs font-semibold text-slate-300 hover:text-white transition"
              >
                <span>
                  Advanced — Sensitivity Matrix, Peer Overrides, Hurdles, Notes &amp; Export
                </span>
                {advancedOpen ? (
                  <ChevronUp className="w-4 h-4 text-slate-400" />
                ) : (
                  <ChevronDown className="w-4 h-4 text-slate-400" />
                )}
              </button>

              {advancedOpen && (
                <div className="mt-3 space-y-4 text-xs">
                  {/* Sensitivity Matrix */}
                  {draftPreview?.sensitivity && draftPreview.sensitivity.cells.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
                        Sensitivity Matrix ({activeMode === "dcf_evidence" ? "Growth Δ vs Hurdle Δ" : "Metric Δ % vs Multiple Δ"})
                      </div>
                      <div className="overflow-x-auto">
                        <table className="w-full border-separate border-spacing-1 text-[11px] tabular-nums">
                          <thead>
                            <tr>
                              <th className="p-1 text-left text-slate-500">Δ</th>
                              {draftPreview.sensitivity.multiple_deltas.map((md) => (
                                <th key={md} className="p-1 text-center text-slate-400 font-semibold">
                                  {md >= 0 ? `+${md}` : md}
                                  {activeMode === "dcf_evidence" ? "pp" : "x"}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {draftPreview.sensitivity.cells.map((row, rIdx) => {
                              const gd = draftPreview.sensitivity.growth_deltas[rIdx];
                              return (
                                <tr key={gd}>
                                  <td className="p-1 font-semibold text-slate-400">
                                    {gd >= 0 ? `+${gd}` : gd}
                                    {activeMode === "dcf_evidence" ? "pp" : "%"}
                                  </td>
                                  {row.map((cell, cIdx) => (
                                    <td
                                      key={cIdx}
                                      className={`p-1.5 rounded border text-center ${cellZoneClass(cell.zone)}`}
                                    >
                                      <div className="font-bold">{cell.pt != null ? fmtPrice(cell.pt) : "—"}</div>
                                      <div className="text-[9.5px] opacity-80">
                                        {cell.upside_pct != null ? fmtPct(cell.upside_pct / 100, true) : "—"}
                                      </div>
                                    </td>
                                  ))}
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                  {/* Hurdles, Peer Override & Waterfall */}
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                    <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-2.5">
                      <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
                        Peer Group &amp; Per-Share Inputs
                      </div>
                      <label className="block space-y-1">
                        <span className="text-[10px] text-slate-500">Peer Benchmark Group</span>
                        <select
                          value={inputs.override_group || ctx.raw_peer_group?.key || ""}
                          onChange={(e) =>
                            setInputs((prev) =>
                              prev ? { ...prev, override_group: e.target.value || null } : prev
                            )
                          }
                          className="w-full px-2 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
                        >
                          {ctx.peer_groups.map((pg) => (
                            <option key={pg.key} value={pg.key}>
                              {pg.label} ({pg.median_pe.toFixed(1)}x P/E)
                            </option>
                          ))}
                        </select>
                      </label>

                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                        {(
                          [
                            ["fcf_per_share", "FCF / sh"],
                            ["ntm_eps", "NTM EPS"],
                            ["ebitda_per_share", "EBITDA / sh"],
                            ["revenue_per_share", "Rev / sh"],
                            ["net_debt_per_share", "Net Debt / sh"],
                            ["street_target", "Street Mean"],
                          ] as const
                        ).map(([key, label]) => (
                          <label key={key} className="space-y-0.5">
                            <span className="text-[10px] text-slate-500">{label}</span>
                            <input
                              type="number"
                              step="0.1"
                              value={inputs[key] ?? ""}
                              onChange={(e) =>
                                setInputs((prev) => {
                                  if (!prev) return prev;
                                  const raw = e.target.value.trim();
                                  return {
                                    ...prev,
                                    [key]: raw === "" ? (key === "net_debt_per_share" ? 0 : null) : Number(raw),
                                  };
                                })
                              }
                              className="w-full px-2 py-1 rounded bg-slate-900 border border-slate-700 tabular-nums text-slate-100"
                            />
                          </label>
                        ))}
                      </div>
                    </div>

                    <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-2.5">
                      <div className="flex items-center justify-between">
                        <span className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
                          Hurdles &amp; Valuation Waterfall
                        </span>
                        {draftPreview && (
                          <span
                            className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${
                              draftPreview.hurdle_clears_now
                                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                            }`}
                          >
                            {draftPreview.hurdle_clears_now
                              ? "Clears Hurdle Now"
                              : `Max Buy ${fmtPrice(draftPreview.hurdle_max_buy_price)}`}
                          </span>
                        )}
                      </div>

                      {draftPreview?.waterfall && draftPreview.waterfall.length > 0 && (
                        <div className="divide-y divide-slate-800/70">
                          {draftPreview.waterfall.map((st) => (
                            <div key={st.id} className="py-1 flex items-center justify-between gap-2 text-[11px]">
                              <div className="min-w-0">
                                <span className="text-slate-200 font-medium">{st.label}</span>
                                <span className="text-slate-500 ml-1.5">{st.note}</span>
                              </div>
                              <span className="tabular-nums font-bold text-slate-100 shrink-0">
                                {fmtPrice(st.value)}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Notes & Export */}
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                    <label className="space-y-1">
                      <span className="text-[10px] uppercase tracking-wider text-slate-400">
                        Valuation Thesis Note (saved with Custom PT)
                      </span>
                      <textarea
                        rows={2}
                        value={inputs.thesis_note}
                        onChange={(e) =>
                          setInputs((prev) =>
                            prev ? { ...prev, thesis_note: e.target.value } : prev
                          )
                        }
                        placeholder="Why this valuation multiple / DCF hurdle..."
                        className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-indigo-500"
                      />
                    </label>
                    <label className="space-y-1">
                      <span className="text-[10px] uppercase tracking-wider text-slate-400">
                        Haircut / Risk Note
                      </span>
                      <textarea
                        rows={2}
                        value={inputs.haircut_note}
                        onChange={(e) =>
                          setInputs((prev) =>
                            prev ? { ...prev, haircut_note: e.target.value } : prev
                          )
                        }
                        placeholder="Cyclical peak, balance sheet, or regulatory risk note..."
                        className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-indigo-500"
                      />
                    </label>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleExportBrief("copy")}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold"
                    >
                      <Copy className="w-3.5 h-3.5 text-cyan-400" />
                      {copiedBrief ? "Copied!" : "Copy Brief (.md)"}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleExportBrief("download")}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold"
                    >
                      <Download className="w-3.5 h-3.5 text-emerald-400" />
                      Download .md
                    </button>
                    <button
                      type="button"
                      onClick={() => handleExportBrief("print")}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-semibold"
                    >
                      <Printer className="w-3.5 h-3.5 text-amber-400" />
                      Print / PDF
                    </button>
                  </div>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};
