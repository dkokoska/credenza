import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ExternalLink,
  Landmark,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  CongressContractConvergenceItem,
  CongressTapeResponse,
  PoliticianTradesResponse,
  PreBuyStage,
} from "../types";

interface Props {
  onSelectStock: (symbol: string) => void;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
}

type TapeFilter = "all" | "buys" | "sells" | "book" | "universe";

export const CongressTapePanel: React.FC<Props> = ({ onSelectStock, onStagePreBuy }) => {
  const [data, setData] = useState<CongressTapeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<TapeFilter>("all");
  const [query, setQuery] = useState("");
  const [stagingSym, setStagingSym] = useState<string | null>(null);
  const [stagedFlash, setStagedFlash] = useState<Set<string>>(new Set());
  const [convergences, setConvergences] = useState<CongressContractConvergenceItem[]>([]);

  // Politician drill-down modal state
  const [selectedPol, setSelectedPol] = useState<{ name: string; bioguideId: string } | null>(null);
  const [polData, setPolData] = useState<PoliticianTradesResponse | null>(null);
  const [polLoading, setPolLoading] = useState(false);

  const loadCached = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getCongressTape({ cacheOnly: true });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load cached Congress tape");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCached();
    api
      .getCongressContractConvergences()
      .then((res) => setConvergences(res.convergences || []))
      .catch(() => {
        // silent optional enrichment
      });
  }, [loadCached]);

  const handleFetchLive = useCallback(async (force: boolean) => {
    setRefreshing(true);
    setError(null);
    try {
      const res = await api.getCongressTape({ forceRefresh: force, cacheOnly: false });
      setData(res);
      if (res.error) setError(res.error);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch Congress tape");
    } finally {
      setRefreshing(false);
    }
  }, []);

  const handleOpenPolitician = useCallback(async (name: string, bioguideId: string) => {
    setSelectedPol({ name, bioguideId });
    setPolLoading(true);
    setPolData(null);
    try {
      const res = await api.getCongressPolitician({ name, bioguideId });
      setPolData(res);
    } catch (err) {
      setPolData({
        ok: false,
        politician: name,
        bioguide_id: bioguideId,
        yearly_volume: [],
        sectors: [],
        trades: [],
        error: err instanceof Error ? err.message : "Politician lookup failed",
        budget: data?.budget ?? {
          configured: false,
          usage_date_et: "",
          daily_used: 0,
          daily_cap: 150,
          daily_remaining: 150,
          call_count: 0,
        },
      });
    } finally {
      setPolLoading(false);
    }
  }, [data?.budget]);

  const handleStage = useCallback(
    async (sym: string) => {
      if (!onStagePreBuy || !sym) return;
      setStagingSym(sym);
      try {
        await onStagePreBuy(sym, "researching");
        setStagedFlash((prev) => new Set(prev).add(sym));
      } finally {
        setStagingSym(null);
      }
    },
    [onStagePreBuy]
  );

  const q = query.trim().toLowerCase();
  const filteredTrades = useMemo(() => {
    const list = data?.trades ?? [];
    return list.filter((t) => {
      if (q) {
        const hay = `${t.ticker} ${t.politician} ${t.asset_name} ${t.party} ${t.chamber}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      const tx = t.transaction.toLowerCase();
      if (filter === "buys") return tx.includes("purchase") || tx.includes("buy");
      if (filter === "sells") return tx.includes("sale") || tx.includes("sell");
      if (filter === "book") return t.is_held || t.is_staged;
      if (filter === "universe") return t.in_universe;
      return true;
    });
  }, [data?.trades, filter, q]);

  const summary = data?.summary;
  const budget = data?.budget;

  return (
    <div className="space-y-4">
      {/* Slim KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">Disclosures</div>
          <div className="text-lg font-bold text-slate-100 tabular-nums mt-0.5">
            {summary?.total ?? "—"}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">Held / Staged Hits</div>
          <div className={`text-lg font-bold tabular-nums mt-0.5 ${((summary?.held_hits ?? 0) + (summary?.staged_hits ?? 0)) > 0 ? "text-amber-300" : "text-slate-300"}`}>
            {summary ? `${summary.held_hits} / ${summary.staged_hits}` : "—"}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">Cluster Buys</div>
          <div className="text-lg font-bold text-cyan-300 tabular-nums mt-0.5">
            {summary?.cluster_count ?? "—"}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">Buys / Sells</div>
          <div className="text-sm font-bold tabular-nums mt-1 flex items-center gap-2">
            <span className="text-emerald-300">{summary?.buys ?? 0} buy</span>
            <span className="text-slate-600">/</span>
            <span className="text-rose-300">{summary?.sells ?? 0} sell</span>
          </div>
        </div>
      </div>

      {/* Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2">
        <div className="flex flex-wrap items-center gap-1">
          {[
            { id: "all" as TapeFilter, label: "All" },
            { id: "buys" as TapeFilter, label: "Buys" },
            { id: "sells" as TapeFilter, label: "Sells" },
            { id: "book" as TapeFilter, label: "Held / Staged" },
            { id: "universe" as TapeFilter, label: "Alpha Universe" },
          ].map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setFilter(f.id)}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition ${
                filter === f.id
                  ? "bg-cyan-500/20 border-cyan-500/40 text-cyan-300"
                  : "border-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3 h-3 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Ticker, member, party..."
              className="w-44 pl-7 pr-2.5 py-1 rounded-md bg-slate-950 border border-slate-700 text-[11px] text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>
          {budget && (
            <span className="text-[10.5px] px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-400 tabular-nums">
              {budget.daily_used}/{budget.daily_cap} cr
            </span>
          )}
          <button
            type="button"
            disabled={refreshing}
            onClick={() => void handleFetchLive(Boolean(data?.ok && !data?.stale))}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
            {data?.ok ? (data.stale ? "Refresh Tape (5 cr)" : "Force Refresh (5 cr)") : "Fetch Congress Tape (5 cr)"}
          </button>
        </div>
      </div>

      {error && (
        <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-lg px-3 py-2">
          {error}
        </div>
      )}

      {/* Congress × Federal Contract Convergence Banner */}
      {convergences.length > 0 && (
        <div className="bg-emerald-500/10 border border-emerald-500/35 rounded-xl p-3 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-200">
            <Landmark className="w-3.5 h-3.5" />
            Congress × Federal Contract Convergence (0 cr)
          </div>
          <div className="flex flex-wrap gap-2">
            {convergences.map((cv) => {
              const staged = stagedFlash.has(cv.symbol);
              const ttm = cv.ttm_obligations_usd ?? 0;
              const ttmStr =
                ttm >= 1e9 ? `$${(ttm / 1e9).toFixed(2)}B` : `$${(ttm / 1e6).toFixed(0)}M`;
              return (
                <div
                  key={cv.symbol}
                  className="inline-flex flex-wrap items-center gap-2 px-2.5 py-1.5 rounded-lg bg-slate-950/80 border border-emerald-500/30 text-xs tabular-nums"
                >
                  <button
                    type="button"
                    onClick={() => onSelectStock(cv.symbol)}
                    className="font-bold text-cyan-300 hover:text-cyan-200"
                  >
                    {cv.symbol}
                  </button>
                  {cv.bipartisan && (
                    <span className="px-1 py-0.5 rounded bg-purple-500/20 border border-purple-500/40 text-[9px] font-bold text-purple-200">
                      BIPARTISAN
                    </span>
                  )}
                  <span className="text-[11px] text-emerald-200 font-semibold">
                    {ttmStr} fed awards
                    {cv.yoy_growth_pct != null ? ` (${cv.yoy_growth_pct >= 0 ? "+" : ""}${cv.yoy_growth_pct.toFixed(0)}% YoY)` : ""}
                  </span>
                  <span className="text-[11px] text-slate-400">
                    {cv.congress_buys} buy{cv.congress_buys > 1 ? "s" : ""} · {cv.top_agency || "Federal"}
                  </span>
                  {onStagePreBuy && !staged && (
                    <button
                      type="button"
                      disabled={stagingSym === cv.symbol}
                      onClick={() => void handleStage(cv.symbol)}
                      className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-900 hover:bg-cyan-500/20 border border-slate-700 text-[10px] text-slate-200"
                    >
                      <Plus className="w-2.5 h-2.5" />
                      Pre-Buy
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Cluster Buys Banner */}
      {data?.cluster_buys && data.cluster_buys.length > 0 && (
        <div className="bg-amber-500/10 border border-amber-500/35 rounded-xl p-3 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-bold text-amber-200">
            <Sparkles className="w-3.5 h-3.5" />
            Congressional Cluster Buys (2+ members)
          </div>
          <div className="flex flex-wrap gap-2">
            {data.cluster_buys.map((cb) => {
              const staged = cb.is_staged || stagedFlash.has(cb.symbol);
              return (
                <div
                  key={cb.symbol}
                  className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-slate-950/80 border border-slate-800 text-xs"
                >
                  <button
                    type="button"
                    onClick={() => onSelectStock(cb.symbol)}
                    className="font-bold text-cyan-300 hover:text-cyan-200"
                  >
                    {cb.symbol}
                  </button>
                  {cb.bipartisan && (
                    <span className="px-1 py-0.5 rounded bg-purple-500/20 border border-purple-500/40 text-[9px] font-bold text-purple-200">
                      BIPARTISAN
                    </span>
                  )}
                  <span className="text-[11px] text-slate-300">
                    {cb.count} members ({cb.politicians.slice(0, 2).join(", ")}{cb.politicians.length > 2 ? "…" : ""})
                  </span>
                  {onStagePreBuy && !cb.is_held && !staged && (
                    <button
                      type="button"
                      disabled={stagingSym === cb.symbol}
                      onClick={() => void handleStage(cb.symbol)}
                      className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-900 hover:bg-cyan-500/20 border border-slate-700 text-[10px] text-slate-200"
                    >
                      <Plus className="w-2.5 h-2.5" />
                      Pre-Buy
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Main Table */}
      {loading && !data ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-400">
          Loading cached Congress tape...
        </div>
      ) : !data?.ok && (data?.trades?.length ?? 0) === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center space-y-2.5">
          <Landmark className="w-6 h-6 text-cyan-400 mx-auto" />
          <div className="text-sm font-semibold text-slate-200">
            No cached Congress tape yet
          </div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Fetch the latest 300 Capitol Hill STOCK Act disclosures market-wide in one call (5 Firecrawl credits, 24h cache).
          </p>
          <button
            type="button"
            disabled={refreshing}
            onClick={() => void handleFetchLive(false)}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 text-xs font-semibold"
          >
            {refreshing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Landmark className="w-3.5 h-3.5" />}
            Fetch Congress Tape (5 cr)
          </button>
        </div>
      ) : (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="overflow-x-auto max-h-[560px] overflow-y-auto">
            <table className="w-full text-left border-collapse text-xs tabular-nums">
              <thead className="sticky top-0 bg-[#0d1424] z-10">
                <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 px-2.5">Filed</th>
                  <th className="py-2 px-2.5">Ticker</th>
                  <th className="py-2 px-2.5">Politician</th>
                  <th className="py-2 px-2.5">Party / Ch.</th>
                  <th className="py-2 px-2.5">Action</th>
                  <th className="py-2 px-2.5">Amount</th>
                  <th className="py-2 px-2.5 text-right">Excess Ret</th>
                  <th className="py-2 px-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredTrades.map((t, i) => {
                  const isBuy = /purchase|buy/i.test(t.transaction);
                  const partyCls =
                    t.party.startsWith("D")
                      ? "bg-blue-500/20 border-blue-500/40 text-blue-200"
                      : t.party.startsWith("R")
                      ? "bg-rose-500/20 border-rose-500/40 text-rose-200"
                      : "bg-slate-800 border-slate-700 text-slate-300";
                  const staged = t.is_staged || (t.ticker ? stagedFlash.has(t.ticker) : false);
                  return (
                    <tr key={t.trade_id || i} className="hover:bg-slate-800/40">
                      <td className="py-2 px-2.5 text-slate-400 whitespace-nowrap">{t.filed_date || t.traded_date || "—"}</td>
                      <td className="py-2 px-2.5 whitespace-nowrap">
                        {t.ticker ? (
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => onSelectStock(t.ticker)}
                              className="font-bold text-cyan-300 hover:text-cyan-200"
                            >
                              {t.ticker}
                            </button>
                            {t.is_held && (
                              <span className="px-1 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-[8.5px] font-bold text-emerald-300">
                                HELD
                              </span>
                            )}
                            {!t.is_held && staged && (
                              <span className="px-1 py-0.5 rounded bg-indigo-500/20 border border-indigo-500/40 text-[8.5px] font-bold text-indigo-300">
                                STAGED
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-slate-500 truncate max-w-[120px] inline-block" title={t.asset_name}>
                            {t.asset_name || "Bond/Other"}
                          </span>
                        )}
                      </td>
                      <td className="py-2 px-2.5 whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => void handleOpenPolitician(t.politician, t.bioguide_id)}
                          className="text-slate-100 hover:text-cyan-300 font-medium underline decoration-slate-700 hover:decoration-cyan-500/60 underline-offset-2"
                          title="Inspect full disclosed trade history (5 cr, 24h cache)"
                        >
                          {t.politician}
                        </button>
                      </td>
                      <td className="py-2 px-2.5 whitespace-nowrap">
                        <span className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${partyCls}`}>
                          {t.party || "?"} · {t.chamber || "?"}
                        </span>
                      </td>
                      <td className={`py-2 px-2.5 font-semibold whitespace-nowrap ${isBuy ? "text-emerald-300" : "text-rose-300"}`}>
                        {t.transaction}
                      </td>
                      <td className="py-2 px-2.5 text-slate-300 whitespace-nowrap">{t.amount_range || "—"}</td>
                      <td className="py-2 px-2.5 text-right whitespace-nowrap">
                        {t.excess_return_pct != null ? (
                          <span className={t.excess_return_pct >= 0 ? "text-emerald-300 font-semibold" : "text-rose-300 font-semibold"}>
                            {t.excess_return_pct >= 0 ? "+" : ""}
                            {t.excess_return_pct.toFixed(1)}%
                          </span>
                        ) : (
                          <span className="text-slate-600">—</span>
                        )}
                      </td>
                      <td className="py-2 px-2.5 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          {t.ticker && onStagePreBuy && !t.is_held && !staged && (
                            <button
                              type="button"
                              disabled={stagingSym === t.ticker}
                              onClick={() => void handleStage(t.ticker)}
                              className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-900 hover:bg-cyan-500/20 border border-slate-700 text-[10px] text-slate-200"
                            >
                              <Plus className="w-2.5 h-2.5" />
                              Pre-Buy
                            </button>
                          )}
                          {t.trade_url && (
                            <a
                              href={t.trade_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-cyan-400 hover:text-cyan-300"
                              title="Open disclosure on Quiver"
                            >
                              <ExternalLink className="w-3 h-3" />
                            </a>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Politician Drill-Down Modal */}
      {selectedPol && (
        <div
          className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4"
          onClick={() => setSelectedPol(null)}
        >
          <div
            className="w-full max-w-2xl max-h-[85vh] overflow-y-auto bg-[#0b1120] border border-slate-700 rounded-xl shadow-2xl p-4 space-y-3"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-2 border-b border-slate-800 pb-2.5">
              <div>
                <h3 className="text-base font-bold text-slate-100">{selectedPol.name}</h3>
                <p className="text-xs text-slate-400">
                  {polData?.party ? `${polData.party} · ` : ""}
                  {polData?.chamber ? `${polData.chamber} · ` : ""}
                  {polData?.net_worth ? `Est. Net Worth: ${polData.net_worth}` : "Disclosed Trade History"}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedPol(null)}
                className="text-slate-400 hover:text-slate-100 p-1"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {polLoading ? (
              <div className="py-10 flex items-center justify-center gap-2 text-xs text-slate-400">
                <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
                Loading politician track record (5 cr, 24h cache)...
              </div>
            ) : polData?.error ? (
              <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-lg p-3">
                {polData.error}
              </div>
            ) : (
              <div className="overflow-x-auto rounded-lg border border-slate-800">
                <table className="w-full text-xs tabular-nums">
                  <thead className="text-[10px] uppercase text-slate-500 border-b border-slate-800">
                    <tr>
                      <th className="text-left px-3 py-1.5">Date</th>
                      <th className="text-left px-2 py-1.5">Ticker</th>
                      <th className="text-left px-2 py-1.5">Action</th>
                      <th className="text-left px-2 py-1.5">Amount</th>
                      <th className="text-right px-3 py-1.5">Excess Ret</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {(polData?.trades ?? []).map((pt, idx) => (
                      <tr key={idx} className="hover:bg-slate-800/40">
                        <td className="px-3 py-1.5 text-slate-400">{pt.traded_date || pt.filed_date || "—"}</td>
                        <td className="px-2 py-1.5">
                          {pt.ticker ? (
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedPol(null);
                                onSelectStock(pt.ticker);
                              }}
                              className="font-bold text-cyan-300 hover:text-cyan-200"
                            >
                              {pt.ticker}
                            </button>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className={`px-2 py-1.5 font-semibold ${/purchase|buy/i.test(pt.transaction) ? "text-emerald-300" : "text-rose-300"}`}>
                          {pt.transaction}
                        </td>
                        <td className="px-2 py-1.5 text-slate-300">{pt.amount_range || "—"}</td>
                        <td className="px-3 py-1.5 text-right">
                          {pt.excess_return_pct != null ? `${pt.excess_return_pct >= 0 ? "+" : ""}${pt.excess_return_pct.toFixed(1)}%` : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
