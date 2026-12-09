import React, { useEffect, useMemo, useRef, useState } from "react";
import { Clock, ExternalLink, FileText, RefreshCw, ShieldAlert } from "lucide-react";
import { api } from "../api";
import type { InsiderTransactionItem } from "../types";
import { fmtCompact, fmtPrice } from "../utils/format";

interface Props {
  symbol: string;
  hasRecentForm4?: boolean;
}

export const StockInsiderCard: React.FC<Props> = ({ symbol, hasRecentForm4 }) => {
  const mountedRef = useRef(true);
  const symbolRef = useRef(symbol);
  symbolRef.current = symbol;

  const [items, setItems] = useState<InsiderTransactionItem[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastRefreshedAt, setLastRefreshedAt] = useState<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    setItems(null);
    setLoading(false);
    setError(null);
    setLastRefreshedAt(null);
  }, [symbol]);

  const loadInsider = async () => {
    const reqSymbol = symbol;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getInsiderForStock(reqSymbol);
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setItems(res);
      setLastRefreshedAt(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setError(err instanceof Error ? err.message : "Failed to load insider filings");
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setLoading(false);
      }
    }
  };

  const summary = useMemo(() => {
    if (!items) return null;
    const buys = items.filter((t) => t.action === "Buy");
    const sells = items.filter((t) => t.action === "Sell");
    return {
      buyCount: buys.length,
      sellCount: sells.length,
      buyValue: buys.reduce((acc, t) => acc + (t.value ?? 0), 0),
      sellValue: sells.reduce((acc, t) => acc + (t.value ?? 0), 0),
    };
  }, [items]);

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <FileText className="w-4 h-4 text-violet-400 shrink-0" />
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-100">
                SEC EDGAR Form 4 &amp; Insider Activity
              </h3>
              {hasRecentForm4 && (
                <span className="px-1.5 py-0.5 rounded bg-violet-500/20 border border-violet-500/35 text-violet-300 text-[10px] font-bold">
                  Recent Form 4
                </span>
              )}
            </div>
            <p className="text-[11px] text-slate-400">
              On-demand insider purchases, sales, and executive Form 4 filings for {symbol}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {lastRefreshedAt && (
            <span className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-950 border border-slate-800 text-[11px] text-slate-400 tabular-nums">
              <Clock className="w-3 h-3 text-slate-500" />
              Last checked: {lastRefreshedAt}
            </span>
          )}
          <button
            type="button"
            onClick={loadInsider}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/40 text-violet-200 text-xs font-semibold transition disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            {loading ? "Loading..." : items === null ? "Load Insider Filings" : "Refresh"}
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {items === null && !loading && !error && (
        <div className="py-6 px-4 text-center text-xs text-slate-400 border border-dashed border-slate-800 rounded-lg">
          Insider filings load on demand so navigating tickers stays fast. Click{" "}
          <span className="text-violet-300 font-semibold">Load Insider Filings</span> to fetch Form 4 trades for{" "}
          {symbol}.
        </div>
      )}

      {items !== null && items.length === 0 && !loading && (
        <div className="py-6 px-4 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-lg">
          No recent insider transactions or Form 4 filings found for {symbol}.
        </div>
      )}

      {items !== null && items.length > 0 && (
        <>
          {summary && (
            <div className="flex flex-wrap items-center gap-2 text-xs tabular-nums">
              <span className="px-2.5 py-1 rounded-md bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 font-semibold">
                {summary.buyCount} Buy{summary.buyCount === 1 ? "" : "s"}
                {summary.buyValue > 0 ? ` · ${fmtCompact(summary.buyValue, true)}` : ""}
              </span>
              <span className="px-2.5 py-1 rounded-md bg-rose-500/10 border border-rose-500/30 text-rose-300 font-semibold">
                {summary.sellCount} Sell{summary.sellCount === 1 ? "" : "s"}
                {summary.sellValue > 0 ? ` · ${fmtCompact(summary.sellValue, true)}` : ""}
              </span>
              <span className="text-[11px] text-slate-500">
                Showing {Math.min(items.length, 15)} of {items.length} transaction{items.length === 1 ? "" : "s"}
              </span>
            </div>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3 font-medium">Insider</th>
                  <th className="py-2 px-3 font-medium">Action</th>
                  <th className="py-2 px-3 font-medium">Date</th>
                  <th className="py-2 px-3 font-medium text-right">Shares</th>
                  <th className="py-2 px-3 font-medium text-right">Price</th>
                  <th className="py-2 px-3 font-medium text-right">Value</th>
                  <th className="py-2 pl-3 font-medium text-right">Filing</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {items.slice(0, 15).map((tx, idx) => {
                  const actionCls =
                    tx.action === "Buy"
                      ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                      : tx.action === "Sell"
                      ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                      : "bg-slate-800 border-slate-700 text-slate-300";
                  return (
                    <tr key={`${tx.insider_name}-${tx.transaction_date}-${idx}`} className="hover:bg-slate-800/30">
                      <td className="py-2 pr-3">
                        <div className="font-medium text-slate-200">{tx.insider_name}</div>
                        {tx.insider_title && (
                          <div className="text-[10px] text-slate-500 truncate max-w-[220px]">
                            {tx.insider_title}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3">
                        <span className={`px-2 py-0.5 rounded border text-[10px] font-bold uppercase ${actionCls}`}>
                          {tx.action}
                        </span>
                      </td>
                      <td className="py-2 px-3 tabular-nums text-slate-300 whitespace-nowrap">
                        {tx.transaction_date || tx.filed_at?.slice(0, 10) || "—"}
                      </td>
                      <td className="py-2 px-3 tabular-nums text-right text-slate-300">
                        {tx.shares != null ? tx.shares.toLocaleString("en-US", { maximumFractionDigits: 0 }) : "—"}
                      </td>
                      <td className="py-2 px-3 tabular-nums text-right text-slate-300">
                        {tx.price != null ? fmtPrice(tx.price) : "—"}
                      </td>
                      <td className="py-2 px-3 tabular-nums text-right font-medium text-slate-200">
                        {tx.value != null ? fmtCompact(tx.value, true) : "—"}
                      </td>
                      <td className="py-2 pl-3 text-right">
                        {tx.filing_url ? (
                          <a
                            href={tx.filing_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-cyan-400 hover:text-cyan-300"
                          >
                            {tx.source === "SEC EDGAR" ? "Form 4" : "View"}
                            <ExternalLink className="w-3 h-3" />
                          </a>
                        ) : (
                          <span className="text-slate-600">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
};
