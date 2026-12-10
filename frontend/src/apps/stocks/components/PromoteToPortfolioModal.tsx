import React, { useEffect, useState } from "react";
import { ArrowRightCircle, Check, Loader2, X } from "lucide-react";
import { api } from "../api";
import type { PortfolioHoldingItem, PreBuyItem, PreBuyPromoteResponse } from "../types";
import { fmtNum, fmtPrice } from "../utils/format";

interface Props {
  item: PreBuyItem | null;
  portfolioCash: number;
  existingHolding?: PortfolioHoldingItem;
  onClose: () => void;
  onPromoted: (res: PreBuyPromoteResponse) => void;
}

export const PromoteToPortfolioModal: React.FC<Props> = ({
  item,
  portfolioCash,
  existingHolding,
  onClose,
  onPromoted,
}) => {
  const [shares, setShares] = useState("");
  const [avgCost, setAvgCost] = useState("");
  const [stopLoss, setStopLoss] = useState("");
  const [priceTarget, setPriceTarget] = useState("");
  const [notes, setNotes] = useState("");
  const [deductCash, setDeductCash] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!item) return;
    const defaultCost = item.price ?? item.target_entry ?? 0;
    const defaultShares =
      item.est_shares && item.est_shares > 0
        ? item.est_shares
        : item.planned_amount && defaultCost > 0
        ? Math.round((item.planned_amount / defaultCost) * 10000) / 10000
        : "";
    setAvgCost(defaultCost > 0 ? String(Number(defaultCost.toFixed(2))) : "");
    setShares(defaultShares ? String(defaultShares) : "");
    const sl = item.stop_loss ?? existingHolding?.stop_loss;
    const pt = item.price_target ?? existingHolding?.price_target ?? item.model_base_target;
    setStopLoss(sl != null && sl > 0 ? String(Number(sl.toFixed(2))) : "");
    setPriceTarget(pt != null && pt > 0 ? String(Number(pt.toFixed(2))) : "");
    setNotes(item.notes || "");
    setDeductCash(true);
    setError(null);
  }, [item, existingHolding]);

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
      });
      onPromoted(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to promote holding");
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
        className="w-full max-w-md bg-[#0b1120] border border-slate-700 rounded-2xl shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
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

          <div className="grid grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-slate-400 block font-medium">Shares Purchased</span>
              <input
                type="number"
                step="any"
                min="0"
                required
                value={shares}
                onChange={(e) => setShares(e.target.value)}
                placeholder="e.g. 25"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-emerald-400"
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400 block font-medium">Execution Price ($)</span>
              <input
                type="number"
                step="any"
                min="0"
                required
                value={avgCost}
                onChange={(e) => setAvgCost(e.target.value)}
                placeholder="e.g. 185.50"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-emerald-400"
              />
            </label>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-slate-400 block font-medium">Stop Loss ($)</span>
              <input
                type="number"
                step="any"
                min="0"
                value={stopLoss}
                onChange={(e) => setStopLoss(e.target.value)}
                placeholder="Optional"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-rose-400"
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400 block font-medium">Take-Profit Target ($)</span>
              <input
                type="number"
                step="any"
                min="0"
                value={priceTarget}
                onChange={(e) => setPriceTarget(e.target.value)}
                placeholder="Optional"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-emerald-400"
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
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold disabled:opacity-50"
            >
              {submitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
              Confirm Buy &amp; Promote
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
