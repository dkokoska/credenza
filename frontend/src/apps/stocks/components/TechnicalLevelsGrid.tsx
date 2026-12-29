import React, { useState } from "react";
import { Check, Sparkles } from "lucide-react";
import type { TechnicalOverview } from "../types";
import { fmtPrice } from "../utils/format";
import { InfoTooltip } from "./InfoTooltip";

interface StagePatch {
  target_entry?: number | null;
  stop_loss?: number | null;
  price_target?: number | null;
}

interface Props {
  overview?: TechnicalOverview;
  onStageLevel?: (patch: StagePatch) => Promise<void> | void;
}

function signalPill(signal: string): string {
  switch (signal) {
    case "Buy":
    case "Golden Cross":
    case "Stage 2 Bull Stack":
      return "bg-emerald-500/15 border-emerald-500/35 text-emerald-400";
    case "Pullback in Uptrend":
    case "Recovery":
      return "bg-cyan-500/15 border-cyan-500/35 text-cyan-300";
    case "Sell":
    case "Death Cross":
    case "Bear Stack":
      return "bg-rose-500/15 border-rose-500/35 text-rose-400";
    default:
      return "bg-slate-800 border-slate-700 text-slate-300";
  }
}

function slopeDisplay(slope?: string | null): { text: string; cls: string } {
  if (slope === "Rising") return { text: "↗ Rising", cls: "text-emerald-400" };
  if (slope === "Falling") return { text: "↘ Falling", cls: "text-rose-400" };
  if (slope === "Flat") return { text: "→ Flat", cls: "text-slate-400" };
  return { text: "—", cls: "text-slate-500" };
}

function strengthBadgeCls(strength?: string): string {
  if (strength === "Major") return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  if (strength === "Moderate") return "bg-cyan-500/15 border-cyan-500/35 text-cyan-300";
  return "bg-slate-800 border-slate-700 text-slate-400";
}

export const TechnicalLevelsGrid: React.FC<Props> = ({ overview, onStageLevel }) => {
  const [savedKey, setSavedKey] = useState<string | null>(null);
  const [drafting, setDrafting] = useState(false);

  const maRows = overview?.moving_averages ?? [];
  const maTrend = overview?.ma_trend || "Neutral";
  const maStack = overview?.ma_stack || "Mixed";
  const srRows = overview?.support_resistance ?? [];
  const roomRR = overview?.room_to_run_rr;
  const extPct = overview?.ext_from_sma50_pct;
  const extAtr = overview?.ext_from_sma50_atr;

  const triggerStage = async (key: string, patch: StagePatch) => {
    if (!onStageLevel) return;
    await onStageLevel(patch);
    setSavedKey(key);
    setTimeout(() => {
      setSavedKey((cur) => (cur === key ? null : cur));
    }, 2000);
  };

  const resistances = srRows.filter((r) => r.type === "Resistance");
  const supports = srRows.filter((r) => r.type === "Support");
  const canAutoDraft = Boolean(onStageLevel && supports.length > 0 && resistances.length > 0);

  const handleAutoDraftPlan = async () => {
    if (!onStageLevel || supports.length === 0 || resistances.length === 0) return;
    setDrafting(true);
    try {
      const entryRow =
        supports.find((s) => s.strength === "Major" || s.strength === "Moderate") || supports[0];
      const entryVal = Number(entryRow.level.toFixed(2));
      const nextStopRow = supports.find((s) => s.level < entryVal);
      const stopVal = nextStopRow
        ? Number(nextStopRow.level.toFixed(2))
        : overview?.atr_14 && overview.atr_14 > 0
        ? Number(Math.max(0.01, entryVal - 1.5 * overview.atr_14).toFixed(2))
        : Number((entryVal * 0.95).toFixed(2));
      const targetRow =
        resistances.find((r) => r.strength === "Major" || r.strength === "Moderate") ||
        resistances[0];
      const targetVal = Number(targetRow.level.toFixed(2));

      await onStageLevel({
        target_entry: entryVal,
        stop_loss: stopVal,
        price_target: targetVal,
      });
      setSavedKey("auto_draft");
      setTimeout(() => {
        setSavedKey((cur) => (cur === "auto_draft" ? null : cur));
      }, 2500);
    } finally {
      setDrafting(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
      {/* Moving Averages */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
              Moving Averages
            </h3>
            <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${signalPill(maStack)}`}>
              {maStack}
            </span>
          </div>

          {extPct != null && (
            <span
              className={`px-2 py-0.5 rounded border text-[10px] font-semibold tabular-nums ${
                extPct >= 0.18
                  ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                  : "bg-slate-900 border-slate-700 text-slate-300"
              }`}
            >
              <InfoTooltip term="sma_stretch" className="border-b-0">
                50D Stretch: {extPct >= 0 ? "+" : ""}
                {(extPct * 100).toFixed(1)}%
                {extAtr != null ? ` (${extAtr >= 0 ? "+" : ""}${extAtr.toFixed(1)} ATR)` : ""}
              </InfoTooltip>
            </span>
          )}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800/80 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                <th className="py-2.5 px-4 text-left">Indicator</th>
                <th className="py-2.5 px-3 text-right">Value</th>
                <th className="py-2.5 px-3 text-right">vs Price</th>
                <th className="py-2.5 px-3 text-right">Slope</th>
                <th className="py-2.5 px-3 text-right">Signal</th>
                {onStageLevel && <th className="py-2.5 px-4 text-right">Plan</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {maRows.map((row) => {
                const sl = slopeDisplay(row.slope);
                const dist = row.distance_pct;
                const canStageMa =
                  Boolean(onStageLevel) &&
                  row.value != null &&
                  (row.indicator === "SMA (50)" || row.indicator === "SMA (200)");
                const key = `ma-${row.indicator}`;
                return (
                  <tr key={row.indicator} className="hover:bg-slate-800/30">
                    <td className="py-3 px-4 font-medium text-slate-200 whitespace-nowrap">
                      {row.indicator}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums font-semibold text-slate-100">
                      {fmtPrice(row.value)}
                    </td>
                    <td
                      className={`py-3 px-3 text-right tabular-nums font-medium ${
                        dist == null
                          ? "text-slate-500"
                          : dist >= 0
                          ? "text-emerald-400"
                          : "text-rose-400"
                      }`}
                    >
                      {dist != null ? `${dist >= 0 ? "+" : ""}${(dist * 100).toFixed(1)}%` : "—"}
                    </td>
                    <td className={`py-3 px-3 text-right font-medium whitespace-nowrap ${sl.cls}`}>
                      {sl.text}
                    </td>
                    <td className="py-3 px-3 text-right">
                      <span
                        className={`inline-block px-2 py-0.5 rounded border text-[10px] font-semibold ${signalPill(
                          row.signal
                        )}`}
                      >
                        {row.signal}
                      </span>
                    </td>
                    {onStageLevel && (
                      <td className="py-3 px-4 text-right">
                        {canStageMa && row.value != null ? (
                          <button
                            type="button"
                            onClick={() =>
                              void triggerStage(key, {
                                target_entry: Number(row.value!.toFixed(2)),
                              })
                            }
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 hover:bg-cyan-500/20 border border-slate-700 hover:border-cyan-500/40 text-[10px] font-semibold text-cyan-300 transition"
                            title={`Set Pre-Buy Target Entry to ${row.indicator} (${fmtPrice(row.value)})`}
                          >
                            {savedKey === key ? (
                              <>
                                <Check className="w-2.5 h-2.5 text-emerald-400" />
                                Saved
                              </>
                            ) : (
                              "Set Entry"
                            )}
                          </button>
                        ) : (
                          <span className="text-slate-600">—</span>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}

              <tr className="hover:bg-slate-800/30">
                <td className="py-3 px-4 font-medium text-slate-200">50D / 200D Cross</td>
                <td colSpan={3} />
                <td className="py-3 px-3 text-right">
                  <span
                    className={`inline-block px-2 py-0.5 rounded border text-[10px] font-semibold ${signalPill(
                      maTrend
                    )}`}
                  >
                    {maTrend}
                  </span>
                </td>
                {onStageLevel && <td />}
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      {/* Support & Resistance */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
              Support &amp; Resistance
            </h3>
            {roomRR != null && (
              <span
                title="Reward-to-Risk room between nearest Support (S1) and nearest Resistance (R1)"
                className={`px-2 py-0.5 rounded border text-[10px] font-bold tabular-nums ${
                  roomRR >= 2.0
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                    : roomRR >= 1.2
                    ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                    : "bg-rose-500/15 border-rose-500/40 text-rose-300"
                }`}
              >
                Room: {roomRR.toFixed(1)}R
              </span>
            )}
          </div>

          {canAutoDraft && (
            <button
              type="button"
              disabled={drafting}
              onClick={() => void handleAutoDraftPlan()}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-[11px] font-semibold transition disabled:opacity-50"
              title="Auto-populate Pre-Buy Entry, Stop Loss, and Target Price from key S/R zones"
            >
              {savedKey === "auto_draft" ? (
                <>
                  <Check className="w-3 h-3 text-emerald-400" />
                  Plan Drafted!
                </>
              ) : (
                <>
                  <Sparkles className="w-3 h-3" />
                  Auto-Draft Plan
                </>
              )}
            </button>
          )}
        </div>

        {srRows.length === 0 ? (
          <div className="py-12 text-center text-xs text-slate-500">
            No historical price levels available.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-slate-800/80 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  <th className="py-2.5 px-4 text-left">Level &amp; Confluence</th>
                  <th className="py-2.5 px-3 text-right">Price</th>
                  <th className="py-2.5 px-3 text-right">Distance</th>
                  {onStageLevel && <th className="py-2.5 px-4 text-right">Pre-Buy</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {srRows.map((row, idx) => {
                  const isRes = row.type === "Resistance";
                  const isCur = row.type === "Current";
                  const isSup = row.type === "Support";
                  const typeColor = isRes
                    ? "text-rose-400 font-semibold"
                    : isCur
                    ? "text-sky-400 font-semibold"
                    : "text-emerald-400 font-semibold";

                  const dist = row.distance_pct;
                  const distStr =
                    dist === null || dist === undefined
                      ? "—"
                      : `${dist >= 0 ? "+" : ""}${(dist * 100).toFixed(1)}%`;

                  const touches = row.touches ?? 1;
                  const confList = row.confluence ?? [];
                  const entryKey = `sr-entry-${idx}`;
                  const stopKey = `sr-stop-${idx}`;
                  const targetKey = `sr-target-${idx}`;

                  return (
                    <tr
                      key={`${row.type}-${row.level}-${idx}`}
                      className={isCur ? "bg-slate-900/60" : "hover:bg-slate-800/30"}
                    >
                      <td className="py-2.5 px-4">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className={typeColor}>{row.type}</span>
                          {!isCur && (
                            <span
                              className={`px-1.5 py-0.5 rounded border text-[9px] font-bold ${strengthBadgeCls(
                                row.strength
                              )}`}
                            >
                              {row.strength || "Minor"}
                              {touches >= 2 ? ` · ${touches}x` : ""}
                            </span>
                          )}
                          {!isCur &&
                            confList.slice(0, 2).map((tag) => (
                              <span
                                key={tag}
                                className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[9px] text-slate-300 font-medium"
                              >
                                {tag}
                              </span>
                            ))}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums font-semibold text-slate-100">
                        {fmtPrice(row.level)}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums text-slate-400">
                        {distStr}
                      </td>
                      {onStageLevel && (
                        <td className="py-2.5 px-4 text-right">
                          {isSup ? (
                            <div className="inline-flex items-center justify-end gap-1">
                              <button
                                type="button"
                                onClick={() =>
                                  void triggerStage(entryKey, {
                                    target_entry: Number(row.level.toFixed(2)),
                                  })
                                }
                                className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-cyan-500/20 border border-slate-700 hover:border-cyan-500/40 text-[10px] font-semibold text-cyan-300 transition"
                                title={`Set Target Entry to ${fmtPrice(row.level)}`}
                              >
                                {savedKey === entryKey ? "Saved" : "Entry"}
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  void triggerStage(stopKey, {
                                    stop_loss: Number(row.level.toFixed(2)),
                                  })
                                }
                                className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-rose-500/20 border border-slate-700 hover:border-rose-500/40 text-[10px] font-semibold text-rose-300 transition"
                                title={`Set Stop Loss to ${fmtPrice(row.level)}`}
                              >
                                {savedKey === stopKey ? "Saved" : "Stop"}
                              </button>
                            </div>
                          ) : isRes ? (
                            <button
                              type="button"
                              onClick={() =>
                                void triggerStage(targetKey, {
                                  price_target: Number(row.level.toFixed(2)),
                                })
                              }
                              className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-emerald-500/20 border border-slate-700 hover:border-emerald-500/40 text-[10px] font-semibold text-emerald-300 transition"
                              title={`Set Target Price to ${fmtPrice(row.level)}`}
                            >
                              {savedKey === targetKey ? "Saved" : "Target"}
                            </button>
                          ) : (
                            <span className="text-slate-600">—</span>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
