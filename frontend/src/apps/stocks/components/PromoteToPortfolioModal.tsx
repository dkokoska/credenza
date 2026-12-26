import React, { useEffect, useRef, useState } from "react";
import { ArrowLeftRight, ArrowRightCircle, Check, Loader2, ShieldAlert, X } from "lucide-react";
import { api } from "../api";
import type { SwapSimulatorSeed } from "./SwapSimulatorModal";
import {
  LeanGuardrailsStrip,
  loadGuardrailPrefs,
  persistGuardrailPrefsToServer,
  syncGuardrailPrefsFromServer,
} from "./LeanGuardrailsStrip";
import type {
  GuardrailVerifyResponse,
  PortfolioHoldingItem,
  PreBuyItem,
  PreBuyPromoteResponse,
  PreBuyTradeImpactResponse,
  SymbolEntryGuard,
} from "../types";
import { fmtNum, fmtPrice } from "../utils/format";

interface Props {
  item: PreBuyItem | null;
  portfolioCash: number;
  existingHolding?: PortfolioHoldingItem;
  holdingsCount?: number;
  maxHoldings?: number;
  onOpenSwapSimulator?: (seed?: Partial<SwapSimulatorSeed>) => void;
  onClose: () => void;
  onPromoted: (res: PreBuyPromoteResponse) => void;
}

function sanitizeDecimalInput(raw: string): string {
  const stripped = raw.replace(/[$,\s]/g, "").replace(/[^0-9.]/g, "");
  const dotIdx = stripped.indexOf(".");
  if (dotIdx === -1) return stripped;
  return stripped.slice(0, dotIdx + 1) + stripped.slice(dotIdx + 1).replace(/\./g, "");
}

export const PromoteToPortfolioModal: React.FC<Props> = ({
  item,
  portfolioCash,
  existingHolding,
  holdingsCount,
  maxHoldings,
  onOpenSwapSimulator,
  onClose,
  onPromoted,
}) => {
  const [shares, setShares] = useState("");
  const [baseShares, setBaseShares] = useState<number>(0);
  const [entryMode, setEntryMode] = useState<"shares" | "dollars">("shares");
  const [dollarInput, setDollarInput] = useState("");
  const [avgCost, setAvgCost] = useState("");
  const [stopLoss, setStopLoss] = useState("");
  const [priceTarget, setPriceTarget] = useState("");
  const [notes, setNotes] = useState("");
  const [deductCash, setDeductCash] = useState(true);
  const sharesInputRef = useRef<HTMLInputElement>(null);
  const existingHoldingRef = useRef(existingHolding);
  existingHoldingRef.current = existingHolding;
  const itemRef = useRef(item);
  itemRef.current = item;
  const [entryGuard, setEntryGuard] = useState<SymbolEntryGuard | null>(null);
  const [tradeImpact, setTradeImpact] = useState<PreBuyTradeImpactResponse | null>(null);
  const [impactLoading, setImpactLoading] = useState(false);
  const [maxPosPct, setMaxPosPct] = useState(() => String(loadGuardrailPrefs().maxPositionPct));
  const [minCashBuf, setMinCashBuf] = useState(() => String(loadGuardrailPrefs().minCashBufferUsd));
  const [minRr, setMinRr] = useState(() => String(loadGuardrailPrefs().minRr));
  const [guardrailRes, setGuardrailRes] = useState<GuardrailVerifyResponse | null>(null);
  const [guardrailLoading, setGuardrailLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const curItem = itemRef.current;
    const curHolding = existingHoldingRef.current;
    if (!curItem) return;
    const defaultCost = curItem.price ?? curItem.target_entry ?? 0;
    const defaultSharesNum =
      curItem.est_shares && curItem.est_shares > 0
        ? curItem.est_shares
        : curItem.planned_amount && defaultCost > 0
        ? Math.round((curItem.planned_amount / defaultCost) * 10000) / 10000
        : 0;
    setAvgCost(defaultCost > 0 ? String(Number(defaultCost.toFixed(2))) : "");
    setShares(defaultSharesNum > 0 ? String(defaultSharesNum) : "");
    setBaseShares(defaultSharesNum > 0 ? defaultSharesNum : 0);
    setEntryMode("shares");
    setDollarInput("");
    const sl = curItem.stop_loss ?? curHolding?.stop_loss;
    const pt = curItem.price_target ?? curHolding?.price_target ?? curItem.model_base_target;
    setStopLoss(sl != null && sl > 0 ? String(Number(sl.toFixed(2))) : "");
    setPriceTarget(pt != null && pt > 0 ? String(Number(pt.toFixed(2))) : "");
    setNotes(curItem.notes || "");
    setDeductCash(true);
    setEntryGuard(null);
    setTradeImpact(null);
    const prefs = loadGuardrailPrefs();
    setMaxPosPct(
      curHolding?.target_weight_pct != null && curHolding.target_weight_pct > 0
        ? String(curHolding.target_weight_pct)
        : String(prefs.maxPositionPct)
    );
    setMinCashBuf(String(prefs.minCashBufferUsd));
    setMinRr(String(prefs.minRr));
    setGuardrailRes(null);
    setGuardrailLoading(false);
    setError(null);

    let active = true;
    api
      .getTacticalSignals({ symbol: curItem.symbol, limit: 1 })
      .then((res) => {
        if (!active) return;
        setEntryGuard(res.symbol_guard ?? null);
      })
      .catch(() => {
        // non-fatal
      });
    void syncGuardrailPrefsFromServer().then((remote) => {
      if (!active) return;
      if (!(curHolding?.target_weight_pct != null && curHolding.target_weight_pct > 0)) {
        setMaxPosPct(String(remote.maxPositionPct));
      }
      setMinCashBuf(String(remote.minCashBufferUsd));
      setMinRr(String(remote.minRr));
    });
    return () => {
      active = false;
    };
  }, [item?.symbol]);

  const sharesNumVal = Number(shares);
  const costNumVal = Number(avgCost);
  const liveTradeCost =
    Number.isFinite(sharesNumVal) && Number.isFinite(costNumVal) && sharesNumVal > 0 && costNumVal >= 0
      ? sharesNumVal * costNumVal
      : 0;

  useEffect(() => {
    if (!item) return;
    let active = true;
    setImpactLoading(true);
    const timer = window.setTimeout(() => {
      api
        .getPreBuyImpact(item.symbol, liveTradeCost, true)
        .then((res) => {
          if (active) setTradeImpact(res);
        })
        .catch(() => {
          if (active) setTradeImpact(null);
        })
        .finally(() => {
          if (active) setImpactLoading(false);
        });
    }, 280);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [item, liveTradeCost]);

  useEffect(() => {
    if (!item || liveTradeCost <= 0) {
      setGuardrailRes(null);
      setGuardrailLoading(false);
      return;
    }
    let active = true;
    const rawMaxPos = Number(maxPosPct);
    const maxPosNum =
      Number.isFinite(rawMaxPos) && rawMaxPos > 0 ? Math.min(100, Math.max(1, rawMaxPos)) : 15;
    const rawMinCash = Number(minCashBuf);
    const minCashNum =
      Number.isFinite(rawMinCash) && rawMinCash >= 0 ? rawMinCash : 0;
    const rawMinRr = Number(minRr);
    const minRrNum =
      Number.isFinite(rawMinRr) && rawMinRr >= 0.5 ? rawMinRr : 1.5;

    const slVal = stopLoss.trim() ? Number(stopLoss) : null;
    const ptVal = priceTarget.trim() ? Number(priceTarget) : null;
    const planPayload =
      slVal !== null &&
      ptVal !== null &&
      Number.isFinite(slVal) &&
      Number.isFinite(ptVal) &&
      Number.isFinite(costNumVal) &&
      costNumVal > 0
        ? {
            entry_usd: costNumVal,
            stop_usd: slVal,
            target_usd: ptVal,
            min_rr_bps: Math.round(minRrNum * 10000),
          }
        : undefined;

    setGuardrailLoading(true);
    const timer = window.setTimeout(() => {
      api
        .verifyGuardrails({
          symbol: item.symbol,
          use_live_portfolio: true,
          cash_usd: deductCash
            ? portfolioCash
            : Math.max(portfolioCash, minCashNum) + liveTradeCost,
          trade_amount_usd: liveTradeCost,
          max_position_bps: Math.round(maxPosNum * 100),
          min_cash_buffer_usd: minCashNum,
          plan: planPayload,
        })
        .then((res) => {
          if (active) setGuardrailRes(res);
        })
        .catch(() => {
          if (active) setGuardrailRes(null);
        })
        .finally(() => {
          if (active) setGuardrailLoading(false);
        });
    }, 260);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [
    item,
    liveTradeCost,
    costNumVal,
    stopLoss,
    priceTarget,
    deductCash,
    portfolioCash,
    maxPosPct,
    minCashBuf,
    minRr,
  ]);

  useEffect(() => {
    if (!item) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [item, onClose]);

  if (!item) return null;

  const sharesNum = Number(shares);
  const costNum = Number(avgCost);
  const totalCost =
    Number.isFinite(sharesNum) && Number.isFinite(costNum) && sharesNum > 0 && costNum >= 0
      ? sharesNum * costNum
      : 0;
  const exceedsCash = deductCash && totalCost > portfolioCash;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!Number.isFinite(sharesNum) || sharesNum <= 0) {
      setError("Enter a share count greater than 0.");
      return;
    }
    if (!Number.isFinite(costNum) || costNum < 0) {
      setError("Enter a valid execution cost basis (>= 0).");
      return;
    }
    const slNum = stopLoss.trim() ? Number(stopLoss) : null;
    const ptNum = priceTarget.trim() ? Number(priceTarget) : null;
    if (slNum !== null && (!Number.isFinite(slNum) || slNum < 0)) {
      setError("Enter a valid non-negative Stop Loss.");
      return;
    }
    if (ptNum !== null && (!Number.isFinite(ptNum) || ptNum < 0)) {
      setError("Enter a valid non-negative Price Target.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.promotePreBuy(item.symbol, {
        shares: sharesNum,
        avg_cost: costNum,
        stop_loss: slNum,
        price_target: ptNum,
        notes: notes.trim(),
        deduct_cash: deductCash,
        keep_in_prebuy: false,
        next_entry_step_pct: null,
      });
      onPromoted(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to promote holding");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/75 backdrop-blur-xs p-4">
      <div className="w-full max-w-md max-h-[92vh] overflow-y-auto bg-[#0b1120] border border-slate-700 rounded-2xl shadow-2xl">
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between gap-3 bg-[#0d1424]">
          <div className="flex items-center gap-2">
            <ArrowRightCircle className="w-5 h-5 text-emerald-400" />
            <div>
              <h2 className="text-sm font-bold text-slate-100">
                Promote {item.symbol} to Portfolio
              </h2>
              <p className="text-[11px] text-slate-400 truncate max-w-[280px]">
                {item.name || item.symbol} · Live {fmtPrice(item.price)}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="p-5 space-y-4 text-xs">
          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">
              {error}
            </div>
          )}

          {existingHolding && (
            <div className="p-2.5 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-200">
              Already own <strong>{fmtNum(existingHolding.shares, 4)}</strong> shares @{" "}
              <strong>{fmtPrice(existingHolding.avg_cost)}</strong>. Promoting will add shares using
              weighted average cost.
            </div>
          )}

          {entryGuard && (
            <div
              className={`p-3 rounded-xl border space-y-2 ${
                entryGuard.should_warn_full_size
                  ? "bg-amber-500/10 border-amber-500/40 text-amber-100"
                  : "bg-emerald-500/10 border-emerald-500/30 text-emerald-100"
              }`}
            >
              <div className="flex items-start gap-2">
                <ShieldAlert
                  className={`w-4 h-4 shrink-0 mt-0.5 ${
                    entryGuard.should_warn_full_size ? "text-amber-300" : "text-emerald-300"
                  }`}
                />
                <div className="space-y-1 min-w-0">
                  <div className="font-semibold text-[11px] leading-snug">
                    {entryGuard.guard_headline}
                  </div>
                  {entryGuard.guard_reasons.length > 0 && (
                    <ul className="space-y-0.5 text-[10px] text-slate-300 list-disc pl-4">
                      {entryGuard.guard_reasons.map((r, idx) => (
                        <li key={idx}>{r}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {(baseShares > 0 || (Number.isFinite(sharesNum) && sharesNum > 0)) && (
                <div className="flex flex-wrap items-center gap-1.5 pt-1">
                  <span className="text-[10px] text-slate-400 mr-1">Tranche sizing:</span>
                  {(
                    [
                      [1 / 3, "1/3 Starter"],
                      [0.5, "1/2 Tranche"],
                      [1.0, "Full Plan"],
                    ] as [number, string][]
                  ).map(([frac, lbl]) => {
                    const refBase = baseShares > 0 ? baseShares : sharesNum;
                    const sized = Math.max(0.0001, Math.round(refBase * frac * 100) / 100);
                    return (
                      <button
                        key={lbl}
                        type="button"
                        onClick={() => {
                          if (baseShares <= 0 && sharesNum > 0) setBaseShares(sharesNum);
                          const nextSh = frac >= 1 ? refBase : sized;
                          setShares(String(nextSh));
                          if (entryMode === "dollars" && costNum > 0) {
                            setDollarInput(String(Math.round(nextSh * costNum * 100) / 100));
                          }
                        }}
                        className={`px-2 py-0.5 rounded border text-[10px] font-semibold transition ${
                          Math.abs(entryGuard.recommended_tranche_fraction - frac) < 0.08
                            ? "bg-amber-400/20 border-amber-400/60 text-amber-200"
                            : "bg-slate-900/80 border-slate-700 text-slate-300 hover:text-white"
                        }`}
                      >
                        {lbl} ({frac >= 1 ? fmtNum(refBase, 2) : fmtNum(sized, 2)} sh)
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <div className="flex items-center justify-between gap-1">
                <span className="text-slate-400 font-medium">
                  {entryMode === "dollars" ? "Dollar Amount ($)" : "Shares Purchased"}
                </span>
                {costNum > 0 && (
                  <div className="inline-flex rounded border border-slate-700/80 bg-slate-900 p-0.5 text-[9px] font-semibold">
                    <button
                      type="button"
                      onClick={() => {
                        setEntryMode("shares");
                        window.setTimeout(() => sharesInputRef.current?.focus(), 0);
                      }}
                      className={`px-1.5 py-0.5 rounded transition ${
                        entryMode === "shares"
                          ? "bg-emerald-500/20 text-emerald-300"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      Shares
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEntryMode("dollars");
                        setDollarInput(
                          totalCost > 0 ? String(Math.round(totalCost * 100) / 100) : ""
                        );
                        window.setTimeout(() => sharesInputRef.current?.focus(), 0);
                      }}
                      className={`px-1.5 py-0.5 rounded transition ${
                        entryMode === "dollars"
                          ? "bg-emerald-500/20 text-emerald-300"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      By $
                    </button>
                  </div>
                )}
              </div>
              <div className="relative">
                {entryMode === "dollars" ? (
                  <input
                    ref={sharesInputRef}
                    type="text"
                    inputMode="decimal"
                    autoComplete="off"
                    autoFocus
                    value={dollarInput}
                    onFocus={(e) => e.currentTarget.select()}
                    onChange={(e) => {
                      const clean = sanitizeDecimalInput(e.target.value);
                      setDollarInput(clean);
                      const usd = Number(clean);
                      if (clean && Number.isFinite(usd) && usd > 0 && costNum > 0) {
                        setShares(String(Math.round((usd / costNum) * 10000) / 10000));
                      } else {
                        setShares("");
                      }
                    }}
                    placeholder="e.g. 5000"
                    className="w-full px-3 py-2 pr-8 rounded-lg bg-slate-950 border border-slate-700 text-sm font-semibold tabular-nums text-slate-100 focus:outline-none focus:border-emerald-400"
                  />
                ) : (
                  <input
                    ref={sharesInputRef}
                    type="text"
                    inputMode="decimal"
                    autoComplete="off"
                    autoFocus
                    required
                    value={shares}
                    onFocus={(e) => e.currentTarget.select()}
                    onChange={(e) => setShares(sanitizeDecimalInput(e.target.value))}
                    placeholder="e.g. 25"
                    className="w-full px-3 py-2 pr-8 rounded-lg bg-slate-950 border border-slate-700 text-sm font-semibold tabular-nums text-slate-100 focus:outline-none focus:border-emerald-400"
                  />
                )}
                {(entryMode === "dollars" ? dollarInput : shares) && (
                  <button
                    type="button"
                    onClick={() => {
                      if (entryMode === "dollars") {
                        setDollarInput("");
                        setShares("");
                      } else {
                        setShares("");
                      }
                      sharesInputRef.current?.focus();
                    }}
                    title="Clear"
                    className="absolute right-2 top-1/2 -translate-y-1/2 p-0.5 rounded text-slate-500 hover:text-slate-200 hover:bg-slate-800"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
              {entryMode === "dollars" && sharesNum > 0 && (
                <div className="text-[10px] text-emerald-300 tabular-nums">
                  = {fmtNum(sharesNum, 4)} sh
                </div>
              )}
            </div>

            <label className="space-y-1">
              <span className="text-slate-400 block font-medium">Execution Price ($)</span>
              <input
                type="text"
                inputMode="decimal"
                autoComplete="off"
                required
                value={avgCost}
                onFocus={(e) => e.currentTarget.select()}
                onChange={(e) => {
                  const clean = sanitizeDecimalInput(e.target.value);
                  setAvgCost(clean);
                  const nextCost = Number(clean);
                  if (entryMode === "dollars" && dollarInput && Number.isFinite(nextCost) && nextCost > 0) {
                    const usd = Number(dollarInput);
                    if (Number.isFinite(usd) && usd > 0) {
                      setShares(String(Math.round((usd / nextCost) * 10000) / 10000));
                    }
                  }
                }}
                placeholder="e.g. 185.50"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm font-semibold tabular-nums text-slate-100 focus:outline-none focus:border-emerald-400"
              />
            </label>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-slate-400 block font-medium">Stop Loss ($)</span>
              <input
                type="text"
                inputMode="decimal"
                autoComplete="off"
                value={stopLoss}
                onFocus={(e) => e.currentTarget.select()}
                onChange={(e) => setStopLoss(sanitizeDecimalInput(e.target.value))}
                placeholder="Optional"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 tabular-nums text-slate-100 focus:outline-none focus:border-rose-400"
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400 block font-medium">Take-Profit Target ($)</span>
              <input
                type="text"
                inputMode="decimal"
                autoComplete="off"
                value={priceTarget}
                onFocus={(e) => e.currentTarget.select()}
                onChange={(e) => setPriceTarget(sanitizeDecimalInput(e.target.value))}
                placeholder="Optional"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 tabular-nums text-slate-100 focus:outline-none focus:border-emerald-400"
              />
            </label>
          </div>

          <label className="space-y-1 block">
            <span className="text-slate-400 block font-medium">Position Notes</span>
            <input
              type="text"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Entry thesis / tranche notes"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-emerald-400"
            />
          </label>

          <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-slate-400">Trade Cost</span>
              <span className="font-bold text-slate-100 tabular-nums">
                ${totalCost.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-400">Available Portfolio Cash</span>
              <span className="font-semibold text-cyan-300 tabular-nums">
                ${portfolioCash.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </span>
            </div>
            <label className="flex items-center gap-2 pt-1 border-t border-slate-800/80 cursor-pointer text-slate-300">
              <input
                type="checkbox"
                checked={deductCash}
                onChange={(e) => setDeductCash(e.target.checked)}
                className="accent-emerald-400"
              />
              <span>Deduct trade cost from Portfolio Cash balance</span>
            </label>
            {exceedsCash && (
              <div className="text-[11px] text-amber-300">
                Note: Cost exceeds Portfolio Cash (${portfolioCash.toLocaleString("en-US", { maximumFractionDigits: 0 })}); cash will floor at $0.00.
              </div>
            )}
          </div>

          {(tradeImpact || impactLoading) && (
            <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 space-y-1.5 text-[11px]">
              <div className="flex items-center justify-between text-slate-400 font-semibold uppercase tracking-wider text-[10px]">
                <span>Post-Trade Portfolio Impact</span>
                {impactLoading && <Loader2 className="w-3 h-3 animate-spin text-cyan-400" />}
              </div>
              {tradeImpact && (
                <>
                  <div className="grid grid-cols-3 gap-2 tabular-nums">
                    <div>
                      <span className="text-slate-500 block text-[10px]">Cash After</span>
                      <span className="text-slate-200 font-semibold">
                        {tradeImpact.projected_cash_pct.toFixed(1)}%
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block text-[10px]">
                        {tradeImpact.sector || "Sector"} Wt
                      </span>
                      <span className="text-cyan-300 font-semibold">
                        {tradeImpact.current_sector_weight_pct.toFixed(1)}% →{" "}
                        {tradeImpact.projected_sector_weight_pct.toFixed(1)}%
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block text-[10px]">Beta / Corr</span>
                      <span className="text-slate-200 font-semibold">
                        {tradeImpact.projected_beta != null ? tradeImpact.projected_beta.toFixed(2) : "—"}
                        {tradeImpact.top_correlated_symbol && tradeImpact.top_correlation != null
                          ? ` · ${tradeImpact.top_correlated_symbol} ${tradeImpact.top_correlation.toFixed(2)}`
                          : ""}
                      </span>
                    </div>
                  </div>
                  {tradeImpact.warnings.length > 0 && (
                    <div className="space-y-0.5 pt-1 text-[10px] text-amber-300">
                      {tradeImpact.warnings.map((w, i) => (
                        <div key={i}>⚠ {w}</div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {totalCost > 0 && (
            <LeanGuardrailsStrip
              compact
              result={guardrailRes}
              loading={guardrailLoading}
              passSummary={
                stopLoss.trim() && priceTarget.trim()
                  ? `Cash buffer, ${maxPosPct || "15"}% cap, plan geometry & ${minRr || "1.5"}x R/R verified.`
                  : `Cash buffer & ${maxPosPct || "15"}% max position cap verified for ${item.symbol}.`
              }
              controls={
                <div className="grid grid-cols-3 gap-2 text-[11px]">
                  <label className="space-y-1">
                    <span className="text-slate-400 block">Max Pos (%)</span>
                    <input
                      type="text"
                      inputMode="decimal"
                      autoComplete="off"
                      value={maxPosPct}
                      onFocus={(e) => e.currentTarget.select()}
                      onChange={(e) => {
                        const raw = sanitizeDecimalInput(e.target.value);
                        setMaxPosPct(raw);
                        const num = Number(raw);
                        const hasTarget =
                          existingHoldingRef.current?.target_weight_pct != null &&
                          existingHoldingRef.current.target_weight_pct > 0;
                        if (Number.isFinite(num) && num >= 1 && !hasTarget) {
                          persistGuardrailPrefsToServer({ maxPositionPct: Math.min(100, num) });
                        }
                      }}
                      className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-400 block">Min Cash ($)</span>
                    <input
                      type="text"
                      inputMode="decimal"
                      autoComplete="off"
                      value={minCashBuf}
                      onFocus={(e) => e.currentTarget.select()}
                      onChange={(e) => {
                        const raw = sanitizeDecimalInput(e.target.value);
                        setMinCashBuf(raw);
                        const num = Number(raw);
                        if (Number.isFinite(num) && num >= 0) {
                          persistGuardrailPrefsToServer({ minCashBufferUsd: num });
                        }
                      }}
                      className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-400 block">Min R/R (x)</span>
                    <input
                      type="text"
                      inputMode="decimal"
                      autoComplete="off"
                      value={minRr}
                      onFocus={(e) => e.currentTarget.select()}
                      onChange={(e) => {
                        const raw = sanitizeDecimalInput(e.target.value);
                        setMinRr(raw);
                        const num = Number(raw);
                        if (Number.isFinite(num) && num >= 0.5) {
                          persistGuardrailPrefsToServer({ minRr: Math.min(20, num) });
                        }
                      }}
                      className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                    />
                  </label>
                </div>
              }
            />
          )}

          {((!existingHolding &&
            maxHoldings != null &&
            holdingsCount != null &&
            holdingsCount >= maxHoldings) ||
            (item.no_fly_matches?.length ?? 0) > 0) && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-950/35 px-3 py-2 text-[11px] text-amber-100 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-start gap-2">
                <ShieldAlert className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
                <div>
                  {!existingHolding && maxHoldings != null && holdingsCount != null && holdingsCount >= maxHoldings && (
                    <div>
                      <span className="font-semibold text-amber-200">
                        Holdings Cap ({holdingsCount}/{maxHoldings}):
                      </span>{" "}
                      Opening a new position exceeds your Playbook cap unless paired with a Full Exit.
                    </div>
                  )}
                  {(item.no_fly_matches?.length ?? 0) > 0 && (
                    <div>
                      <span className="font-semibold text-rose-200">No-Fly Match:</span>{" "}
                      {(item.no_fly_matches ?? []).join(", ")}.
                    </div>
                  )}
                </div>
              </div>
              {onOpenSwapSimulator && (
                <button
                  type="button"
                  onClick={() => {
                    const planned =
                      Number(shares) > 0 && Number(avgCost) > 0
                        ? Math.round(Number(shares) * Number(avgCost))
                        : item.planned_amount ?? undefined;
                    const sym = item.symbol;
                    const sleeve = item.sleeve;
                    onClose();
                    onOpenSwapSimulator({ buySymbol: sym, plannedAmount: planned, sleeve });
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-500/20 hover:bg-indigo-500/35 border border-indigo-400/45 text-indigo-100 font-semibold transition shrink-0"
                >
                  <ArrowLeftRight className="w-3 h-3" />
                  Open Swap Simulator
                </button>
              )}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-lg font-bold disabled:opacity-50 ${
                guardrailRes && !guardrailRes.passed
                  ? "bg-amber-500 hover:bg-amber-400 text-slate-950"
                  : "bg-emerald-500 hover:bg-emerald-400 text-slate-950"
              }`}
            >
              {submitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
              {guardrailRes && !guardrailRes.passed ? "Confirm Buy (Override)" : "Confirm Buy & Promote"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
