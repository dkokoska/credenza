import React, { useEffect, useMemo, useState } from "react";
import {
  Award,
  Check,
  Clock,
  Pencil,
  RotateCcw,
  Search,
  Tag,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
import { api } from "../api";
import { DarkSelect } from "./DarkSelect";
import type { ClosedTradeItem, ClosedTradesScorecardResponse } from "../types";
import { fmtPct, fmtPrice } from "../utils/format";

export const EXIT_REASON_TAGS = [
  "Hit Target",
  "Trim / Rebalance",
  "Stop Hit",
  "Thesis Broken",
  "Tax-Loss",
  "Cash Need",
] as const;

interface Props {
  refreshKey?: number;
  onSelectStock: (symbol: string) => void;
}

type Timeframe = "all" | "ytd" | "1y" | "90d";
type OutcomeFilter = "all" | "winners" | "losers" | "good_exit" | "left_on_table" | "reentry";

function fmtSignedMoney(val: number): string {
  const sign = val >= 0 ? "+" : "-";
  return `${sign}$${Math.abs(val).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export const ClosedTradesPanel: React.FC<Props> = ({ refreshKey = 0, onSelectStock }) => {
  const [timeframe, setTimeframe] = useState<Timeframe>("all");
  const [outcome, setOutcome] = useState<OutcomeFilter>("all");
  const [tagFilter, setTagFilter] = useState<string>("all");
  const [query, setQuery] = useState("");

  const [data, setData] = useState<ClosedTradesScorecardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [editingNoteId, setEditingNoteId] = useState<number | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [savingTxId, setSavingTxId] = useState<number | null>(null);

  const loadScorecard = async (tf: Timeframe) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getClosedTrades(tf);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load closed trades");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadScorecard(timeframe);
  }, [timeframe, refreshKey]);

  const handleSaveTag = async (trade: ClosedTradeItem, nextTag: string) => {
    setSavingTxId(trade.tx_id);
    try {
      await api.updatePortfolioTransaction(trade.tx_id, { exit_tag: nextTag });
      await loadScorecard(timeframe);
    } finally {
      setSavingTxId(null);
    }
  };

  const handleSaveNote = async (trade: ClosedTradeItem) => {
    setSavingTxId(trade.tx_id);
    try {
      await api.updatePortfolioTransaction(trade.tx_id, { notes: noteDraft.trim() });
      setEditingNoteId(null);
      await loadScorecard(timeframe);
    } finally {
      setSavingTxId(null);
    }
  };

  const filteredTrades = useMemo(() => {
    if (!data) return [];
    const q = query.trim().toLowerCase();
    return data.trades.filter((t) => {
      if (q && !t.symbol.toLowerCase().includes(q) && !(t.name ?? "").toLowerCase().includes(q)) {
        return false;
      }
      if (tagFilter !== "all") {
        const effTag = t.exit_tag || "Untagged";
        if (effTag !== tagFilter) return false;
      }
      switch (outcome) {
        case "winners":
          return (t.realized_pnl ?? 0) > 0.005;
        case "losers":
          return (t.realized_pnl ?? 0) < -0.005;
        case "good_exit":
          return t.exit_verdict === "Good Exit";
        case "left_on_table":
          return t.exit_verdict === "Left on Table";
        case "reentry":
          return Boolean(t.reentry_badge);
        default:
          return true;
      }
    });
  }, [data, query, outcome, tagFilter]);

  if (loading && !data) {
    return (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-400">
        Loading closed / sold trades scorecard...
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="bg-rose-500/10 border border-rose-500/30 rounded-xl p-5 text-xs text-rose-300">
        {error}
      </div>
    );
  }

  if (!data) return null;

  return (
    <div className="space-y-4">
      {/* Header & Timeframe Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold text-slate-100">
            Closed &amp; Sold Positions Scorecard
          </h2>
          <p className="text-[11px] text-slate-400">
            Realized performance, post-exit price lookback (&quot;Since You Sold&quot;), and exit reason tracking
          </p>
        </div>

        <div className="inline-flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
          {(
            [
              { id: "all", label: "All-Time" },
              { id: "ytd", label: "YTD" },
              { id: "1y", label: "1Y" },
              { id: "90d", label: "90D" },
            ] as const
          ).map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setTimeframe(opt.id)}
              className={`px-3 py-1 rounded-md font-semibold transition ${
                timeframe === opt.id
                  ? "bg-cyan-500 text-slate-950"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* 5-Card Scorecard Strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5">
          <div className="text-[11px] text-slate-400">Realized P&amp;L</div>
          <div
            className={`text-lg font-bold tabular-nums mt-0.5 ${
              data.total_realized_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {fmtSignedMoney(data.total_realized_pnl)}
          </div>
          <div className="text-[10px] text-slate-500 mt-0.5 tabular-nums">
            {data.trade_count} exit{data.trade_count === 1 ? "" : "s"} ({data.winners_count}W / {data.losers_count}L)
          </div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Award className="w-3.5 h-3.5 text-cyan-400" />
            Win Rate &amp; PF
          </div>
          <div className="text-lg font-bold tabular-nums text-slate-100 mt-0.5">
            {data.win_rate_pct != null ? `${(data.win_rate_pct * 100).toFixed(0)}%` : "—"}
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5 tabular-nums">
            Profit Factor:{" "}
            <span
              className={
                (data.profit_factor ?? 0) >= 1.5
                  ? "text-emerald-400 font-semibold"
                  : (data.profit_factor ?? 0) >= 1
                  ? "text-slate-200"
                  : "text-rose-400"
              }
            >
              {data.profit_factor != null
                ? data.profit_factor >= 99
                  ? "∞"
                  : `${data.profit_factor.toFixed(2)}x`
                : "—"}
            </span>
          </div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Clock className="w-3.5 h-3.5 text-indigo-400" />
            Avg Win / Loss
          </div>
          <div className="text-sm font-bold tabular-nums mt-1 flex items-center gap-1.5">
            <span className="text-emerald-400">
              {data.avg_winner_pct != null ? fmtPct(data.avg_winner_pct, true) : "—"}
            </span>
            <span className="text-slate-600">/</span>
            <span className="text-rose-400">
              {data.avg_loser_pct != null ? fmtPct(data.avg_loser_pct, true) : "—"}
            </span>
          </div>
          <div className="text-[10px] text-slate-500 mt-0.5 tabular-nums">
            Avg Hold: {data.avg_days_held != null ? `${data.avg_days_held.toFixed(0)}d` : "—"}
          </div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5">
          <div className="text-[11px] text-slate-400">Since You Sold Timing</div>
          <div
            className={`text-lg font-bold tabular-nums mt-0.5 ${
              data.net_exit_timing_dollars >= 0 ? "text-emerald-400" : "text-amber-300"
            }`}
            title="Net dollar difference between selling when you did vs. holding those shares to today"
          >
            {fmtSignedMoney(data.net_exit_timing_dollars)}
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5 tabular-nums">
            <span className="text-emerald-400">{data.good_exits_count} Good</span>
            {" · "}
            <span className="text-amber-300">{data.left_on_table_count} Higher Now</span>
          </div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <RotateCcw className="w-3.5 h-3.5 text-emerald-400" />
            Re-Entry Radar
          </div>
          <div className="text-lg font-bold tabular-nums text-emerald-400 mt-0.5">
            {data.reentry_count}
          </div>
          <div className="text-[10px] text-slate-500 mt-0.5">
            Sold names back in buy/bear zone
          </div>
        </div>
      </div>

      {/* Exit Reason Post-Mortem Breakdown */}
      {data.by_exit_tag.length > 0 && (
        <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3 flex flex-wrap items-center gap-2 text-xs">
          <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400 mr-1">
            <Tag className="w-3.5 h-3.5 text-cyan-400" />
            Exit Reasons:
          </span>
          <button
            type="button"
            onClick={() => setTagFilter("all")}
            className={`px-2 py-1 rounded-md border text-[11px] font-medium transition ${
              tagFilter === "all"
                ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            All ({data.trade_count})
          </button>
          {data.by_exit_tag.map((row) => (
            <button
              key={row.tag}
              type="button"
              onClick={() => setTagFilter((prev) => (prev === row.tag ? "all" : row.tag))}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] transition ${
                tagFilter === row.tag
                  ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                  : "bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-700"
              }`}
              title={
                row.avg_since_sold_pct != null
                  ? `Avg move since exit: ${fmtPct(row.avg_since_sold_pct, true)}`
                  : undefined
              }
            >
              <span className="font-semibold">{row.tag}</span>
              <span className="text-slate-500 tabular-nums">({row.count})</span>
              <span
                className={`font-semibold tabular-nums ${
                  row.total_realized_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {fmtSignedMoney(row.total_realized_pnl)}
              </span>
            </button>
          ))}
        </div>
      )}

      {/* Filter Bar & Table */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {(
              [
                { id: "all", label: `All (${data.trade_count})` },
                { id: "winners", label: `Winners (${data.winners_count})` },
                { id: "losers", label: `Losers (${data.losers_count})` },
                { id: "good_exit", label: `Good Exits (${data.good_exits_count})` },
                { id: "left_on_table", label: `Left on Table (${data.left_on_table_count})` },
                { id: "reentry", label: `Re-Entry (${data.reentry_count})` },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setOutcome(opt.id)}
                className={`px-2.5 py-1 rounded-md font-medium transition ${
                  outcome === opt.id
                    ? "bg-slate-800 border border-slate-600 text-cyan-300"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter ticker..."
              className="w-36 pl-8 pr-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-cyan-500"
            />
          </div>
        </div>

        <div className="overflow-x-auto max-h-[580px]">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-slate-900/95 border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="py-2.5 px-4 text-left">Closed</th>
                <th className="py-2.5 px-3 text-left">Ticker</th>
                <th className="py-2.5 px-3 text-left">Type</th>
                <th className="py-2.5 px-3 text-right">Shares</th>
                <th className="py-2.5 px-3 text-right">Entry &rarr; Exit</th>
                <th className="py-2.5 px-3 text-right">Realized P&amp;L</th>
                <th className="py-2.5 px-3 text-right">Held</th>
                <th className="py-2.5 px-3 text-right">Now vs. Exit</th>
                <th className="py-2.5 px-4 text-left">Exit Reason &amp; Note</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filteredTrades.map((t) => (
                <tr key={t.tx_id} className="hover:bg-slate-800/35 align-top">
                  <td className="py-2.5 px-4 text-slate-400 whitespace-nowrap tabular-nums">
                    <div>{new Date(t.closed_at).toLocaleDateString()}</div>
                    <div className="text-[10px] text-slate-500">
                      {new Date(t.closed_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                    </div>
                  </td>
                  <td className="py-2.5 px-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => onSelectStock(t.symbol)}
                        className="font-bold text-cyan-300 hover:underline"
                      >
                        {t.symbol}
                      </button>
                      {t.still_held && (
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[9px] font-semibold text-slate-300">
                          HELD
                        </span>
                      )}
                      {t.reentry_badge && (
                        <span
                          className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-[9px] font-bold text-emerald-300"
                          title={`Buy Score ${t.composite_score?.toFixed(0) ?? "—"} · Model Bear ${fmtPrice(
                            t.model_bear_target
                          )}`}
                        >
                          {t.reentry_badge}
                        </span>
                      )}
                    </div>
                    {t.name && <div className="text-[10px] text-slate-500 truncate max-w-[140px]">{t.name}</div>}
                  </td>
                  <td className="py-2.5 px-3">
                    <span
                      className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                        t.action === "TRIM"
                          ? "bg-amber-500/15 border-amber-500/35 text-amber-300"
                          : t.action === "SELL"
                          ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                          : "bg-slate-800 border-slate-700 text-slate-300"
                      }`}
                    >
                      {t.action}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-slate-200">
                    {t.shares_sold.toLocaleString("en-US", { maximumFractionDigits: 4 })}
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-slate-300 whitespace-nowrap">
                    <span>{t.entry_price != null ? fmtPrice(t.entry_price) : "—"}</span>
                    <span className="text-slate-500 mx-1">&rarr;</span>
                    <span className="font-semibold text-slate-100">
                      {t.exit_price != null ? fmtPrice(t.exit_price) : "—"}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums whitespace-nowrap">
                    {t.realized_pnl != null ? (
                      <>
                        <div
                          className={`font-semibold ${
                            t.realized_pnl >= 0 ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {fmtSignedMoney(t.realized_pnl)}
                        </div>
                        {t.realized_return_pct != null && (
                          <div
                            className={`text-[10px] ${
                              t.realized_return_pct >= 0 ? "text-emerald-400/80" : "text-rose-400/80"
                            }`}
                          >
                            {fmtPct(t.realized_return_pct, true)}
                          </div>
                        )}
                      </>
                    ) : (
                      <span className="text-slate-500">—</span>
                    )}
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums text-slate-300 whitespace-nowrap">
                    {t.days_held != null ? `${t.days_held}d` : "—"}
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums whitespace-nowrap">
                    {t.current_price != null && t.since_sold_pct != null ? (
                      <div className="inline-flex flex-col items-end gap-0.5">
                        <div className="flex items-center gap-1">
                          <span className="text-slate-200 font-medium">{fmtPrice(t.current_price)}</span>
                          <span
                            className={`text-[10px] font-semibold inline-flex items-center ${
                              t.since_sold_pct <= 0 ? "text-emerald-400" : "text-amber-300"
                            }`}
                          >
                            {t.since_sold_pct >= 0 ? (
                              <TrendingUp className="w-3 h-3 mr-0.5" />
                            ) : (
                              <TrendingDown className="w-3 h-3 mr-0.5" />
                            )}
                            {fmtPct(t.since_sold_pct, true)}
                          </span>
                        </div>
                        {t.exit_verdict && (
                          <span
                            className={`px-1.5 py-0.5 rounded border text-[9px] font-bold ${
                              t.exit_verdict === "Good Exit"
                                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                : t.exit_verdict === "Left on Table"
                                ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                                : "bg-slate-800 border-slate-700 text-slate-400"
                            }`}
                            title={
                              t.since_sold_dollar_impact != null
                                ? `Sold shares moved ${fmtSignedMoney(t.since_sold_dollar_impact)} since exit`
                                : undefined
                            }
                          >
                            {t.exit_verdict}
                          </span>
                        )}
                      </div>
                    ) : (
                      <span className="text-slate-500">—</span>
                    )}
                  </td>
                  <td className="py-2.5 px-4 min-w-[200px]">
                    <div className="space-y-1">
                      <DarkSelect
                        value={t.exit_tag || ""}
                        disabled={savingTxId === t.tx_id}
                        onChange={(val) => void handleSaveTag(t, val)}
                        placeholder="+ Exit Reason"
                        ariaLabel="Exit reason tag"
                        buttonClassName="px-2 py-0.5 text-[11px] border-slate-800 text-slate-200"
                        menuClassName="min-w-[165px]"
                        options={[
                          { value: "", label: "Clear Reason" },
                          ...EXIT_REASON_TAGS.map((tagOpt) => ({
                            value: tagOpt,
                            label: tagOpt,
                          })),
                        ]}
                      />

                      {editingNoteId === t.tx_id ? (
                        <div className="flex items-center gap-1">
                          <input
                            type="text"
                            value={noteDraft}
                            onChange={(e) => setNoteDraft(e.target.value)}
                            placeholder="Why did you exit?"
                            className="w-36 px-2 py-0.5 rounded bg-slate-950 border border-cyan-500/60 text-[11px] text-slate-100 focus:outline-none"
                          />
                          <button
                            type="button"
                            onClick={() => void handleSaveNote(t)}
                            disabled={savingTxId === t.tx_id}
                            className="p-0.5 text-emerald-400 hover:text-emerald-300"
                            title="Save note"
                          >
                            <Check className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingNoteId(null)}
                            className="p-0.5 text-slate-500 hover:text-slate-300"
                            title="Cancel"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center gap-1.5 text-[11px] text-slate-400 group">
                          <span className="truncate max-w-[165px]">{t.notes || "Add exit note..."}</span>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingNoteId(t.tx_id);
                              setNoteDraft(t.notes || "");
                            }}
                            className="p-0.5 text-slate-500 hover:text-cyan-300"
                            title="Edit exit note"
                          >
                            <Pencil className="w-3 h-3" />
                          </button>
                        </div>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {filteredTrades.length === 0 && (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-xs text-slate-500">
                    {data.trade_count === 0
                      ? "No closed or trimmed positions yet. When you sell or trim a holding, your realized scorecard and since-sold lookback appear here."
                      : "No closed trades match your active filter."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
