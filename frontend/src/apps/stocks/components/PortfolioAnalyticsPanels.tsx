import React, { useEffect, useState } from "react";
import { Calendar, Grid, History, RefreshCw, Trash2 } from "lucide-react";
import { api } from "../api";
import type {
  PortfolioCorrelationResponse,
  PortfolioDividendEvent,
  PortfolioSummaryResponse,
  PortfolioTransactionItem,
} from "../types";
import { fmtPct, fmtPrice } from "../utils/format";

interface Props {
  transactions: PortfolioTransactionItem[];
  dividends: PortfolioDividendEvent[];
  realizedPnlTotal: number;
  holdingCount: number;
  cash?: number;
  cashApyPct?: number;
  annualCashInterest?: number;
  forcedTab?: AnalyticsTab;
  onSelectStock: (symbol: string) => void;
  onSummaryUpdated: (next: PortfolioSummaryResponse) => void;
}

type AnalyticsTab = "activity" | "dividends" | "correlation";

function actionPillStyle(action: string): string {
  switch (action) {
    case "BUY":
    case "ADD":
    case "PROMOTE":
    case "CASH_DEPOSIT":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "SELL":
    case "TRIM":
    case "CASH_WITHDRAW":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    default:
      return "bg-slate-800 border-slate-700 text-slate-300";
  }
}

function corrCellClass(val: number | null | undefined, isSelf: boolean): string {
  if (isSelf) return "bg-slate-800/80 text-slate-300";
  if (val === null || val === undefined) return "bg-slate-900/40 text-slate-600";
  if (val >= 0.7) return "bg-rose-500/20 text-rose-200 border border-rose-500/35";
  if (val >= 0.45) return "bg-amber-500/15 text-amber-200";
  if (val <= 0.15) return "bg-emerald-500/20 text-emerald-200";
  return "bg-slate-900/70 text-slate-300";
}

export const PortfolioAnalyticsPanels: React.FC<Props> = ({
  transactions,
  dividends,
  realizedPnlTotal,
  holdingCount,
  cash = 0,
  cashApyPct = 3.25,
  annualCashInterest = 0,
  forcedTab,
  onSelectStock,
  onSummaryUpdated,
}) => {
  const [tab, setTab] = useState<AnalyticsTab>("activity");
  const activeTab = forcedTab ?? tab;
  const [activityFilter, setActivityFilter] = useState<"all" | "trades" | "cash">("all");
  const [corr, setCorr] = useState<PortfolioCorrelationResponse | null>(null);
  const [corrLoading, setCorrLoading] = useState(false);
  const [corrError, setCorrError] = useState<string | null>(null);

  const loadCorrelation = async () => {
    if (holdingCount < 2) return;
    setCorrLoading(true);
    setCorrError(null);
    try {
      const res = await api.getPortfolioCorrelation(90);
      setCorr(res);
    } catch (err) {
      setCorrError(err instanceof Error ? err.message : "Failed to compute correlation matrix");
    } finally {
      setCorrLoading(false);
    }
  };

  useEffect(() => {
    if (activeTab === "correlation" && holdingCount >= 2 && !corr && !corrLoading) {
      void loadCorrelation();
    }
  }, [activeTab, holdingCount]);

  const filteredTransactions = transactions.filter((tx) => {
    if (activityFilter === "all") return true;
    const isCash =
      tx.action === "CASH_DEPOSIT" ||
      tx.action === "CASH_WITHDRAW" ||
      tx.action === "CASH_SET";
    return activityFilter === "cash" ? isCash : !isCash;
  });

  const soonExDivCount = dividends.filter(
    (d) => d.days_until_ex != null && d.days_until_ex >= 0 && d.days_until_ex <= 14
  ).length;
  const totalDivAnnual = dividends.reduce((acc, d) => acc + (d.annual_dividend || 0), 0);

  const handleDeleteTx = async (txId: number) => {
    try {
      const next = await api.deletePortfolioTransaction(txId);
      onSummaryUpdated(next);
    } catch {
      // non-fatal
    }
  };

  return (
    <section className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
      <div className="px-4 py-2.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3 bg-slate-900/50">
        {forcedTab ? (
          <div className="flex flex-wrap items-center gap-3 text-xs">
            {activeTab === "activity" && (
              <>
                <div className="flex items-center gap-2 font-bold uppercase tracking-wider text-slate-200">
                  <History className="w-4 h-4 text-cyan-400" />
                  Activity &amp; Realized P&amp;L ({filteredTransactions.length})
                </div>
                <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
                  {(
                    [
                      { key: "all", label: "All" },
                      { key: "trades", label: "Trades" },
                      { key: "cash", label: "Cash" },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.key}
                      type="button"
                      onClick={() => setActivityFilter(opt.key)}
                      className={`px-2.5 py-0.5 rounded-md font-medium transition ${
                        activityFilter === opt.key
                          ? "bg-cyan-500/20 text-cyan-300"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </>
            )}
            {activeTab === "dividends" && (
              <div className="flex items-center gap-2 font-bold uppercase tracking-wider text-slate-200">
                <Calendar className="w-4 h-4 text-cyan-400" />
                Upcoming Dividend Calendar ({dividends.length})
              </div>
            )}
            {activeTab === "correlation" && (
              <div className="flex items-center gap-2 font-bold uppercase tracking-wider text-slate-200">
                <Grid className="w-4 h-4 text-cyan-400" />
                90-Day Return Correlation Matrix
              </div>
            )}
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <button
              type="button"
              onClick={() => setTab("activity")}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                activeTab === "activity"
                  ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                  : "text-slate-400 hover:text-slate-200 hover:bg-slate-800"
              }`}
            >
              <History className="w-3.5 h-3.5" />
              Activity &amp; Realized P&amp;L ({transactions.length})
            </button>

            <button
              type="button"
              onClick={() => setTab("dividends")}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                activeTab === "dividends"
                  ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                  : "text-slate-400 hover:text-slate-200 hover:bg-slate-800"
              }`}
            >
              <Calendar className="w-3.5 h-3.5" />
              Dividend Calendar ({dividends.length})
            </button>

            <button
              type="button"
              onClick={() => setTab("correlation")}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                activeTab === "correlation"
                  ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                  : "text-slate-400 hover:text-slate-200 hover:bg-slate-800"
              }`}
            >
              <Grid className="w-3.5 h-3.5" />
              90D Correlation Matrix
            </button>
          </div>
        )}

        <div className="flex items-center gap-3 text-xs">
          {activeTab === "activity" && (
            <span className="text-slate-400 tabular-nums">
              Realized P&amp;L:{" "}
              <strong className={realizedPnlTotal >= 0 ? "text-emerald-400" : "text-rose-400"}>
                {realizedPnlTotal >= 0 ? "+" : "-"}$
                {Math.abs(realizedPnlTotal).toLocaleString("en-US", {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                })}
              </strong>
            </span>
          )}
          {activeTab === "dividends" && dividends.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 text-[11px] tabular-nums">
              {soonExDivCount > 0 && (
                <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-amber-300 font-semibold">
                  {soonExDivCount} ex-div within 14d
                </span>
              )}
              <span className="text-slate-400">
                Est. Annual Income:{" "}
                <strong className="text-emerald-400">
                  ${totalDivAnnual.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </strong>
              </span>
            </div>
          )}
          {activeTab === "correlation" && holdingCount >= 2 && (
            <button
              type="button"
              onClick={() => void loadCorrelation()}
              disabled={corrLoading}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50"
            >
              <RefreshCw className={`w-3 h-3 ${corrLoading ? "animate-spin" : ""}`} />
              Refresh Matrix
            </button>
          )}
        </div>
      </div>

      {activeTab === "activity" && (
        <div className={`overflow-x-auto ${forcedTab ? "max-h-[560px]" : "max-h-80"}`}>
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-slate-900/90 border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="py-2.5 px-4 text-left">When</th>
                <th className="py-2.5 px-3 text-left">Action</th>
                <th className="py-2.5 px-3 text-left">Ticker</th>
                <th className="py-2.5 px-3 text-right">Shares Δ</th>
                <th className="py-2.5 px-3 text-right">Price</th>
                <th className="py-2.5 px-3 text-right">Cash Impact</th>
                <th className="py-2.5 px-3 text-right">Realized P&amp;L</th>
                <th className="py-2.5 px-3 text-left">Notes</th>
                <th className="py-2.5 px-3 text-right"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filteredTransactions.map((tx) => (
                <tr key={tx.id} className="hover:bg-slate-800/35">
                  <td className="py-2 px-4 text-slate-400 whitespace-nowrap tabular-nums">
                    {new Date(tx.created_at).toLocaleString()}
                  </td>
                  <td className="py-2 px-3">
                    <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${actionPillStyle(tx.action)}`}>
                      {tx.action}
                    </span>
                  </td>
                  <td className="py-2 px-3">
                    {tx.symbol ? (
                      <button
                        type="button"
                        onClick={() => onSelectStock(tx.symbol!)}
                        className="font-bold text-cyan-300 hover:underline"
                      >
                        {tx.symbol}
                      </button>
                    ) : (
                      <span className="text-slate-500">CASH</span>
                    )}
                  </td>
                  <td className="py-2 px-3 text-right tabular-nums text-slate-200">
                    {tx.shares_delta !== 0
                      ? `${tx.shares_delta > 0 ? "+" : ""}${tx.shares_delta.toLocaleString("en-US", {
                          maximumFractionDigits: 4,
                        })}`
                      : "—"}
                  </td>
                  <td className="py-2 px-3 text-right tabular-nums text-slate-300">
                    {tx.price != null ? fmtPrice(tx.price) : "—"}
                  </td>
                  <td
                    className={`py-2 px-3 text-right tabular-nums font-semibold ${
                      tx.cash_delta > 0
                        ? "text-emerald-400"
                        : tx.cash_delta < 0
                        ? "text-rose-300"
                        : "text-slate-500"
                    }`}
                  >
                    {tx.cash_delta !== 0
                      ? `${tx.cash_delta > 0 ? "+" : "-"}$${Math.abs(tx.cash_delta).toLocaleString("en-US", {
                          minimumFractionDigits: 2,
                          maximumFractionDigits: 2,
                        })}`
                      : "—"}
                  </td>
                  <td
                    className={`py-2 px-3 text-right tabular-nums font-semibold ${
                      (tx.realized_pnl ?? 0) > 0
                        ? "text-emerald-400"
                        : (tx.realized_pnl ?? 0) < 0
                        ? "text-rose-400"
                        : "text-slate-500"
                    }`}
                  >
                    {tx.realized_pnl != null
                      ? `${tx.realized_pnl >= 0 ? "+" : "-"}$${Math.abs(tx.realized_pnl).toLocaleString("en-US", {
                          minimumFractionDigits: 2,
                          maximumFractionDigits: 2,
                        })}`
                      : "—"}
                  </td>
                  <td className="py-2 px-3 text-slate-400 max-w-[200px] truncate">{tx.notes || "—"}</td>
                  <td className="py-2 px-3 text-right">
                    <button
                      type="button"
                      onClick={() => void handleDeleteTx(tx.id)}
                      className="p-1 text-slate-500 hover:text-rose-400"
                      title="Delete log entry"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </td>
                </tr>
              ))}
              {filteredTransactions.length === 0 && (
                <tr>
                  <td colSpan={9} className="py-8 text-center text-slate-500">
                    {transactions.length === 0
                      ? "No logged trades or cash events yet. Buy, trim, deposit, or promote from Pre-Buy Pad to track history."
                      : "No transactions match this filter."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {activeTab === "dividends" && (
        <div className={`overflow-x-auto ${forcedTab ? "max-h-[560px]" : "max-h-80"}`}>
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-slate-900/90 border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="py-2.5 px-4 text-left">Holding</th>
                <th className="py-2.5 px-3 text-left">Ex-Div Date</th>
                <th className="py-2.5 px-3 text-left">Pay Date</th>
                <th className="py-2.5 px-3 text-left">Freq</th>
                <th className="py-2.5 px-3 text-right">Yield</th>
                <th className="py-2.5 px-3 text-right">Est. Next Payout</th>
                <th className="py-2.5 px-4 text-right">Annual Income</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {cash > 0 && annualCashInterest > 0 && (
                <tr className="bg-emerald-500/5 hover:bg-emerald-500/10">
                  <td className="py-2 px-4">
                    <span className="font-bold text-emerald-300">CASH SWEEP</span>
                    <span className="text-[11px] text-slate-400 ml-2 tabular-nums">
                      ${cash.toLocaleString("en-US", { maximumFractionDigits: 0 })} balance
                    </span>
                  </td>
                  <td className="py-2 px-3 text-slate-500">—</td>
                  <td className="py-2 px-3 text-slate-400">Monthly</td>
                  <td className="py-2 px-3 text-slate-300">Sweep Interest</td>
                  <td className="py-2 px-3 text-right tabular-nums text-emerald-300 font-medium">
                    {cashApyPct.toFixed(2)}% APY
                  </td>
                  <td className="py-2 px-3 text-right tabular-nums text-cyan-300 font-medium">
                    ${(annualCashInterest / 12).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </td>
                  <td className="py-2 px-4 text-right tabular-nums text-emerald-400 font-semibold">
                    ${annualCashInterest.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </td>
                </tr>
              )}
              {dividends.map((d) => {
                const soon = d.days_until_ex != null && d.days_until_ex >= 0 && d.days_until_ex <= 14;
                return (
                  <tr key={d.symbol} className="hover:bg-slate-800/35">
                    <td className="py-2 px-4">
                      <button
                        type="button"
                        onClick={() => onSelectStock(d.symbol)}
                        className="font-bold text-cyan-300 hover:underline"
                      >
                        {d.symbol}
                      </button>
                      <span className="text-[11px] text-slate-500 ml-2">
                        {d.shares.toLocaleString("en-US", { maximumFractionDigits: 4 })} sh
                      </span>
                    </td>
                    <td className="py-2 px-3 tabular-nums">
                      {d.ex_div_date ? (
                        <span
                          className={
                            soon
                              ? "px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-amber-300 font-semibold"
                              : "text-slate-300"
                          }
                        >
                          {d.ex_div_date}
                          {d.days_until_ex != null && d.days_until_ex >= 0 ? ` (${d.days_until_ex}d)` : ""}
                        </span>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="py-2 px-3 text-slate-400 tabular-nums">{d.payout_date || "—"}</td>
                    <td className="py-2 px-3 text-slate-300">{d.div_frequency || "Quarterly"}</td>
                    <td className="py-2 px-3 text-right tabular-nums text-slate-300">{fmtPct(d.yield_fwd)}</td>
                    <td className="py-2 px-3 text-right tabular-nums text-cyan-300 font-medium">
                      ${d.est_next_payout.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                    </td>
                    <td className="py-2 px-4 text-right tabular-nums text-emerald-400 font-semibold">
                      ${d.annual_dividend.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                    </td>
                  </tr>
                );
              })}
              {dividends.length === 0 && annualCashInterest <= 0 && (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-slate-500">
                    None of your current holdings pay a tracked dividend.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {activeTab === "correlation" && (
        <div className="p-4 space-y-3 text-xs">
          {holdingCount < 2 ? (
            <div className="py-6 text-center text-slate-500">
              Add at least 2 holdings to inspect pairwise 90-day return correlation.
            </div>
          ) : corrLoading && !corr ? (
            <div className="py-6 text-center text-slate-400">Computing 90-day daily return correlations...</div>
          ) : corrError ? (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">{corrError}</div>
          ) : corr && corr.symbols.length >= 2 ? (
            <>
              {corr.high_overlap_pairs.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                  <span className="text-amber-300 font-semibold">High Overlap Pairs (|r| ≥ 0.70):</span>
                  {corr.high_overlap_pairs.map((p) => (
                    <span
                      key={`${p.symbol_a}-${p.symbol_b}`}
                      className="px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/35 text-rose-200 tabular-nums"
                    >
                      {p.symbol_a} ↔ {p.symbol_b}: <strong>{p.correlation.toFixed(2)}</strong>
                    </span>
                  ))}
                </div>
              )}

              <div className="overflow-x-auto">
                <table className="text-[11px] tabular-nums border-collapse">
                  <thead>
                    <tr>
                      <th className="p-2 text-left text-slate-500">Ticker</th>
                      {corr.symbols.map((sym) => (
                        <th key={sym} className="p-2 text-center font-bold text-slate-300 min-w-[58px]">
                          {sym}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {corr.symbols.map((sym, i) => (
                      <tr key={sym}>
                        <td className="p-2 font-bold text-cyan-300">{sym}</td>
                        {corr.symbols.map((colSym, j) => {
                          const val = corr.matrix[i]?.[j];
                          return (
                            <td key={colSym} className="p-1 text-center">
                              <div className={`px-2 py-1.5 rounded font-semibold ${corrCellClass(val, i === j)}`}>
                                {val != null ? val.toFixed(2) : "—"}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <div className="py-6 text-center text-slate-500">Insufficient overlapping price bars for correlation.</div>
          )}
        </div>
      )}
    </section>
  );
};
