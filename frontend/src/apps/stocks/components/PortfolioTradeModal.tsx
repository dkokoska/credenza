import React, { useEffect, useState } from "react";
import { ArrowDownRight, ArrowUpRight, Check, Loader2, X } from "lucide-react";
import { api } from "../api";
import { EXIT_REASON_TAGS } from "./ClosedTradesPanel";
import {
  LeanGuardrailsStrip,
  loadGuardrailPrefs,
  persistGuardrailPrefsToServer,
  syncGuardrailPrefsFromServer,
} from "./LeanGuardrailsStrip";
import type {
  GuardrailVerifyResponse,
  PortfolioHoldingItem,
  PortfolioSummaryResponse,
} from "../types";
import { fmtNum, fmtPrice } from "../utils/format";

interface Props {
  holding: PortfolioHoldingItem | null;
  initialAction: "buy" | "sell";
  portfolioCash: number;
  totalPortfolioValue: number;
  onClose: () => void;
  onExecuted: (next: PortfolioSummaryResponse) => void;
}

export const PortfolioTradeModal: React.FC<Props> = ({
  holding,
  initialAction,
  portfolioCash,
  totalPortfolioValue,
  onClose,
  onExecuted,
}) => {
  const [action, setAction] = useState<"buy" | "sell">(initialAction);
  const [shares, setShares] = useState("");
  const [price, setPrice] = useState("");
  const [adjustCash, setAdjustCash] = useState(true);
  const [notes, setNotes] = useState("");
  const [exitTag, setExitTag] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [maxPosPct, setMaxPosPct] = useState(() => String(loadGuardrailPrefs().maxPositionPct));
  const [minCashBuf, setMinCashBuf] = useState(() => String(loadGuardrailPrefs().minCashBufferUsd));
  const [guardrailRes, setGuardrailRes] = useState<GuardrailVerifyResponse | null>(null);
  const [guardrailLoading, setGuardrailLoading] = useState(false);

  useEffect(() => {
    if (!holding) return;
    setAction(initialAction);
    const live = holding.price ?? holding.avg_cost;
    setPrice(live > 0 ? String(Number(live.toFixed(2))) : "");
    setShares("");
    setAdjustCash(true);
    setNotes("");
    setExitTag("");
    setError(null);
    const prefs = loadGuardrailPrefs();
    setMaxPosPct(
      holding.target_weight_pct != null && holding.target_weight_pct > 0
        ? String(holding.target_weight_pct)
        : String(prefs.maxPositionPct)
    );
    setMinCashBuf(String(prefs.minCashBufferUsd));
    setGuardrailRes(null);
    setGuardrailLoading(false);

    let active = true;
    void syncGuardrailPrefsFromServer().then((remote) => {
      if (!active) return;
      if (!(holding.target_weight_pct != null && holding.target_weight_pct > 0)) {
        setMaxPosPct(String(remote.maxPositionPct));
      }
      setMinCashBuf(String(remote.minCashBufferUsd));
    });
    return () => {
      active = false;
    };
  }, [holding, initialAction]);

  useEffect(() => {
    if (!holding) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [holding, onClose]);

  const sharesNum = Number(shares);
  const priceNum = Number(price);
  const validNums =
    Number.isFinite(sharesNum) &&
    sharesNum > 0 &&
    Number.isFinite(priceNum) &&
    priceNum >= 0;
  const tradeValue = validNums ? sharesNum * priceNum : 0;
  const estRealized =
    holding && action === "sell" && validNums ? (priceNum - holding.avg_cost) * sharesNum : null;

  const currentBasisValue = Math.max(
    totalPortfolioValue,
    portfolioCash + (holding?.market_value ?? 0)
  );

  useEffect(() => {
    if (!holding || action !== "buy" || !validNums || tradeValue <= 0) {
      setGuardrailRes(null);
      setGuardrailLoading(false);
      return;
    }
    let active = true;
    const prefs = loadGuardrailPrefs();
    const rawMaxPos = Number(maxPosPct);
    const maxPosNum =
      Number.isFinite(rawMaxPos) && rawMaxPos > 0 ? Math.min(100, Math.max(1, rawMaxPos)) : 15;
    const rawMinCash = Number(minCashBuf);
    const minCashNum =
      Number.isFinite(rawMinCash) && rawMinCash >= 0 ? rawMinCash : 0;

    setGuardrailLoading(true);
    const timer = window.setTimeout(() => {
      const effectiveCashUsd = adjustCash
        ? portfolioCash
        : Math.max(portfolioCash, minCashNum) + tradeValue;
      const planPayload =
        holding.stop_loss != null &&
        holding.price_target != null &&
        holding.stop_loss > 0 &&
        holding.price_target > 0 &&
        priceNum > 0
          ? {
              entry_usd: priceNum,
              stop_usd: holding.stop_loss,
              target_usd: holding.price_target,
              min_rr_bps: Math.round(prefs.minRr * 10000),
            }
          : undefined;

      api
        .verifyGuardrails({
          symbol: holding.symbol,
          cash_usd: effectiveCashUsd,
          portfolio_total_usd: currentBasisValue,
          existing_position_usd: holding.market_value,
          trade_amount_usd: tradeValue,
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
    }, 240);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [
    holding,
    action,
    validNums,
    tradeValue,
    priceNum,
    adjustCash,
    portfolioCash,
    currentBasisValue,
    maxPosPct,
    minCashBuf,
  ]);

  if (!holding) return null;

  const applyTargetWeightBuy = (pct: number) => {
    if (!Number.isFinite(priceNum) || priceNum <= 0 || currentBasisValue <= 0) return;
    const targetDollar = (pct / 100) * currentBasisValue;
    const calcShares = Math.max(0.0001, Math.round((targetDollar / priceNum) * 100) / 100);
    setShares(String(calcShares));
  };

  const applyTrimFraction = (frac: number) => {
    const raw = holding.shares * frac;
    const rounded = frac >= 1 ? holding.shares : Math.round(raw * 10000) / 10000;
    setShares(String(rounded));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!Number.isFinite(sharesNum) || sharesNum <= 0) {
      setError("Enter share quantity greater than 0.");
      return;
    }
    if (!Number.isFinite(priceNum) || priceNum < 0) {
      setError("Enter a valid non-negative execution price.");
      return;
    }
    if (action === "sell" && sharesNum > holding.shares + 1e-6) {
      setError(`Cannot sell ${sharesNum} shares (only ${holding.shares} held).`);
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const next = await api.executePortfolioTrade(holding.symbol, {
        action,
        shares: sharesNum,
        price: priceNum,
        adjust_cash: adjustCash,
        notes: notes.trim(),
        exit_tag: action === "sell" ? exitTag : "",
      });
      onExecuted(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Trade execution failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/75 backdrop-blur-xs p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md max-h-[92vh] overflow-y-auto bg-[#0b1120] border border-slate-700 rounded-2xl shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between bg-[#0d1424]">
          <div className="flex items-center gap-2">
            {action === "buy" ? (
              <ArrowUpRight className="w-5 h-5 text-emerald-400" />
            ) : (
              <ArrowDownRight className="w-5 h-5 text-rose-400" />
            )}
            <div>
              <h2 className="text-sm font-bold text-slate-100">
                {action === "buy" ? `Buy / Add ${holding.symbol}` : `Trim / Sell ${holding.symbol}`}
              </h2>
              <p className="text-[11px] text-slate-400">
                Own {fmtNum(holding.shares, 4)} sh @ avg {fmtPrice(holding.avg_cost)} · Live{" "}
                {fmtPrice(holding.price)}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="p-5 space-y-4 text-xs">
          <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-slate-950 border border-slate-800">
            <button
              type="button"
              onClick={() => setAction("buy")}
              className={`py-1.5 rounded-lg font-bold transition ${
                action === "buy"
                  ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Buy / Add Shares
            </button>
            <button
              type="button"
              onClick={() => setAction("sell")}
              className={`py-1.5 rounded-lg font-bold transition ${
                action === "sell"
                  ? "bg-rose-500/20 text-rose-300 border border-rose-500/40"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Trim / Sell Shares
            </button>
          </div>

          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">
              {error}
            </div>
          )}

          {action === "buy" ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-slate-400 mr-1">Add Size:</span>
              {[2, 5, 10].map((pct) => (
                <button
                  key={pct}
                  type="button"
                  onClick={() => applyTargetWeightBuy(pct)}
                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 font-semibold"
                >
                  +{pct}% Port
                </button>
              ))}
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-slate-400 mr-1">Quick Trim:</span>
              {[
                { label: "25%", frac: 0.25 },
                { label: "50%", frac: 0.5 },
                { label: "75%", frac: 0.75 },
                { label: "100% (Close)", frac: 1.0 },
              ].map((opt) => (
                <button
                  key={opt.label}
                  type="button"
                  onClick={() => applyTrimFraction(opt.frac)}
                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-rose-300 font-semibold"
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-slate-400 block font-medium">Shares</span>
              <input
                type="number"
                step="any"
                min="0"
                required
                value={shares}
                onChange={(e) => setShares(e.target.value)}
                placeholder="e.g. 50"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400 block font-medium">Execution Price ($)</span>
              <input
                type="number"
                step="any"
                min="0"
                required
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                placeholder="e.g. 250.00"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
              />
            </label>
          </div>

          {action === "sell" && (
            <div className="space-y-1.5">
              <span className="text-slate-400 block font-medium">Exit Reason (optional)</span>
              <div className="flex flex-wrap items-center gap-1.5">
                {EXIT_REASON_TAGS.map((tag) => (
                  <button
                    key={tag}
                    type="button"
                    onClick={() => setExitTag((prev) => (prev === tag ? "" : tag))}
                    className={`px-2 py-0.5 rounded border text-[11px] font-medium transition ${
                      exitTag === tag
                        ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
                        : "bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {tag}
                  </button>
                ))}
              </div>
            </div>
          )}

          <label className="space-y-1 block">
            <span className="text-slate-400 block font-medium">Trade Note (optional)</span>
            <input
              type="text"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder={action === "buy" ? "Adding on pullback..." : "Trimming near target..."}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
            />
          </label>

          <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-slate-400">
                {action === "buy" ? "Trade Cost" : "Sale Proceeds"}
              </span>
              <span className="font-bold text-slate-100 tabular-nums">
                ${tradeValue.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-400">Projected Cash After Trade</span>
              <span className="font-semibold text-cyan-300 tabular-nums">
                $
                {(adjustCash
                  ? action === "buy"
                    ? Math.max(0, portfolioCash - tradeValue)
                    : portfolioCash + tradeValue
                  : portfolioCash
                ).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </span>
            </div>
            {estRealized !== null && (
              <div className="flex items-center justify-between">
                <span className="text-slate-400">Est. Realized P&amp;L</span>
                <span
                  className={`font-bold tabular-nums ${
                    estRealized >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {estRealized >= 0 ? "+" : "-"}$
                  {Math.abs(estRealized).toLocaleString("en-US", {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2,
                  })}
                </span>
              </div>
            )}
            <label className="flex items-center gap-2 pt-1 border-t border-slate-800/80 cursor-pointer text-slate-300">
              <input
                type="checkbox"
                checked={adjustCash}
                onChange={(e) => setAdjustCash(e.target.checked)}
                className="accent-cyan-400"
              />
              <span>
                {action === "buy"
                  ? "Deduct trade cost from Portfolio Cash"
                  : "Credit sale proceeds to Portfolio Cash"}
              </span>
            </label>
          </div>

          {action === "buy" && validNums && tradeValue > 0 && (
            <LeanGuardrailsStrip
              compact
              result={guardrailRes}
              loading={guardrailLoading}
              passSummary={`Cash buffer & ${maxPosPct || "15"}% max position cap verified for ${holding.symbol}.`}
              controls={
                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  <label className="space-y-1">
                    <span className="text-slate-400 block">Max Pos (%)</span>
                    <input
                      type="number"
                      step="0.5"
                      min="1"
                      max="100"
                      value={maxPosPct}
                      onChange={(e) => {
                        const raw = e.target.value;
                        setMaxPosPct(raw);
                        const num = Number(raw);
                        if (
                          Number.isFinite(num) &&
                          num >= 1 &&
                          !(holding.target_weight_pct != null && holding.target_weight_pct > 0)
                        ) {
                          persistGuardrailPrefsToServer({ maxPositionPct: Math.min(100, num) });
                        }
                      }}
                      className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-slate-400 block">Min Cash Buffer ($)</span>
                    <input
                      type="number"
                      step="500"
                      min="0"
                      value={minCashBuf}
                      onChange={(e) => {
                        const raw = e.target.value;
                        setMinCashBuf(raw);
                        const num = Number(raw);
                        if (Number.isFinite(num) && num >= 0) {
                          persistGuardrailPrefsToServer({ minCashBufferUsd: num });
                        }
                      }}
                      className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                    />
                  </label>
                </div>
              }
            />
          )}

          <div className="flex items-center justify-end gap-2">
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
                action === "buy"
                  ? guardrailRes && !guardrailRes.passed
                    ? "bg-amber-500 hover:bg-amber-400 text-slate-950"
                    : "bg-emerald-500 hover:bg-emerald-400 text-slate-950"
                  : "bg-rose-500 hover:bg-rose-400 text-white"
              }`}
            >
              {submitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
              {action === "buy"
                ? guardrailRes && !guardrailRes.passed
                  ? "Execute Buy (Override)"
                  : "Execute Buy"
                : "Execute Sale"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
