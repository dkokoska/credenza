import React, { useMemo, useState } from "react";
import {
  BookmarkPlus,
  Check,
  ExternalLink,
  LineChart,
  Lock,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
  Target,
  Undo2,
  X,
} from "lucide-react";
import type { PriceTargetHistoryPoint, PriceTargetModel } from "../types";
import { fmtPct, fmtPrice } from "../utils/format";
import { InfoTooltip } from "./InfoTooltip";

interface Props {
  symbol: string;
  priceTarget?: PriceTargetModel | null;
  targetHistory?: PriceTargetHistoryPoint[];
  loading?: boolean;
  wallStreetTargetFallback?: number | null;
  plottedOnChart?: boolean;
  onTogglePlotOnChart?: () => void;
  onViewOnChart?: () => void;
  onEditPt?: () => void;
  onOpenBookLedger?: () => void;
  isDraft?: boolean;
  savingPt?: boolean;
  onLockPt?: () => Promise<void> | void;
  onDiscardDraft?: () => void;
  onResetToAuto?: () => Promise<void> | void;
  activeValuationMode?: "dcf_evidence" | "multiples" | "sotp";
  disabledEvidenceIds?: string[];
  onToggleEvidence?: (id: string) => void;
  mosDiscountPct?: number;
  onSynthesizeEvidence?: (force?: boolean) => Promise<void> | void;
  onClearSynthesis?: () => Promise<void> | void;
  synthesizing?: boolean;
  onStageFromModel?: (patch: {
    target_entry?: number | null;
    stop_loss?: number | null;
    price_target?: number | null;
    notes?: string;
  }) => Promise<void> | void;
}

function regimeStyle(regime: string): string {
  switch (regime) {
    case "Growth-Led":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Mid-Cycle Heavy":
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
    default:
      return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
  }
}

function confidenceStyle(conf: string): string {
  switch (conf) {
    case "High":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Low":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    default:
      return "bg-slate-800 border-slate-700 text-slate-300";
  }
}

function alignmentStyle(alignment?: string): string {
  switch (alignment) {
    case "Supportive":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Cautious":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    case "Mixed":
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
    default:
      return "bg-slate-800 border-slate-700 text-slate-400";
  }
}

function barLabelStyle(label?: string): string {
  switch (label) {
    case "Underpriced Bar":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Rich Bar":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    case "Optionality Bet":
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
    default:
      return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
  }
}

export const PriceTargetCard: React.FC<Props> = ({
  symbol,
  priceTarget,
  targetHistory,
  loading = false,
  wallStreetTargetFallback,
  plottedOnChart = false,
  onTogglePlotOnChart,
  onViewOnChart,
  onEditPt,
  onOpenBookLedger,
  isDraft = false,
  savingPt = false,
  onLockPt,
  onDiscardDraft,
  onResetToAuto,
  activeValuationMode,
  disabledEvidenceIds = [],
  onToggleEvidence,
  mosDiscountPct = 0,
  onSynthesizeEvidence,
  onClearSynthesis,
  synthesizing = false,
  onStageFromModel,
}) => {
  const [staging, setStaging] = useState(false);
  const [staged, setStaged] = useState(false);
  const disabledEvSet = useMemo(() => new Set(disabledEvidenceIds), [disabledEvidenceIds]);

  const effectiveWs = useMemo(() => {
    if (!priceTarget) return null;
    const raw = priceTarget.wall_street_target ?? wallStreetTargetFallback ?? null;
    return raw != null && raw > 0 ? raw : null;
  }, [priceTarget, wallStreetTargetFallback]);

  const vsWsPct = useMemo(() => {
    if (!priceTarget || effectiveWs == null || effectiveWs <= 0) return null;
    if (
      priceTarget.wall_street_target != null &&
      priceTarget.vs_wall_street_pct != null
    ) {
      return priceTarget.vs_wall_street_pct;
    }
    return (priceTarget.base_target - effectiveWs) / effectiveWs;
  }, [priceTarget, effectiveWs]);

  const track = useMemo(() => {
    if (!priceTarget) return null;
    const pts = [
      priceTarget.bear_target,
      priceTarget.current_price,
      priceTarget.base_target,
      priceTarget.bull_target,
      ...(effectiveWs != null ? [effectiveWs] : []),
    ];
    const minVal = Math.min(...pts);
    const maxVal = Math.max(...pts);
    const span = Math.max(maxVal - minVal, priceTarget.current_price * 0.15, 1);
    const lo = Math.max(0, minVal - span * 0.08);
    const hi = maxVal + span * 0.08;
    const denom = Math.max(hi - lo, 0.01);
    const pct = (v: number) => Math.max(2, Math.min(98, ((v - lo) / denom) * 100));

    return {
      bearPos: pct(priceTarget.bear_target),
      curPos: pct(priceTarget.current_price),
      basePos: pct(priceTarget.base_target),
      bullPos: pct(priceTarget.bull_target),
      wsPos: effectiveWs != null ? pct(effectiveWs) : null,
    };
  }, [priceTarget, effectiveWs]);

  if (loading && !priceTarget) {
    return (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 animate-pulse space-y-3">
        <div className="h-5 w-60 bg-slate-800 rounded" />
        <div className="h-20 bg-slate-800/70 rounded-lg" />
        <div className="h-24 bg-slate-800/60 rounded-lg" />
      </div>
    );
  }

  if (!priceTarget || !track) {
    return null;
  }

  const handleStagePreBuy = async () => {
    if (!onStageFromModel || staging) return;
    setStaging(true);
    try {
      const targetEntry = Number(priceTarget.bear_target.toFixed(2));
      const stopLoss = Number((priceTarget.bear_target * 0.92).toFixed(2));
      const targetExit = Number(priceTarget.base_target.toFixed(2));
      await onStageFromModel({
        target_entry: targetEntry,
        stop_loss: stopLoss,
        price_target: targetExit,
        notes: `Model PT (${priceTarget.weighting_regime}): Bear ${fmtPrice(priceTarget.bear_target)} / Base ${fmtPrice(priceTarget.base_target)} / Bull ${fmtPrice(priceTarget.bull_target)}`,
      });
      setStaged(true);
      setTimeout(() => setStaged(false), 2500);
    } finally {
      setStaging(false);
    }
  };

  const baseUpside = priceTarget.upside_to_base_pct;
  const bearDownside = priceTarget.downside_to_bear_pct;
  const bullUpside = priceTarget.upside_to_bull_pct;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
      {/* Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-2">
            <Target className="w-4 h-4 text-indigo-400" />
            <h3 className="text-sm font-bold text-slate-100 tracking-tight">
              {priceTarget.is_custom
                ? `Custom Price Target — ${symbol}`
                : priceTarget.pure_quant_target != null
                ? `Economic Fair Value — ${symbol}`
                : `Cycle-Adjusted Price Target — ${symbol}`}
            </h3>
          </div>
          {isDraft && (
            <span
              className="px-2 py-0.5 rounded border text-[11px] font-semibold bg-amber-500/20 border-amber-400/50 text-amber-200"
              title="Live preview of unsaved changes — click Lock PT to publish"
            >
              Unsaved Draft
            </span>
          )}
          {priceTarget.is_custom && (
            <span
              className="px-2 py-0.5 rounded border text-[11px] font-semibold bg-indigo-500/20 border-indigo-400/50 text-indigo-200"
              title="Published Custom PT override (protected from algo overwrites)"
            >
              Custom PT
            </span>
          )}
          {priceTarget.is_custom && priceTarget.algo_base_target != null && (
            <span className="px-2 py-0.5 rounded border text-[11px] font-medium bg-slate-800 border-slate-700 text-slate-300 tabular-nums">
              Algo PT: {fmtPrice(priceTarget.algo_base_target)}
            </span>
          )}
          {!priceTarget.is_custom && (
            <>
              <span
                className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${regimeStyle(
                  priceTarget.weighting_regime
                )}`}
              >
                <InfoTooltip term="dcf_accounting_lens" className="border-b-0">
                  {priceTarget.weighting_regime}
                </InfoTooltip>
              </span>
              {priceTarget.moat_score != null && (
                <span
                  className="px-2 py-0.5 rounded border text-[11px] font-semibold bg-indigo-500/15 border-indigo-500/35 text-indigo-200 tabular-nums"
                >
                  <InfoTooltip term="moat_score" className="border-b-0">
                    Moat {Math.round(priceTarget.moat_score)}/100
                  </InfoTooltip>
                </span>
              )}
              <span
                className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${confidenceStyle(
                  priceTarget.confidence
                )}`}
                title="Confidence reflects cached qualitative evidence depth, analyst coverage, and target dispersion"
              >
                {priceTarget.confidence} Confidence
              </span>
            </>
          )}
          {priceTarget.signal_alignment && priceTarget.signal_alignment !== "Neutral" && (
            <span
              className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${alignmentStyle(
                priceTarget.signal_alignment
              )}`}
              title="Catalyst & alternative-signal conviction score (Form 4 insiders, EPS surprises, capex cycle, AI memo, video mentions)"
            >
              Signals: {priceTarget.signal_alignment} ({priceTarget.conviction_score ?? 50})
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isDraft && onLockPt && (
            <button
              type="button"
              disabled={savingPt}
              onClick={() => void onLockPt()}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border bg-emerald-500/20 hover:bg-emerald-500/30 border-emerald-400/50 text-emerald-200 text-xs font-semibold disabled:opacity-50 transition"
              title="Publish these valuation edits as the locked Custom PT for this ticker"
            >
              <Lock className="w-3.5 h-3.5" />
              {savingPt ? "Locking..." : "Lock PT"}
            </button>
          )}
          {isDraft && onDiscardDraft && (
            <button
              type="button"
              disabled={savingPt}
              onClick={onDiscardDraft}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-300 text-xs font-semibold disabled:opacity-50 transition"
              title="Discard unsaved valuation changes"
            >
              <Undo2 className="w-3.5 h-3.5" />
              Discard
            </button>
          )}
          {priceTarget.is_custom && !isDraft && onResetToAuto && (
            <button
              type="button"
              disabled={savingPt}
              onClick={() => void onResetToAuto()}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border bg-slate-900 hover:bg-rose-500/15 border-slate-700 hover:border-rose-500/40 text-slate-300 hover:text-rose-200 text-xs font-semibold disabled:opacity-50 transition"
              title="Remove locked Custom PT and revert to the live Auto Model"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Reset to Auto
            </button>
          )}
          {onOpenBookLedger && (
            <button
              type="button"
              onClick={onOpenBookLedger}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border bg-slate-950/70 hover:bg-slate-800 border-slate-700 text-slate-300 text-xs font-semibold transition"
              title="Open the book-level Target Lock Ledger & Calibration Queue"
            >
              Book Ledger <ExternalLink className="w-3 h-3" />
            </button>
          )}
          {onEditPt && !onOpenBookLedger && (
            <button
              type="button"
              onClick={onEditPt}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border bg-indigo-500/15 hover:bg-indigo-500/25 border-indigo-500/45 text-indigo-200 text-xs font-semibold transition"
              title="Open this ticker in the Custom Price Target Builder"
            >
              <SlidersHorizontal className="w-3.5 h-3.5" />
              {priceTarget.is_custom ? "Edit Custom PT" : "Edit PT"}
            </button>
          )}
          {onTogglePlotOnChart && (
            <button
              type="button"
              onClick={onTogglePlotOnChart}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
                plottedOnChart
                  ? "bg-indigo-500/20 border-indigo-400/50 text-indigo-200"
                  : "bg-slate-950/70 hover:bg-slate-800 border-slate-700 text-slate-300"
              }`}
              title="Toggle Bear / Base / Bull lines on Candlestick Charts"
            >
              <LineChart className="w-3.5 h-3.5" />
              {plottedOnChart ? "Plotted on Chart" : "Plot Range on Chart"}
            </button>
          )}
          {plottedOnChart && onViewOnChart && (
            <button
              type="button"
              onClick={onViewOnChart}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border bg-indigo-500/15 hover:bg-indigo-500/25 border-indigo-500/40 text-indigo-200 text-xs font-semibold transition"
            >
              View on Chart &rarr;
            </button>
          )}
          {onStageFromModel && (
            <button
              type="button"
              onClick={handleStagePreBuy}
              disabled={staging}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border bg-cyan-500/15 hover:bg-cyan-500/25 border-cyan-500/40 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition"
              title="Set Pre-Buy Entry = Bear Case, Stop = 8% below Bear, Target = Base Case"
            >
              {staged ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <BookmarkPlus className="w-3.5 h-3.5" />}
              {staged ? "Pre-Buy Staged!" : staging ? "Staging..." : "Stage Pre-Buy from Model"}
            </button>
          )}
        </div>
      </div>

      {/* 4-Scenario Metric Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-slate-950/75 border border-rose-500/25 rounded-lg p-3 space-y-0.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-rose-300/80">
            Bear Case
          </div>
          <div className="text-lg font-bold tabular-nums text-rose-300">
            {fmtPrice(priceTarget.bear_target)}
          </div>
          <div className="text-[11px] font-medium tabular-nums text-slate-400">
            {fmtPct(bearDownside, true)} vs current
          </div>
        </div>

        <div
          className={`bg-slate-950/85 border rounded-lg p-3 space-y-0.5 ${
            baseUpside >= 0 ? "border-emerald-500/45" : "border-rose-500/40"
          }`}
        >
          <div className="text-[10px] font-semibold uppercase tracking-wider text-indigo-300">
            Base Target (Weighted)
          </div>
          <div
            className={`text-lg font-bold tabular-nums ${
              baseUpside >= 0.05
                ? "text-emerald-400"
                : baseUpside <= -0.05
                ? "text-rose-400"
                : "text-slate-100"
            }`}
          >
            {fmtPrice(priceTarget.base_target)}
          </div>
          <div
            className={`text-[11px] font-semibold tabular-nums ${
              baseUpside >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {fmtPct(baseUpside, true)} implied {baseUpside >= 0 ? "upside" : "downside"}
          </div>
        </div>

        <div className="bg-slate-950/75 border border-sky-500/25 rounded-lg p-3 space-y-0.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-sky-300/80">
            Bull Case
          </div>
          <div className="text-lg font-bold tabular-nums text-sky-300">
            {fmtPrice(priceTarget.bull_target)}
          </div>
          <div className="text-[11px] font-medium tabular-nums text-slate-400">
            {fmtPct(bullUpside, true)} vs current
          </div>
        </div>

        <div className="bg-slate-950/75 border border-slate-800 rounded-lg p-3 space-y-0.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            <InfoTooltip term="asymmetry_rr" showIcon>
              Asymmetry &amp; vs. Street
            </InfoTooltip>
          </div>
          <div className="text-lg font-bold tabular-nums text-slate-100">
            {priceTarget.current_price <= priceTarget.bear_target ? (
              <span className="text-emerald-400">Below Bear</span>
            ) : priceTarget.asymmetry_rr != null ? (
              <span
                className={
                  priceTarget.asymmetry_rr >= 1.5
                    ? "text-emerald-400"
                    : priceTarget.asymmetry_rr >= 0.8
                    ? "text-amber-300"
                    : "text-rose-400"
                }
              >
                {priceTarget.asymmetry_rr.toFixed(2)}x R:R
              </span>
            ) : (
              "—"
            )}
          </div>
          <div className="text-[11px] tabular-nums text-slate-400">
            {effectiveWs != null && vsWsPct != null ? (
              <div className="space-y-0.5">
                <div>
                  Street {fmtPrice(effectiveWs)}{" "}
                  <span
                    className={
                      vsWsPct >= 0 ? "text-emerald-400 font-semibold" : "text-amber-300 font-semibold"
                    }
                  >
                    ({fmtPct(vsWsPct, true)})
                  </span>
                </div>
                {priceTarget.wall_street_low != null && priceTarget.wall_street_high != null && (
                  <div className="text-[10px] text-slate-500">
                    Range {fmtPrice(priceTarget.wall_street_low)}–{fmtPrice(priceTarget.wall_street_high)}
                  </div>
                )}
              </div>
            ) : (
              <>Peer P/E {priceTarget.peer_median_pe.toFixed(1)}x · r {(priceTarget.discount_rate * 100).toFixed(1)}%</>
            )}
          </div>
        </div>
      </div>

      {/* Horizontal Range Track: Bear — Current — Base — Wall Street — Bull */}
      <div className="bg-slate-950/60 border border-slate-800/80 rounded-lg px-4 py-3.5 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
          <span className="font-semibold uppercase tracking-wider text-slate-300">
            Valuation Range Map
          </span>
          <div className="flex flex-wrap items-center gap-3 text-[10px]">
            <span className="inline-flex items-center gap-1 text-rose-300">
              <span className="w-2 h-2 rounded-full bg-rose-400" /> Bear {fmtPrice(priceTarget.bear_target)}
            </span>
            <span className="inline-flex items-center gap-1 text-cyan-200 font-semibold">
              <span className="w-2 h-2 rounded-full bg-white ring-2 ring-cyan-400" /> Cur {fmtPrice(priceTarget.current_price)}
            </span>
            <span className="inline-flex items-center gap-1 text-indigo-300 font-semibold">
              <span className="w-2 h-2 rounded-full bg-indigo-400" /> Base {fmtPrice(priceTarget.base_target)}
            </span>
            {effectiveWs != null && (
              <span className="inline-flex items-center gap-1 text-amber-300">
                <span className="w-2 h-2 rotate-45 bg-amber-400" /> Street {fmtPrice(effectiveWs)}
              </span>
            )}
            <span className="inline-flex items-center gap-1 text-sky-300">
              <span className="w-2 h-2 rounded-full bg-sky-400" /> Bull {fmtPrice(priceTarget.bull_target)}
            </span>
          </div>
        </div>

        <div className="relative h-8 flex items-center select-none">
          {/* Track baseline */}
          <div className="w-full h-2 rounded-full bg-slate-800 relative overflow-hidden">
            {/* Bear to Base range */}
            <div
              className="absolute top-0 bottom-0 bg-gradient-to-r from-rose-500/45 via-amber-400/40 to-indigo-500/60"
              style={{
                left: `${Math.min(track.bearPos, track.basePos)}%`,
                width: `${Math.max(2, Math.abs(track.basePos - track.bearPos))}%`,
              }}
            />
            {/* Base to Bull range */}
            <div
              className="absolute top-0 bottom-0 bg-gradient-to-r from-indigo-500/60 to-sky-400/55"
              style={{
                left: `${Math.min(track.basePos, track.bullPos)}%`,
                width: `${Math.max(2, Math.abs(track.bullPos - track.basePos))}%`,
              }}
            />
          </div>

          {/* Bear Pin */}
          <div
            className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-2.5 h-4 rounded-sm bg-rose-400 border border-slate-950"
            style={{ left: `${track.bearPos}%` }}
            title={`Bear Case: ${fmtPrice(priceTarget.bear_target)}`}
          />

          {/* Bull Pin */}
          <div
            className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-2.5 h-4 rounded-sm bg-sky-400 border border-slate-950"
            style={{ left: `${track.bullPos}%` }}
            title={`Bull Case: ${fmtPrice(priceTarget.bull_target)}`}
          />

          {/* Wall Street Diamond (optional) */}
          {track.wsPos != null && effectiveWs != null && (
            <div
              className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3 h-3 rotate-45 bg-amber-400 border border-slate-950 z-10"
              style={{ left: `${track.wsPos}%` }}
              title={`Wall Street Mean Target: ${fmtPrice(effectiveWs)}`}
            />
          )}

          {/* Base Target Pin */}
          <div
            className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-5 rounded bg-indigo-400 border-2 border-slate-950 shadow-[0_0_8px_rgba(129,140,248,0.65)] z-20"
            style={{ left: `${track.basePos}%` }}
            title={`Model Base Target: ${fmtPrice(priceTarget.base_target)}`}
          />

          {/* Current Price Glowing Dot */}
          <div
            className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-white border-2 border-cyan-400 shadow-[0_0_10px_rgba(34,211,238,0.85)] z-30"
            style={{ left: `${track.curPos}%` }}
            title={`Current Price: ${fmtPrice(priceTarget.current_price)}`}
          />
        </div>
      </div>

      {/* Model Inputs & Signal Drivers */}
      {(priceTarget.risk_free_rate != null ||
        priceTarget.technical_bear_note ||
        (priceTarget.signal_notes && priceTarget.signal_notes.length > 0) ||
        (targetHistory && targetHistory.length >= 2)) && (
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          {priceTarget.peer_group_scope && (
            <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300 tabular-nums">
              Peers ({priceTarget.peer_group_scope}): {priceTarget.peer_median_pe.toFixed(1)}x P/E
              {priceTarget.peer_median_pcf != null ? ` · ${priceTarget.peer_median_pcf.toFixed(1)}x P/CF` : ""}
            </span>
          )}
          {priceTarget.risk_free_rate != null && (
            <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300 tabular-nums">
              Hurdle {(priceTarget.discount_rate * 100).toFixed(1)}% ({(priceTarget.risk_free_rate * 100).toFixed(2)}% 10Y
              {priceTarget.macro_rate_source === "live_tnx" ? " live" : ""})
            </span>
          )}
          {priceTarget.technical_bear_note && (
            <span className="px-2 py-0.5 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300">
              Tech Check: {priceTarget.technical_bear_note}
            </span>
          )}
          {targetHistory && targetHistory.length >= 2 && (() => {
            const firstBase = targetHistory[0]?.base_target;
            const lastBase = targetHistory[targetHistory.length - 1]?.base_target;
            if (!firstBase || !lastBase) return null;
            const driftPct = (lastBase - firstBase) / firstBase;
            return (
              <span className="px-2 py-0.5 rounded bg-indigo-500/10 border border-indigo-500/30 text-indigo-300 tabular-nums">
                Target Drift ({targetHistory.length}d): {fmtPct(driftPct, true)}
              </span>
            );
          })()}
          {priceTarget.signal_notes?.map((note, idx) => (
            <span
              key={idx}
              className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-400"
            >
              {note}
            </span>
          ))}
        </div>
      )}

      {/* Phase 1 Valuation Bridge & 5Y Reverse DCF */}
      {((activeValuationMode === "dcf_evidence" && priceTarget.pure_quant_target != null) ||
        (!activeValuationMode && !priceTarget.is_custom && priceTarget.pure_quant_target != null)) ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          {/* Left: Pure Quant DCF -> Evidence Adjustments -> Fair Value */}
          <div className="rounded-lg border border-slate-800/80 bg-slate-950/55 p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-300">
                <InfoTooltip term="fair_value_bridge" showIcon>
                  Fair Value Bridge
                </InfoTooltip>
              </span>
              <div className="flex items-center gap-1.5">
                {priceTarget.evidence_delta_usd != null && Math.abs(priceTarget.evidence_delta_usd) >= 0.01 && (
                  <span
                    className={`text-[11px] font-semibold tabular-nums ${
                      priceTarget.evidence_delta_usd >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    Net {priceTarget.evidence_delta_usd >= 0 ? "+" : ""}{fmtPrice(priceTarget.evidence_delta_usd)} (
                    {priceTarget.evidence_delta_pct != null
                      ? `${priceTarget.evidence_delta_pct * 100 >= 0 ? "+" : ""}${(priceTarget.evidence_delta_pct * 100).toFixed(1)}%`
                      : "0%"}
                    )
                  </span>
                )}
                {onSynthesizeEvidence && (() => {
                  const hasSyn = Boolean(
                    priceTarget.evidence_adjustments?.some((ev) => ev.id === "ai_synthesis")
                  );
                  return (
                    <>
                      <button
                        type="button"
                        onClick={() => void onSynthesizeEvidence(hasSyn)}
                        disabled={synthesizing}
                        title={
                          hasSyn
                            ? "Re-run on-demand AI Valuation Synthesis across cached 10-Q/Call/Video evidence"
                            : "Synthesize cached 10-Q, Diff, Earnings Call, and Video evidence into DCF levers (on-demand AI)"
                        }
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-indigo-500/40 bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-200 text-[10px] font-semibold disabled:opacity-50 transition"
                      >
                        {synthesizing ? (
                          <RefreshCw className="w-2.5 h-2.5 animate-spin" />
                        ) : (
                          <Sparkles className="w-2.5 h-2.5" />
                        )}
                        {synthesizing ? "Synthesizing..." : hasSyn ? "Re-run AI" : "AI Synthesis"}
                      </button>
                      {hasSyn && onClearSynthesis && (
                        <button
                          type="button"
                          onClick={() => void onClearSynthesis()}
                          disabled={synthesizing}
                          title="Clear AI Valuation Synthesis and revert to deterministic evidence rules"
                          className="inline-flex items-center px-1 py-0.5 rounded border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-400 hover:text-slate-200 text-[10px] disabled:opacity-50 transition"
                        >
                          <X className="w-2.5 h-2.5" />
                        </button>
                      )}
                    </>
                  );
                })()}
              </div>
            </div>

            <div className="flex items-center justify-between text-xs py-1.5 px-2.5 rounded bg-slate-900/80 border border-slate-800/70">
              <span className="text-slate-300 font-medium">
                <InfoTooltip term="pure_quant_dcf" showIcon>
                  Pure Quant 10Y DCF
                </InfoTooltip>
              </span>
              <span className="font-bold tabular-nums text-slate-100">
                {fmtPrice(priceTarget.pure_quant_target)}
              </span>
            </div>

            {priceTarget.evidence_adjustments && priceTarget.evidence_adjustments.length > 0 ? (
              <div className="space-y-1.5">
                {priceTarget.evidence_adjustments.map((ev) => {
                  const isDisabled = disabledEvSet.has(ev.id);
                  const interactive = Boolean(onToggleEvidence);
                  return (
                    <div
                      key={ev.id}
                      role={interactive ? "button" : undefined}
                      tabIndex={interactive ? 0 : undefined}
                      onClick={interactive ? () => onToggleEvidence?.(ev.id) : undefined}
                      onKeyDown={
                        interactive
                          ? (e) => {
                              if (e.key === "Enter" || e.key === " ") {
                                e.preventDefault();
                                onToggleEvidence?.(ev.id);
                              }
                            }
                          : undefined
                      }
                      title={
                        interactive
                          ? isDisabled
                            ? "Click to re-include this signal in the Fair Value Bridge"
                            : "Click to toggle this signal off from the Fair Value Bridge"
                          : undefined
                      }
                      className={`flex items-start justify-between gap-2 text-[11px] px-2.5 py-1.5 rounded border transition ${
                        isDisabled
                          ? "border-slate-800/40 bg-slate-900/20 opacity-50"
                          : "border-slate-800/60 bg-slate-900/40"
                      } ${interactive ? "cursor-pointer hover:border-indigo-500/45" : ""}`}
                    >
                      <div className="flex items-start gap-2 min-w-0">
                        {interactive && (
                          <span
                            className={`mt-0.5 w-3.5 h-3.5 rounded border flex items-center justify-center shrink-0 transition ${
                              isDisabled
                                ? "border-slate-700 bg-slate-950"
                                : "border-indigo-400/70 bg-indigo-500/25 text-indigo-200"
                            }`}
                          >
                            {!isDisabled && <Check className="w-2.5 h-2.5" />}
                          </span>
                        )}
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className={`px-1.5 py-0.5 rounded bg-slate-800 text-[10px] font-semibold text-slate-200 whitespace-nowrap ${
                                isDisabled ? "line-through" : ""
                              }`}
                            >
                              {ev.source}
                            </span>
                            <span className="text-[10px] text-slate-500 tabular-nums">
                              {ev.lever_summary}
                            </span>
                          </div>
                          <div className="text-[10.5px] text-slate-400 leading-snug line-clamp-2">
                            {ev.detail}
                          </div>
                        </div>
                      </div>
                      <span
                        className={`shrink-0 font-bold tabular-nums text-xs ${
                          isDisabled
                            ? "text-slate-500 line-through"
                            : ev.delta_usd >= 0
                            ? "text-emerald-400"
                            : "text-rose-400"
                        }`}
                      >
                        {isDisabled
                          ? fmtPrice(0)
                          : `${ev.delta_usd >= 0 ? "+" : ""}${fmtPrice(ev.delta_usd)}`}
                      </span>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="text-[11px] text-slate-500 px-2.5 py-2 rounded border border-dashed border-slate-800/80">
                No cached 10-Q/Call/Video evidence yet — run a Filing or Call Brief to layer qualitative adjustments.
              </div>
            )}

            {mosDiscountPct > 0 && (
              <div className="flex items-center justify-between text-[11px] py-1 px-2.5 rounded border border-amber-500/25 bg-amber-500/[0.06]">
                <span className="text-amber-200 font-medium">Margin of Safety Discount</span>
                <span className="font-semibold tabular-nums text-amber-300">
                  -{mosDiscountPct.toFixed(1)}%
                </span>
              </div>
            )}

            <div className="flex items-center justify-between text-xs py-1.5 px-2.5 rounded bg-indigo-500/10 border border-indigo-500/35">
              <span className="font-semibold text-indigo-200">Fair Value</span>
              <span className="font-bold tabular-nums text-indigo-100">
                {fmtPrice(priceTarget.base_target)}
              </span>
            </div>
          </div>

          {/* Right: 5Y Reverse DCF ("Market-Implied Bar") + Cross-Checks */}
          <div className="rounded-lg border border-slate-800/80 bg-slate-950/55 p-3.5 flex flex-col justify-between gap-3">
            <div className="space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-300">
                  <InfoTooltip term="reverse_dcf" showIcon>
                    5Y Reverse DCF · Market-Implied Bar
                  </InfoTooltip>
                </span>
                {priceTarget.reverse_dcf?.market_bar_label && (
                  <span
                    className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${barLabelStyle(
                      priceTarget.reverse_dcf.market_bar_label
                    )}`}
                  >
                    {priceTarget.reverse_dcf.market_bar_label}
                  </span>
                )}
              </div>

              {priceTarget.reverse_dcf ? (
                <>
                  <div className="grid grid-cols-2 gap-2.5">
                    <div className="rounded-lg border border-slate-800 bg-slate-900/65 p-2.5 space-y-0.5">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400">
                        <InfoTooltip term="implied_5y_growth" showIcon>
                          Implied 5Y Growth
                        </InfoTooltip>
                      </div>
                      <div className="text-lg font-bold tabular-nums text-slate-100">
                        {priceTarget.reverse_dcf.implied_5y_growth_pct != null
                          ? `${priceTarget.reverse_dcf.implied_5y_growth_pct >= 0 ? "+" : ""}${priceTarget.reverse_dcf.implied_5y_growth_pct.toFixed(1)}%/yr`
                          : "—"}
                      </div>
                      <div className="text-[10px] text-slate-400 tabular-nums">
                        vs {priceTarget.reverse_dcf.consensus_5y_growth_pct != null
                          ? `${priceTarget.reverse_dcf.consensus_5y_growth_pct >= 0 ? "+" : ""}${priceTarget.reverse_dcf.consensus_5y_growth_pct.toFixed(1)}%/yr`
                          : "—"}{" "}
                        cons.
                      </div>
                    </div>

                    <div className="rounded-lg border border-slate-800 bg-slate-900/65 p-2.5 space-y-0.5">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400">
                        <InfoTooltip term="implied_y5_exit" showIcon>
                          Implied Y5 Exit
                        </InfoTooltip>
                      </div>
                      <div className="text-lg font-bold tabular-nums text-slate-100">
                        {priceTarget.reverse_dcf.implied_exit_multiple != null
                          ? `${priceTarget.reverse_dcf.implied_exit_multiple.toFixed(1)}${priceTarget.reverse_dcf.exit_unit || "x"}`
                          : "—"}
                      </div>
                      <div className="text-[10px] text-slate-400 tabular-nums">
                        at cons. growth (econ {priceTarget.reverse_dcf.assumed_exit_multiple != null
                          ? `${priceTarget.reverse_dcf.assumed_exit_multiple.toFixed(1)}${priceTarget.reverse_dcf.exit_unit || "x"}`
                          : "—"})
                      </div>
                    </div>
                  </div>
                  <p className="text-[11px] text-slate-400 leading-snug">
                    {priceTarget.reverse_dcf.summary}
                  </p>
                </>
              ) : (
                <div className="text-[11px] text-slate-500 py-2">
                  Reverse DCF unavailable for current inputs.
                </div>
              )}
            </div>

            {/* Reference Cross-Checks (0% weight) */}
            <div className="border-t border-slate-800/80 pt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <span className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
                <InfoTooltip term="cross_checks" showIcon>
                  Cross-Checks (0% wt)
                </InfoTooltip>
              </span>
              <div className="flex flex-wrap items-center gap-3 tabular-nums text-slate-300">
                <span>
                  Peer Implied:{" "}
                  <strong className="text-slate-100">
                    {priceTarget.cross_checks?.peer_implied_pt != null
                      ? fmtPrice(priceTarget.cross_checks.peer_implied_pt)
                      : "—"}
                  </strong>
                  {priceTarget.cross_checks?.peer_median_pe != null && (
                    <span className="text-slate-500"> ({priceTarget.cross_checks.peer_median_pe.toFixed(1)}x)</span>
                  )}
                </span>
                <span>
                  Street Mean:{" "}
                  <strong className="text-amber-300">
                    {effectiveWs != null ? fmtPrice(effectiveWs) : "—"}
                  </strong>
                </span>
              </div>
            </div>
          </div>
        </div>
      ) : (
        /* Legacy Anchor Breakdown Table (Custom PT / legacy payload fallback) */
        <div className="overflow-x-auto rounded-lg border border-slate-800/80 bg-slate-950/50">
          <table className="w-full text-xs">
            <thead className="bg-slate-950/90 text-[10px] uppercase tracking-wider text-slate-400 border-b border-slate-800/80">
              <tr>
                <th className="text-left py-2 px-3 font-semibold">Valuation Anchor</th>
                <th className="text-right py-2 px-3 font-semibold">Weight</th>
                <th className="text-right py-2 px-3 font-semibold">Implied</th>
                <th className="text-right py-2 px-3 font-semibold">vs Cur</th>
                <th className="text-left py-2 px-3 font-semibold">Assumptions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {priceTarget.anchors.map((a) => {
                const diffPct =
                  priceTarget.current_price > 0
                    ? (a.implied_price - priceTarget.current_price) / priceTarget.current_price
                    : null;
                return (
                  <tr key={a.id} className="hover:bg-slate-900/50">
                    <td className="py-2 px-3 font-semibold text-slate-200 whitespace-nowrap">
                      {a.name}
                    </td>
                    <td className="py-2 px-3 text-right tabular-nums text-indigo-300 font-semibold">
                      {a.weight_pct.toFixed(1)}%
                    </td>
                    <td className="py-2 px-3 text-right tabular-nums font-bold text-slate-100">
                      {fmtPrice(a.implied_price)}
                    </td>
                    <td
                      className={`py-2 px-3 text-right tabular-nums font-semibold ${
                        diffPct != null && diffPct >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {diffPct != null ? fmtPct(diffPct, true) : "—"}
                    </td>
                    <td className="py-2 px-3 text-slate-400">{a.summary}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Footer Note */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
        <span>{priceTarget.methodology_summary}</span>
        <span className="text-[10px] text-slate-500">
          Quantitative model output for research only — not investment advice.
        </span>
      </div>
    </div>
  );
};
