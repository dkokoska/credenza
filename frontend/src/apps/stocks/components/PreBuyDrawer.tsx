import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRightCircle,
  Bookmark,
  ExternalLink,
  GitCompare,
  Loader2,
  Pencil,
  Plus,
  Save,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import { AiRatingBadge } from "./AiRatingBadge";
import type {
  PortfolioHoldingItem,
  PreBuyItem,
  PreBuyPromoteResponse,
  PreBuyStage,
  PreBuySummaryResponse,
} from "../types";
import { fmtPrice, scoreTextColor } from "../utils/format";
import { PromoteToPortfolioModal } from "./PromoteToPortfolioModal";

interface Props {
  open: boolean;
  prebuy: PreBuySummaryResponse | null;
  ownedMap: Record<string, PortfolioHoldingItem>;
  onClose: () => void;
  onSelectStock: (symbol: string) => void;
  onCompareSymbols: (symbols: string[]) => void;
  onOpenFullPage: () => void;
  onPreBuyUpdated: (next: PreBuySummaryResponse) => void;
  onPromoted: (res: PreBuyPromoteResponse) => void;
}

type DrawerFilter = "all" | "buy_zone" | "ready" | "pullback" | "researching";

function stageBadgeCls(stage: string): string {
  if (stage === "ready") return "bg-emerald-500/20 border-emerald-500/45 text-emerald-300";
  if (stage === "pullback") return "bg-amber-500/20 border-amber-500/45 text-amber-300";
  return "bg-cyan-500/20 border-cyan-500/45 text-cyan-300";
}

export const PreBuyDrawer: React.FC<Props> = ({
  open,
  prebuy,
  ownedMap,
  onClose,
  onSelectStock,
  onCompareSymbols,
  onOpenFullPage,
  onPreBuyUpdated,
  onPromoted,
}) => {
  const [filter, setFilter] = useState<DrawerFilter>("all");
  const [quickSym, setQuickSym] = useState("");
  const [quickStage, setQuickStage] = useState<PreBuyStage>("ready");
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [editingSym, setEditingSym] = useState<string | null>(null);
  const [editEntry, setEditEntry] = useState("");
  const [editStop, setEditStop] = useState("");
  const [editTarget, setEditTarget] = useState("");
  const [editPlanned, setEditPlanned] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  const [promoteItem, setPromoteItem] = useState<PreBuyItem | null>(null);

  useEffect(() => {
    if (!open || promoteItem) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, promoteItem, onClose]);

  const items = useMemo(() => {
    const list = prebuy?.items ?? [];
    return list.filter((it) => {
      if (filter === "buy_zone") return it.in_buy_zone;
      if (filter === "ready" || filter === "pullback" || filter === "researching") {
        return it.stage === filter;
      }
      return true;
    });
  }, [prebuy, filter]);

  if (!open) return null;

  const handleQuickAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const sym = quickSym.trim().toUpperCase();
    if (!sym) return;
    setAdding(true);
    setError(null);
    try {
      const next = await api.upsertPreBuy({ symbol: sym, stage: quickStage });
      onPreBuyUpdated(next);
      setQuickSym("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stage ticker");
    } finally {
      setAdding(false);
    }
  };

  const handleStageChange = async (symbol: string, stage: PreBuyStage) => {
    setError(null);
    try {
      const next = await api.updatePreBuy(symbol, { stage });
      onPreBuyUpdated(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update stage");
    }
  };

  const handleDelete = async (symbol: string) => {
    setError(null);
    try {
      const next = await api.deletePreBuy(symbol);
      onPreBuyUpdated(next);
      if (editingSym === symbol) setEditingSym(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove stock");
    }
  };

  const openEditor = (it: PreBuyItem) => {
    if (editingSym === it.symbol) {
      setEditingSym(null);
      return;
    }
    setEditingSym(it.symbol);
    setEditEntry(it.target_entry !== null && it.target_entry !== undefined ? String(it.target_entry) : "");
    setEditStop(it.stop_loss !== null && it.stop_loss !== undefined ? String(it.stop_loss) : "");
    setEditTarget(it.price_target !== null && it.price_target !== undefined ? String(it.price_target) : "");
    setEditPlanned(it.planned_amount !== null && it.planned_amount !== undefined ? String(it.planned_amount) : "");
    setEditNotes(it.notes || "");
  };

  const saveEditor = async (symbol: string) => {
    setSavingEdit(true);
    setError(null);
    const parseOpt = (raw: string): number | null => {
      const t = raw.trim();
      if (!t) return null;
      const n = Number(t);
      return Number.isFinite(n) ? n : null;
    };
    try {
      const next = await api.updatePreBuy(symbol, {
        target_entry: parseOpt(editEntry),
        stop_loss: parseOpt(editStop),
        price_target: parseOpt(editTarget),
        planned_amount: parseOpt(editPlanned),
        notes: editNotes.trim(),
      });
      onPreBuyUpdated(next);
      setEditingSym(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save trade plan");
    } finally {
      setSavingEdit(false);
    }
  };

  const totalCount = prebuy?.total_count ?? 0;
  const compareTop = (prebuy?.items ?? []).slice(0, 4).map((i) => i.symbol);

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs" onClick={onClose}>
      <div
        className="w-full max-w-lg bg-[#0b1120] border-l border-slate-800 h-full flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-4 py-3.5 border-b border-slate-800 bg-[#0d1424] flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Bookmark className="w-4 h-4 text-cyan-400 shrink-0" />
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-slate-100">Antechamber</h2>
                <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-300 text-[10px] font-bold tabular-nums">
                  {totalCount}
                </span>
                {(prebuy?.in_buy_zone_count ?? 0) > 0 && (
                  <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 text-[10px] font-bold tabular-nums">
                    {prebuy?.in_buy_zone_count} Buy Zone
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-400">Staging queue before Portfolio entry</p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            {compareTop.length >= 2 && (
              <button
                type="button"
                onClick={() => {
                  onClose();
                  onCompareSymbols(compareTop);
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200"
                title="Compare staged candidates side-by-side"
              >
                <GitCompare className="w-3.5 h-3.5 text-cyan-400" />
                Compare
              </button>
            )}
            <button
              type="button"
              onClick={onOpenFullPage}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold"
              title="Open full Antechamber workspace & AI Ranker"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              Full View
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Cash vs Planned Strip */}
        {prebuy && (
          <div className="px-4 py-2 border-b border-slate-800/80 bg-slate-950/60 flex items-center justify-between text-[11px] tabular-nums">
            <span className="text-slate-400">
              Cash:{" "}
              <strong className="text-slate-200">
                ${prebuy.portfolio_cash.toLocaleString("en-US", { maximumFractionDigits: 0 })}
              </strong>
            </span>
            <span className="text-slate-400">
              Planned:{" "}
              <strong className="text-cyan-300">
                ${prebuy.total_planned_amount.toLocaleString("en-US", { maximumFractionDigits: 0 })}
              </strong>
            </span>
            <span className="text-slate-400">
              Left:{" "}
              <strong
                className={
                  prebuy.cash_remaining_after_plan < 0 ? "text-rose-400" : "text-emerald-400"
                }
              >
                ${prebuy.cash_remaining_after_plan.toLocaleString("en-US", { maximumFractionDigits: 0 })}
              </strong>
            </span>
          </div>
        )}

        {/* Quick Add + Filter */}
        <div className="px-4 py-3 border-b border-slate-800 space-y-2.5">
          <form onSubmit={(e) => void handleQuickAdd(e)} className="flex items-center gap-2 text-xs">
            <input
              type="text"
              value={quickSym}
              onChange={(e) => setQuickSym(e.target.value.toUpperCase())}
              placeholder="Stage ticker (e.g. NVDA)"
              className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-400 uppercase"
            />
            <select
              value={quickStage}
              onChange={(e) => setQuickStage(e.target.value as PreBuyStage)}
              className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
            >
              <option value="ready">Ready</option>
              <option value="pullback">Pullback</option>
              <option value="researching">Research</option>
            </select>
            <button
              type="submit"
              disabled={adding || !quickSym.trim()}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
            >
              {adding ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
              Stage
            </button>
          </form>

          <div className="flex flex-wrap gap-1.5 text-[11px]">
            {(
              [
                { id: "all", label: `All (${totalCount})` },
                { id: "buy_zone", label: `Buy Zone (${prebuy?.in_buy_zone_count ?? 0})` },
                { id: "ready", label: `Ready (${prebuy?.ready_count ?? 0})` },
                { id: "pullback", label: `Pullback (${prebuy?.pullback_count ?? 0})` },
                { id: "researching", label: `Research (${prebuy?.researching_count ?? 0})` },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setFilter(f.id)}
                className={`px-2 py-1 rounded-md border transition ${
                  filter === f.id
                    ? "bg-cyan-500/20 border-cyan-400 text-cyan-200 font-semibold"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          {error && (
            <div className="p-2 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {error}
            </div>
          )}
        </div>

        {/* Items List */}
        <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
          {items.length === 0 ? (
            <div className="py-12 text-center text-xs text-slate-500 space-y-2">
              <p>No staged candidates match this filter.</p>
              <p className="text-[11px] text-slate-600">
                Use &ldquo;+Pre-Buy&rdquo; anywhere in Screening Room, Themes, Media Coverage, or Stock Detail.
              </p>
            </div>
          ) : (
            items.map((it) => {
              const isEditing = editingSym === it.symbol;
              return (
                <div
                  key={it.symbol}
                  className={`rounded-xl border p-3 space-y-2 transition ${
                    it.in_buy_zone
                      ? "bg-emerald-500/[0.07] border-emerald-500/40"
                      : "bg-[#0d1424] border-slate-800"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <button
                          type="button"
                          onClick={() => {
                            onClose();
                            onSelectStock(it.symbol);
                          }}
                          className="text-sm font-bold text-cyan-300 hover:text-cyan-200 hover:underline"
                        >
                          {it.symbol}
                        </button>
                        {it.in_buy_zone && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/25 border border-emerald-400/50 text-[9px] font-bold text-emerald-200 uppercase">
                            IN BUY ZONE
                          </span>
                        )}
                        {it.in_portfolio && (
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[9px] font-semibold text-slate-300">
                            OWNED
                          </span>
                        )}
                        {it.earnings_soon && (
                          <span
                            className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-[9px] font-bold text-amber-200"
                            title={`Earnings in ${it.earnings_days} days (${it.next_earnings_date})`}
                          >
                            <AlertTriangle className="w-2.5 h-2.5" />
                            Earn {it.earnings_days}d
                          </span>
                        )}
                        {it.ai_verdict && (
                          <AiRatingBadge
                            compact
                            verdict={it.ai_verdict}
                            conviction={it.ai_conviction}
                            generatedAt={it.ai_memo_at}
                          />
                        )}
                      </div>
                      <div className="text-[11px] text-slate-400 truncate max-w-[260px]">
                        {it.name || it.symbol}
                        {it.sector ? ` · ${it.sector}` : ""}
                      </div>
                    </div>

                    <div className="text-right tabular-nums shrink-0">
                      <div className="text-xs font-bold text-slate-100">{fmtPrice(it.price)}</div>
                      {it.composite_score !== null && it.composite_score !== undefined && (
                        <div className={`text-[10px] font-bold ${scoreTextColor(it.composite_score)}`}>
                          Score {it.composite_score.toFixed(0)}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Plan Metrics Row */}
                  <div className="flex flex-wrap items-center gap-2 text-[11px] tabular-nums text-slate-300">
                    <select
                      value={it.stage}
                      onChange={(e) => void handleStageChange(it.symbol, e.target.value as PreBuyStage)}
                      className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold bg-slate-950 ${stageBadgeCls(
                        it.stage
                      )}`}
                    >
                      <option value="ready">Ready to Buy</option>
                      <option value="pullback">Pullback Watch</option>
                      <option value="researching">Researching</option>
                    </select>

                    {it.target_entry && (
                      <span>
                        Entry: <strong>{fmtPrice(it.target_entry)}</strong>
                        {it.pct_to_entry !== null && it.pct_to_entry !== undefined && (
                          <span
                            className={`ml-1 font-semibold ${
                              it.pct_to_entry <= 0 ? "text-emerald-400" : "text-amber-300"
                            }`}
                          >
                            ({it.pct_to_entry > 0 ? `+${it.pct_to_entry}%` : `${it.pct_to_entry}%`})
                          </span>
                        )}
                      </span>
                    )}

                    {it.reward_risk && (
                      <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-cyan-300 font-semibold">
                        {it.reward_risk}R
                      </span>
                    )}

                    {it.planned_amount && (
                      <span className="text-slate-300">
                        Plan: <strong>${it.planned_amount.toLocaleString("en-US", { maximumFractionDigits: 0 })}</strong>
                        {it.est_shares ? ` (~${it.est_shares.toFixed(1)} sh)` : ""}
                      </span>
                    )}
                  </div>

                  {it.notes && !isEditing && (
                    <div className="text-[11px] text-slate-400 italic line-clamp-2">{it.notes}</div>
                  )}
                  {!isEditing && it.model_pt_summary && !it.notes?.includes("Model PT (") && (
                    <div
                      className={`text-[10.5px] ${
                        it.in_buy_zone || it.near_buy_zone
                          ? "text-emerald-300/90 font-medium"
                          : "text-slate-400"
                      }`}
                    >
                      {it.model_pt_summary}
                    </div>
                  )}

                  {/* Actions */}
                  <div className="flex items-center justify-between gap-2 pt-1 border-t border-slate-800/70">
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => openEditor(it)}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300"
                      >
                        <Pencil className="w-3 h-3" />
                        {isEditing ? "Close" : "Plan"}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(it.symbol)}
                        className="p-1 rounded bg-slate-900 hover:bg-rose-500/20 border border-slate-800 text-slate-400 hover:text-rose-300"
                        title="Remove from Pre-Buy"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                    <button
                      type="button"
                      onClick={() => setPromoteItem(it)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/35 border border-emerald-500/40 text-emerald-300 text-[11px] font-semibold"
                    >
                      <ArrowRightCircle className="w-3 h-3" />
                      Promote to Portfolio
                    </button>
                  </div>

                  {/* Inline Plan Editor */}
                  {isEditing && (
                    <div className="pt-2 border-t border-slate-800 space-y-2 text-[11px]">
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                        <label className="space-y-0.5">
                          <span className="text-slate-500 block">Target Entry</span>
                          <input
                            type="number"
                            step="any"
                            min="0"
                            value={editEntry}
                            onChange={(e) => setEditEntry(e.target.value)}
                            placeholder="$"
                            className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                        </label>
                        <label className="space-y-0.5">
                          <span className="text-slate-500 block">Stop Loss</span>
                          <input
                            type="number"
                            step="any"
                            min="0"
                            value={editStop}
                            onChange={(e) => setEditStop(e.target.value)}
                            placeholder="$"
                            className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                        </label>
                        <label className="space-y-0.5">
                          <span className="text-slate-500 block">Price Target</span>
                          <input
                            type="number"
                            step="any"
                            min="0"
                            value={editTarget}
                            onChange={(e) => setEditTarget(e.target.value)}
                            placeholder="$"
                            className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                        </label>
                        <label className="space-y-0.5">
                          <span className="text-slate-500 block">Planned $</span>
                          <input
                            type="number"
                            step="any"
                            min="0"
                            value={editPlanned}
                            onChange={(e) => setEditPlanned(e.target.value)}
                            placeholder="5000"
                            className="w-full px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                        </label>
                      </div>
                      <div className="flex items-center gap-2">
                        <input
                          type="text"
                          value={editNotes}
                          onChange={(e) => setEditNotes(e.target.value)}
                          placeholder="Buy trigger / thesis note..."
                          className="flex-1 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                        />
                        <button
                          type="button"
                          disabled={savingEdit}
                          onClick={() => void saveEditor(it.symbol)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
                        >
                          {savingEdit ? <Loader2 className="w-3 h-3 animate-spin" /> : <Save className="w-3 h-3" />}
                          Save
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>

      <PromoteToPortfolioModal
        item={promoteItem}
        portfolioCash={prebuy?.portfolio_cash ?? 0}
        existingHolding={promoteItem ? ownedMap[promoteItem.symbol] : undefined}
        onClose={() => setPromoteItem(null)}
        onPromoted={(res) => {
          setPromoteItem(null);
          onPromoted(res);
        }}
      />
    </div>
  );
};
