import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  Bookmark,
  Check,
  Loader2,
  ShieldAlert,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  PortfolioHoldingItem,
  PortfolioSwapExecuteResponse,
  PortfolioSwapSimulateResponse,
  PositionSleeve,
  PreBuyItem,
  StockSummary,
  SwapFundingLegInput,
  SwapSuggestedCandidate,
} from "../types";
import { fmtNum, fmtPrice } from "../utils/format";

export interface SwapSimulatorSeed {
  buySymbol?: string;
  sellSymbol?: string;
  plannedAmount?: number;
  sleeve?: PositionSleeve | string;
  nonce: number;
}

interface Props {
  open: boolean;
  seed: SwapSimulatorSeed | null;
  holdings: PortfolioHoldingItem[];
  prebuyItems: PreBuyItem[];
  watchlist: StockSummary[];
  onClose: () => void;
  onExecuted: (res: PortfolioSwapExecuteResponse) => void;
  onStageInPreBuy?: (symbol: string, sleeve?: PositionSleeve) => Promise<void>;
}

function fmtUsdSigned(val: number): string {
  const sign = val >= 0 ? "+" : "-";
  return `${sign}$${Math.abs(Math.round(val)).toLocaleString("en-US")}`;
}

function fmtUsd(val: number): string {
  return `$${Math.round(val).toLocaleString("en-US")}`;
}

export const SwapSimulatorModal: React.FC<Props> = ({
  open,
  seed,
  holdings,
  prebuyItems,
  watchlist,
  onClose,
  onExecuted,
  onStageInPreBuy,
}) => {
  const [buySymbol, setBuySymbol] = useState("");
  const [buySleeve, setBuySleeve] = useState<PositionSleeve>("core");
  const [buyDollars, setBuyDollars] = useState("15000");
  const [fundingTab, setFundingTab] = useState<"exits" | "trims">("exits");
  const [legs, setLegs] = useState<SwapFundingLegInput[]>([]);
  const [sim, setSim] = useState<PortfolioSwapSimulateResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [simError, setSimError] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [removeFromPrebuy, setRemoveFromPrebuy] = useState(true);
  const [executing, setExecuting] = useState(false);
  const [staging, setStaging] = useState(false);

  const buyCandidates = useMemo(() => {
    const seen = new Set<string>();
    const list: Array<{ symbol: string; name: string; tag: string; price?: number | null; planned?: number | null; sleeve?: PositionSleeve }> = [];
    for (const pb of prebuyItems) {
      const sym = pb.symbol.toUpperCase();
      if (seen.has(sym)) continue;
      seen.add(sym);
      list.push({
        symbol: sym,
        name: pb.name || sym,
        tag: pb.in_buy_zone ? "Antechamber · Buy Zone" : "Antechamber",
        price: pb.price,
        planned: pb.planned_amount,
        sleeve: (pb.sleeve as PositionSleeve) || "core",
      });
    }
    for (const st of watchlist) {
      const sym = st.symbol.toUpperCase();
      if (seen.has(sym)) continue;
      seen.add(sym);
      list.push({
        symbol: sym,
        name: st.name || sym,
        tag: "Watchlist",
        price: st.price,
      });
    }
    return list;
  }, [prebuyItems, watchlist]);

  const holdingBySym = useMemo(() => {
    const m: Record<string, PortfolioHoldingItem> = {};
    for (const h of holdings) m[h.symbol.toUpperCase()] = h;
    return m;
  }, [holdings]);

  const prebuyBySym = useMemo(() => {
    const m: Record<string, PreBuyItem> = {};
    for (const p of prebuyItems) m[p.symbol.toUpperCase()] = p;
    return m;
  }, [prebuyItems]);

  useEffect(() => {
    if (!open) return;
    const defaultBuy =
      seed?.buySymbol?.toUpperCase() ||
      prebuyItems[0]?.symbol?.toUpperCase() ||
      watchlist.find((s) => !holdingBySym[s.symbol.toUpperCase()])?.symbol?.toUpperCase() ||
      watchlist[0]?.symbol?.toUpperCase() ||
      "";
    const pbMatch = defaultBuy ? prebuyBySym[defaultBuy] : undefined;
    const rawSleeve =
      (seed?.sleeve || pbMatch?.sleeve || holdingBySym[defaultBuy]?.sleeve || "core").toLowerCase();
    const initSleeve: PositionSleeve =
      rawSleeve === "swing" || rawSleeve === "turnaround" ? rawSleeve : "core";
    const initDollars =
      seed?.plannedAmount && seed.plannedAmount > 0
        ? seed.plannedAmount
        : pbMatch?.planned_amount && pbMatch.planned_amount > 0
        ? pbMatch.planned_amount
        : 15000;

    setBuySymbol(defaultBuy);
    setBuySleeve(initSleeve);
    setBuyDollars(String(Math.round(initDollars)));
    setConfirmOpen(false);
    setSimError(null);
    setRemoveFromPrebuy(true);
    if (seed?.sellSymbol) {
      const sSym = seed.sellSymbol.toUpperCase();
      const held = holdingBySym[sSym];
      const isOverweight = (held?.risk_flags || []).some((f) => f.startsWith("Position Cap") || f === "Sector Cap");
      setFundingTab(isOverweight ? "trims" : "exits");
      setLegs([{ symbol: sSym, mode: isOverweight ? "trim" : "full_exit", shares: held?.shares }]);
    } else {
      setLegs([]);
      setFundingTab("exits");
    }
  }, [open, seed?.nonce]);

  useEffect(() => {
    if (!open || !buySymbol.trim()) return;
    let cancelled = false;
    setLoading(true);
    setSimError(null);
    const timer = window.setTimeout(() => {
      const amtNum = Number(buyDollars);
      api
        .simulatePortfolioSwap({
          buy_symbol: buySymbol.trim().toUpperCase(),
          buy_amount_usd: Number.isFinite(amtNum) && amtNum >= 0 ? amtNum : 0,
          buy_sleeve: buySleeve,
          funding_legs: legs,
        })
        .then((res) => {
          if (!cancelled) setSim(res);
        })
        .catch((err) => {
          if (!cancelled) {
            setSimError(err instanceof Error ? err.message : "Failed to simulate swap");
          }
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, buySymbol, buyDollars, buySleeve, legs]);

  const activeLegMap = useMemo(() => {
    const m: Record<string, SwapFundingLegInput> = {};
    for (const l of legs) m[l.symbol.toUpperCase()] = l;
    return m;
  }, [legs]);

  const selectedCandidate = useMemo(
    () => buyCandidates.find((c) => c.symbol === buySymbol.toUpperCase()),
    [buyCandidates, buySymbol]
  );

  if (!open) return null;

  const basePlanned =
    prebuyBySym[buySymbol.toUpperCase()]?.planned_amount ||
    seed?.plannedAmount ||
    20000;

  const handleToggleCandidate = (cand: SwapSuggestedCandidate, mode: "full_exit" | "trim") => {
    setConfirmOpen(false);
    setLegs((prev) => {
      const existing = prev.find((l) => l.symbol === cand.symbol);
      if (existing && existing.mode === mode) {
        return prev.filter((l) => l.symbol !== cand.symbol);
      }
      const nextLeg: SwapFundingLegInput =
        mode === "full_exit"
          ? { symbol: cand.symbol, mode: "full_exit", shares: cand.shares, price: cand.price }
          : {
              symbol: cand.symbol,
              mode: "trim",
              shares:
                cand.recommended_trim_shares && cand.recommended_trim_shares > 0
                  ? cand.recommended_trim_shares
                  : Math.round(cand.shares * 0.25 * 100) / 100,
              price: cand.price,
            };
      return [...prev.filter((l) => l.symbol !== cand.symbol), nextLeg];
    });
  };

  const handleUpdateLegShares = (symbol: string, rawShares: string) => {
    setConfirmOpen(false);
    const val = Number(rawShares);
    setLegs((prev) =>
      prev.map((l) => {
        if (l.symbol !== symbol) return l;
        const held = holdingBySym[symbol]?.shares ?? 0;
        const clamped = Number.isFinite(val) ? Math.max(0, Math.min(held, val)) : 0;
        return {
          ...l,
          mode: clamped >= held - 1e-6 ? "full_exit" : "trim",
          shares: clamped,
        };
      })
    );
  };

  const handleExecuteSwap = async () => {
    if (!sim || sim.buy_shares <= 0 || sim.buy_price <= 0) return;
    setExecuting(true);
    setSimError(null);
    try {
      const pb = prebuyBySym[sim.buy_symbol];
      const res = await api.executePortfolioSwap({
        buy_symbol: sim.buy_symbol,
        buy_shares: sim.buy_shares,
        buy_price: sim.buy_price,
        buy_sleeve: buySleeve,
        stop_loss: pb?.stop_loss ?? null,
        price_target: pb?.price_target ?? null,
        adjust_cash: true,
        remove_from_prebuy: removeFromPrebuy,
        funding_legs: legs,
      });
      onExecuted(res);
      onClose();
    } catch (err) {
      setSimError(err instanceof Error ? err.message : "Swap execution failed");
    } finally {
      setExecuting(false);
    }
  };

  const handleStage = async () => {
    if (!onStageInPreBuy || !buySymbol) return;
    setStaging(true);
    try {
      await onStageInPreBuy(buySymbol, buySleeve);
    } finally {
      setStaging(false);
    }
  };

  const isStaged = Boolean(prebuyBySym[buySymbol.toUpperCase()]);
  const candidateRows =
    fundingTab === "exits" ? sim?.suggested_full_exits ?? [] : sim?.suggested_trims ?? [];

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5"
      role="dialog"
      aria-modal="true"
      aria-label="One-In One-Out Swap Simulator"
    >
      <div className="w-full max-w-4xl max-h-[92vh] bg-[#0b1220] border border-slate-700/80 rounded-2xl shadow-2xl flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between gap-3 bg-slate-950/70">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center text-cyan-300">
              <ArrowLeftRight className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-100">
                One-In / One-Out Swap Simulator
              </h2>
              <p className="text-[11px] text-slate-400">
                Preview exits, overweight trims &amp; cash impact against your Investor Playbook before committing.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition"
            aria-label="Close Swap Simulator"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {simError && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/40 text-xs text-rose-200 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{simError}</span>
            </div>
          )}

          {/* Top Grid: Buy Leg + Live Before/After Impact */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            {/* Left 5 cols: Buy Candidate */}
            <div className="lg:col-span-5 bg-slate-900/60 border border-slate-800 rounded-xl p-3.5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-300">
                  1. Buy / Add Candidate
                </span>
                {loading && <Loader2 className="w-3.5 h-3.5 animate-spin text-cyan-400" />}
              </div>

              <div className="space-y-2">
                <select
                  value={buySymbol}
                  onChange={(e) => {
                    const nextSym = e.target.value.toUpperCase();
                    setBuySymbol(nextSym);
                    const pb = prebuyBySym[nextSym];
                    if (pb?.planned_amount && pb.planned_amount > 0) {
                      setBuyDollars(String(Math.round(pb.planned_amount)));
                    }
                    if (pb?.sleeve) setBuySleeve(pb.sleeve as PositionSleeve);
                    setConfirmOpen(false);
                  }}
                  className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 font-semibold focus:outline-none focus:border-cyan-500"
                >
                  {buyCandidates.map((c) => (
                    <option key={c.symbol} value={c.symbol}>
                      {c.symbol} — {c.name} ({c.tag})
                    </option>
                  ))}
                </select>

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                      Sleeve
                    </label>
                    <select
                      value={buySleeve}
                      onChange={(e) => {
                        setBuySleeve(e.target.value as PositionSleeve);
                        setConfirmOpen(false);
                      }}
                      className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100"
                    >
                      <option value="core">Core Compounder</option>
                      <option value="swing">Tactical Swing</option>
                      <option value="turnaround">Turnaround / Income</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                      Buy Amount ($)
                    </label>
                    <input
                      type="number"
                      min={0}
                      step={500}
                      value={buyDollars}
                      onChange={(e) => {
                        setBuyDollars(e.target.value);
                        setConfirmOpen(false);
                      }}
                      className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 tabular-nums font-semibold"
                    />
                  </div>
                </div>

                {/* Quick tranche size presets */}
                <div className="flex flex-wrap items-center justify-between gap-1.5 pt-0.5 text-[10.5px]">
                  <span className="text-slate-400 tabular-nums">
                    {sim
                      ? `${sim.buy_shares.toFixed(2)} sh @ ${fmtPrice(sim.buy_price)}`
                      : selectedCandidate?.price
                      ? `Px ${fmtPrice(selectedCandidate.price)}`
                      : ""}
                  </span>
                  <div className="flex items-center gap-1">
                    {[
                      { label: "1/3", val: Math.round(basePlanned / 3) },
                      { label: "1/2", val: Math.round(basePlanned / 2) },
                      { label: "Full", val: Math.round(basePlanned) },
                    ].map((preset) => (
                      <button
                        key={preset.label}
                        type="button"
                        onClick={() => {
                          setBuyDollars(String(preset.val));
                          setConfirmOpen(false);
                        }}
                        className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium"
                      >
                        {preset.label}
                      </button>
                    ))}
                  </div>
                </div>

                {sim && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-800/80 text-[10.5px]">
                    {sim.buy_sector && (
                      <span className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300">
                        {sim.buy_sector}
                      </span>
                    )}
                    {sim.buy_composite_score != null && (
                      <span className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-cyan-300 tabular-nums">
                        Score {sim.buy_composite_score.toFixed(0)}
                      </span>
                    )}
                    {sim.buy_macro_sector_stance && sim.buy_macro_sector_stance !== "neutral" && (
                      <span
                        className={`px-1.5 py-0.5 rounded border capitalize ${
                          sim.buy_macro_sector_stance === "tailwind"
                            ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                            : "bg-rose-500/15 border-rose-500/35 text-rose-300"
                        }`}
                      >
                        Macro {sim.buy_macro_sector_stance}
                      </span>
                    )}
                    {sim.buy_no_fly_matches.length > 0 && (
                      <span className="px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-500/45 text-rose-200 font-semibold">
                        No-Fly Match
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>

            {/* Right 7 cols: Before -> After Metrics */}
            <div className="lg:col-span-7 bg-slate-900/60 border border-slate-800 rounded-xl p-3.5 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
                  Live Portfolio Impact (Before → After)
                </span>
                {sim && (
                  <span className="text-[11px] text-slate-400 tabular-nums">
                    Proceeds {fmtUsd(sim.total_proceeds_usd)} · Net Cash{" "}
                    <strong className={sim.net_cash_delta_usd >= 0 ? "text-emerald-300" : "text-amber-300"}>
                      {fmtUsdSigned(sim.net_cash_delta_usd)}
                    </strong>
                  </span>
                )}
              </div>

              {sim ? (
                <>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
                    <div className="p-2 rounded-lg bg-slate-950/75 border border-slate-800/90">
                      <div className="text-[10px] uppercase text-slate-500">Positions</div>
                      <div className="font-bold tabular-nums text-slate-100 mt-0.5 flex items-center gap-1">
                        <span>{sim.holdings_count_before}</span>
                        <ArrowRight className="w-3 h-3 text-slate-500" />
                        <span
                          className={
                            sim.holdings_count_after > sim.max_holdings
                              ? "text-rose-400"
                              : "text-emerald-300"
                          }
                        >
                          {sim.holdings_count_after}/{sim.max_holdings}
                        </span>
                      </div>
                    </div>

                    <div className="p-2 rounded-lg bg-slate-950/75 border border-slate-800/90">
                      <div className="text-[10px] uppercase text-slate-500">
                        Cash vs ${Math.round(sim.cash_buffer_usd / 1000)}k Reserve
                      </div>
                      <div className="font-bold tabular-nums text-slate-100 mt-0.5 flex items-center gap-1">
                        <span>{fmtUsd(sim.cash_before)}</span>
                        <ArrowRight className="w-3 h-3 text-slate-500" />
                        <span
                          className={
                            sim.cash_after < 0
                              ? "text-rose-400"
                              : sim.cash_after < sim.cash_buffer_usd
                              ? "text-amber-300"
                              : "text-emerald-300"
                          }
                        >
                          {fmtUsd(sim.cash_after)}
                        </span>
                      </div>
                    </div>

                    <div className="p-2 rounded-lg bg-slate-950/75 border border-slate-800/90">
                      <div className="text-[10px] uppercase text-slate-500">
                        {sim.buy_symbol} Weight (Cap {sim.buy_cap_pct.toFixed(0)}%)
                      </div>
                      <div className="font-bold tabular-nums text-slate-100 mt-0.5 flex items-center gap-1">
                        <span>{sim.buy_weight_before_pct.toFixed(1)}%</span>
                        <ArrowRight className="w-3 h-3 text-slate-500" />
                        <span
                          className={
                            sim.buy_weight_after_pct > sim.buy_cap_pct
                              ? "text-rose-400"
                              : sim.buy_weight_after_pct < sim.min_position_weight_pct
                              ? "text-cyan-300"
                              : "text-emerald-300"
                          }
                        >
                          {sim.buy_weight_after_pct.toFixed(1)}%
                        </span>
                      </div>
                    </div>

                    <div className="p-2 rounded-lg bg-slate-950/75 border border-slate-800/90">
                      <div className="text-[10px] uppercase text-slate-500">
                        {sim.buy_sector || "Sector"} (Cap {sim.max_sector_weight_pct.toFixed(0)}%)
                      </div>
                      <div className="font-bold tabular-nums text-slate-100 mt-0.5 flex items-center gap-1">
                        <span>{sim.buy_sector_weight_before_pct.toFixed(1)}%</span>
                        <ArrowRight className="w-3 h-3 text-slate-500" />
                        <span
                          className={
                            sim.buy_sector_weight_after_pct > sim.max_sector_weight_pct
                              ? "text-amber-300"
                              : "text-slate-100"
                          }
                        >
                          {sim.buy_sector_weight_after_pct.toFixed(1)}%
                        </span>
                      </div>
                    </div>

                    <div className="p-2 rounded-lg bg-slate-950/75 border border-slate-800/90">
                      <div className="text-[10px] uppercase text-slate-500">
                        Score · Beta ({sim.target_beta_min.toFixed(2)}–{sim.target_beta_max.toFixed(2)})
                      </div>
                      <div className="font-bold tabular-nums text-slate-100 mt-0.5">
                        {sim.weighted_score_before != null ? sim.weighted_score_before.toFixed(1) : "—"} →{" "}
                        <span className="text-cyan-300">
                          {sim.weighted_score_after != null ? sim.weighted_score_after.toFixed(1) : "—"}
                        </span>{" "}
                        <span className="text-[10.5px] font-normal text-slate-400">
                          (β {fmtNum(sim.weighted_beta_after, 2)})
                        </span>
                      </div>
                    </div>

                    <div className="p-2 rounded-lg bg-slate-950/75 border border-slate-800/90">
                      <div className="text-[10px] uppercase text-slate-500">Macro Tailwind · Est P&amp;L</div>
                      <div className="font-bold tabular-nums text-slate-100 mt-0.5">
                        <span className="text-emerald-300">{sim.tailwind_weight_after_pct.toFixed(0)}%</span>
                        <span className="text-slate-500 font-normal"> · </span>
                        <span className={sim.estimated_realized_pnl_usd >= 0 ? "text-emerald-300" : "text-rose-300"}>
                          {fmtUsdSigned(sim.estimated_realized_pnl_usd)}
                        </span>
                      </div>
                    </div>
                  </div>

                  {sim.warnings.length > 0 && (
                    <div className="space-y-1 pt-1">
                      {sim.warnings.map((w) => (
                        <div
                          key={w.code}
                          className={`px-2.5 py-1.5 rounded-lg border text-[11px] flex items-start gap-2 ${
                            w.severity === "critical"
                              ? "bg-rose-500/10 border-rose-500/40 text-rose-200"
                              : w.severity === "warning"
                              ? "bg-amber-500/10 border-amber-500/35 text-amber-200"
                              : "bg-slate-800/70 border-slate-700 text-slate-300"
                          }`}
                        >
                          <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                          <div>
                            <strong>{w.title}:</strong> {w.detail}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <div className="text-xs text-slate-500 py-6 text-center">
                  Select a candidate ticker to preview Playbook impact.
                </div>
              )}
            </div>
          </div>

          {/* Active Selected Funding Legs */}
          {legs.length > 0 && (
            <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3 space-y-2">
              <div className="flex items-center justify-between text-[11px]">
                <span className="font-bold uppercase tracking-wider text-amber-300">
                  Selected Funding Legs ({legs.length})
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setLegs([]);
                    setConfirmOpen(false);
                  }}
                  className="text-slate-400 hover:text-rose-300"
                >
                  Clear All (Cash Only)
                </button>
              </div>
              <div className="space-y-1.5">
                {legs.map((l) => {
                  const held = holdingBySym[l.symbol];
                  const lp = sim?.funding_legs.find((x) => x.symbol === l.symbol);
                  const maxSh = held?.shares ?? l.shares ?? 0;
                  return (
                    <div
                      key={l.symbol}
                      className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-slate-950/80 border border-slate-800 text-xs"
                    >
                      <div className="flex items-center gap-2">
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-bold uppercase ${
                            l.mode === "full_exit"
                              ? "bg-rose-500/20 border border-rose-500/40 text-rose-200"
                              : "bg-amber-500/20 border border-amber-500/40 text-amber-200"
                          }`}
                        >
                          {l.mode === "full_exit" ? "Full Exit" : "Trim"}
                        </span>
                        <span className="font-bold text-slate-100">{l.symbol}</span>
                        <span className="text-[11px] text-slate-400 tabular-nums">
                          (held {maxSh.toFixed(2)} sh @ {fmtPrice(lp?.price ?? held?.price ?? 0)})
                        </span>
                      </div>

                      <div className="flex items-center gap-2">
                        <label className="text-[10.5px] text-slate-400">Sell sh:</label>
                        <input
                          type="number"
                          min={0}
                          max={maxSh}
                          step="any"
                          value={l.shares ?? maxSh}
                          onChange={(e) => handleUpdateLegShares(l.symbol, e.target.value)}
                          className="w-24 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 tabular-nums text-right"
                        />
                        {lp && (
                          <span className="text-[11px] text-emerald-300 font-semibold tabular-nums w-20 text-right">
                            +{fmtUsd(lp.proceeds_usd)}
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => setLegs((prev) => prev.filter((x) => x.symbol !== l.symbol))}
                          className="p-1 text-slate-500 hover:text-rose-300"
                          title="Remove leg"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Funding Candidate Picker */}
          <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-3.5 py-2 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 bg-slate-950/60">
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setFundingTab("exits")}
                  className={`px-2.5 py-1 rounded-md text-xs font-semibold transition ${
                    fundingTab === "exits"
                      ? "bg-rose-500/20 border border-rose-500/45 text-rose-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Full-Exit Candidates ({sim?.suggested_full_exits.length ?? holdings.length})
                </button>
                <button
                  type="button"
                  onClick={() => setFundingTab("trims")}
                  className={`px-2.5 py-1 rounded-md text-xs font-semibold transition ${
                    fundingTab === "trims"
                      ? "bg-amber-500/20 border border-amber-500/45 text-amber-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Overweight Trims ({sim?.suggested_trims.length ?? 0})
                </button>
              </div>
              <button
                type="button"
                onClick={() => {
                  setLegs([]);
                  setConfirmOpen(false);
                }}
                className={`px-2.5 py-1 rounded-md text-[11px] font-medium border transition ${
                  legs.length === 0
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                Cash Only (No Sells)
              </button>
            </div>

            {candidateRows.length === 0 ? (
              <div className="p-5 text-center text-xs text-slate-500">
                {fundingTab === "trims"
                  ? "No holdings currently exceed your Core, Swing, or Sector weight caps."
                  : "No current holdings available to displace."}
              </div>
            ) : (
              <div className="max-h-56 overflow-y-auto divide-y divide-slate-800/70">
                {candidateRows.map((c) => {
                  const active = activeLegMap[c.symbol];
                  return (
                    <div
                      key={c.symbol}
                      className="px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-xs hover:bg-slate-800/35"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-bold text-slate-100">{c.symbol}</span>
                          <span className="text-[11px] text-slate-400 truncate max-w-[160px]">
                            {c.name}
                          </span>
                          <span className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-300 capitalize">
                            {c.sleeve} · {c.weight_pct.toFixed(1)}%
                          </span>
                          <span className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-cyan-300 tabular-nums">
                            Score {c.composite_score != null ? c.composite_score.toFixed(0) : "—"}
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-400 mt-0.5">
                          {c.reason} · Value {fmtUsd(c.market_value)}
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => handleToggleCandidate(c, "full_exit")}
                          className={`px-2 py-1 rounded border text-[11px] font-semibold transition ${
                            active?.mode === "full_exit"
                              ? "bg-rose-500 border-rose-400 text-slate-950"
                              : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-rose-200"
                          }`}
                        >
                          {active?.mode === "full_exit" ? "✓ Full Exit" : `Exit (${fmtUsd(c.market_value)})`}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleToggleCandidate(c, "trim")}
                          className={`px-2 py-1 rounded border text-[11px] font-semibold transition ${
                            active?.mode === "trim"
                              ? "bg-amber-500 border-amber-400 text-slate-950"
                              : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-amber-200"
                          }`}
                        >
                          {active?.mode === "trim"
                            ? "✓ Trim Selected"
                            : c.recommended_trim_usd
                            ? `Trim to Cap (+${fmtUsd(c.recommended_trim_usd)})`
                            : "Trim 25%"}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Footer Actions */}
        <div className="px-4 py-3 border-t border-slate-800 bg-slate-950/80 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3 text-slate-400">
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={removeFromPrebuy}
                onChange={(e) => setRemoveFromPrebuy(e.target.checked)}
                className="rounded border-slate-700 bg-slate-900 text-cyan-500"
              />
              <span>Clear {buySymbol || "candidate"} from Antechamber on execute</span>
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!isStaged && onStageInPreBuy && buySymbol && (
              <button
                type="button"
                disabled={staging}
                onClick={() => void handleStage()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-200 font-semibold disabled:opacity-50"
              >
                <Bookmark className="w-3.5 h-3.5" />
                {staging ? "Staging..." : "Stage in Antechamber"}
              </button>
            )}

            {!confirmOpen ? (
              <button
                type="button"
                disabled={!sim || sim.buy_shares <= 0 || executing}
                onClick={() => setConfirmOpen(true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold disabled:opacity-40 transition"
              >
                <Sparkles className="w-3.5 h-3.5" />
                Execute Atomic Swap
              </button>
            ) : (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setConfirmOpen(false)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-800 text-slate-300 font-medium"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={executing || !sim}
                  onClick={() => void handleExecuteSwap()}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold disabled:opacity-50"
                >
                  {executing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                  {executing
                    ? "Recording..."
                    : `Confirm: ${legs.length > 0 ? `${legs.length} Sell + ` : ""}Buy ${sim?.buy_shares.toFixed(2)} ${sim?.buy_symbol}`}
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
