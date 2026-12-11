import React, { useEffect, useState } from "react";
import { Briefcase, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { PortfolioHoldingItem } from "../types";
import { fmtPrice } from "../utils/format";

interface Props {
  symbol: string;
  currentPrice?: number | null;
  holding?: PortfolioHoldingItem;
  onClose: () => void;
  onSaved: () => Promise<void> | void;
}

export const QuickHoldingModal: React.FC<Props> = ({
  symbol,
  currentPrice,
  holding,
  onClose,
  onSaved,
}) => {
  const [shares, setShares] = useState<string>(holding ? String(holding.shares) : "");
  const [avgCost, setAvgCost] = useState<string>(
    holding
      ? String(holding.avg_cost)
      : currentPrice != null && currentPrice > 0
      ? currentPrice.toFixed(2)
      : ""
  );
  const [notes, setNotes] = useState<string>(holding?.notes ?? "");
  const [adjustCash, setAdjustCash] = useState<boolean>(!holding);
  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const sharesNum = Number(shares);
  const avgCostNum = Number(avgCost);
  const previewCost =
    Number.isFinite(sharesNum) &&
    Number.isFinite(avgCostNum) &&
    sharesNum > 0 &&
    avgCostNum >= 0
      ? sharesNum * avgCostNum
      : null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!Number.isFinite(sharesNum) || sharesNum <= 0) {
      setError("Enter a valid positive number of shares.");
      return;
    }
    if (!Number.isFinite(avgCostNum) || avgCostNum < 0) {
      setError("Enter a valid non-negative average cost.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      if (holding) {
        await api.updatePortfolioHolding(symbol, {
          shares: sharesNum,
          avg_cost: avgCostNum,
          stop_loss: holding.stop_loss ?? null,
          price_target: holding.price_target ?? null,
          target_weight_pct: holding.target_weight_pct ?? null,
          adjust_cash: adjustCash,
          notes: notes.trim(),
        });
      } else {
        await api.addPortfolioHolding({
          symbol,
          shares: sharesNum,
          avg_cost: avgCostNum,
          adjust_cash: adjustCash,
          notes: notes.trim(),
        });
      }
      await onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save holding");
    } finally {
      setSaving(false);
    }
  };

  const handleRemove = async () => {
    if (!holding) return;
    setRemoving(true);
    setError(null);
    try {
      await api.deletePortfolioHolding(symbol);
      await onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove holding");
    } finally {
      setRemoving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 backdrop-blur-sm p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-xl shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-800">
          <div className="flex items-center gap-2">
            <Briefcase className="w-4 h-4 text-emerald-400" />
            <h3 className="text-sm font-bold text-slate-100">
              {holding ? `Edit ${symbol} Position` : `Log ${symbol} Position`}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-xs">
          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-300">
              {error}
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-slate-400 font-medium">Shares</span>
              <input
                type="number"
                step="any"
                min="0.0001"
                required
                value={shares}
                onChange={(e) => setShares(e.target.value)}
                placeholder="e.g. 25"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400 font-medium">Avg Cost ($)</span>
              <input
                type="number"
                step="0.01"
                min="0.01"
                required
                value={avgCost}
                onChange={(e) => setAvgCost(e.target.value)}
                placeholder="e.g. 142.50"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500"
              />
            </label>
          </div>

          <div className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-950 border border-slate-800">
            <span className="text-slate-400">Position Cost Basis</span>
            <span className="font-bold text-slate-100 tabular-nums">
              {previewCost != null ? fmtPrice(previewCost) : "—"}
            </span>
          </div>

          <label className="flex items-center gap-2 text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={adjustCash}
              onChange={(e) => setAdjustCash(e.target.checked)}
              className="accent-cyan-400"
            />
            <span>
              {holding
                ? "Adjust Portfolio Cash balance for share change"
                : "Deduct cost basis from Portfolio Cash balance"}
            </span>
          </label>

          <label className="block space-y-1">
            <span className="text-slate-400 font-medium">Position Notes</span>
            <textarea
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional entry thesis or allocation target..."
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-cyan-500"
            />
          </label>

          <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-800">
            {holding ? (
              <button
                type="button"
                onClick={handleRemove}
                disabled={removing || saving}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-300 font-semibold disabled:opacity-50"
              >
                <Trash2 className="w-3.5 h-3.5" />
                {removing ? "Removing..." : "Remove Position"}
              </button>
            ) : (
              <span />
            )}

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving || removing}
                className="px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold disabled:opacity-50"
              >
                {saving ? "Saving..." : holding ? "Save Changes" : "Log Position"}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
