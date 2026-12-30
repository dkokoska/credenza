import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Calendar,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileText,
  LockOpen,
  Plus,
  RefreshCw,
  Search,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { api } from "../api";
import type { IpoLockupItem, IpoRadarResponse, PreBuyStage } from "../types";

interface Props {
  onSelectStock: (symbol: string) => void;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
}

type SubTab = "lockups" | "recent" | "upcoming" | "filings";
type RecentFilter = "all" | "pullbacks" | "winners";

function fmtUsdCompact(val: number | null | undefined): string {
  if (val == null || !Number.isFinite(val) || val === 0) return "—";
  const abs = Math.abs(val);
  if (abs >= 1e12) return `$${(val / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `$${(val / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `$${(val / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `$${(val / 1e3).toFixed(0)}K`;
  return `$${val.toFixed(0)}`;
}

const BUCKET_META: { key: string; title: string; subtitle: string }[] = [
  { key: "this_week", title: "This Week", subtitle: "Immediate supply overhang" },
  { key: "next_week", title: "Next Week", subtitle: "Approaching unlock window" },
  { key: "after_next_week", title: "After Next Week", subtitle: "Forward calendar" },
];

export const IpoRadarPanel: React.FC<Props> = ({ onSelectStock, onStagePreBuy }) => {
  const [data, setData] = useState<IpoRadarResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [subTab, setSubTab] = useState<SubTab>("lockups");
  const [searchQuery, setSearchQuery] = useState("");
  const [recentFilter, setRecentFilter] = useState<RecentFilter>("all");
  const [showConditional, setShowConditional] = useState(false);
  const [showExpired, setShowExpired] = useState(false);
  const [stagingSym, setStagingSym] = useState<string | null>(null);
  const [stagedFlash, setStagedFlash] = useState<Set<string>>(new Set());

  const loadData = useCallback(async (force = false) => {
    if (force) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await api.getIpoRadar(force);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load IPO & Lockup radar");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadData(false);
  }, [loadData]);

  const q = searchQuery.trim().toLowerCase();

  const groupedLockups = useMemo(() => {
    const out: Record<string, IpoLockupItem[]> = {
      this_week: [],
      next_week: [],
      after_next_week: [],
      conditional: [],
      expired: [],
    };
    for (const item of data?.lockups ?? []) {
      if (q && !item.symbol.toLowerCase().includes(q) && !item.company_name.toLowerCase().includes(q)) {
        continue;
      }
      const b = item.bucket in out ? item.bucket : "after_next_week";
      out[b].push(item);
    }
    return out;
  }, [data?.lockups, q]);

  const filteredRecent = useMemo(() => {
    const items = data?.recent_ipos ?? [];
    return items.filter((it) => {
      if (q && !it.symbol.toLowerCase().includes(q) && !it.company_name.toLowerCase().includes(q)) {
        return false;
      }
      if (recentFilter === "pullbacks") return it.return_pct != null && it.return_pct < 0;
      if (recentFilter === "winners") return it.return_pct != null && it.return_pct > 0;
      return true;
    });
  }, [data?.recent_ipos, q, recentFilter]);

  const filteredUpcoming = useMemo(() => {
    return (data?.upcoming_ipos ?? []).filter(
      (it) => !q || it.symbol.toLowerCase().includes(q) || it.company_name.toLowerCase().includes(q)
    );
  }, [data?.upcoming_ipos, q]);

  const filteredFilings = useMemo(() => {
    return (data?.filings ?? []).filter(
      (it) => !q || it.symbol.toLowerCase().includes(q) || it.company_name.toLowerCase().includes(q)
    );
  }, [data?.filings, q]);

  const handleStage = useCallback(
    async (sym: string) => {
      if (!onStagePreBuy) return;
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

  const renderLockupRows = (rows: IpoLockupItem[], showDate = true) => (
    <div className="overflow-x-auto">
      <table className="w-full text-left border-collapse text-xs">
        <thead>
          <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-500">
            <th className="py-2 px-2.5">Symbol</th>
            <th className="py-2 px-2.5">Company</th>
            {showDate && <th className="py-2 px-2.5">Lockup Date</th>}
            {showDate && <th className="py-2 px-2.5 text-right">Days Left</th>}
            <th className="py-2 px-2.5 text-right">Shares</th>
            <th className="py-2 px-2.5 text-right">Unlock Value</th>
            <th className="py-2 px-2.5">Trigger</th>
            <th className="py-2 px-2.5 text-right">Filing</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800/70">
          {rows.map((row, idx) => {
            const days = row.days_left;
            const badgeClass =
              days != null && days >= 0 && days <= 7
                ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
                : days != null && days > 7 && days <= 30
                ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                : "bg-slate-800 border-slate-700 text-slate-300";
            return (
              <tr key={`${row.symbol}-${row.lockup_date ?? idx}-${idx}`} className="hover:bg-slate-800/40">
                <td className="py-2 px-2.5 whitespace-nowrap">
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onSelectStock(row.symbol)}
                      className="font-bold text-cyan-300 hover:text-cyan-200"
                    >
                      {row.symbol}
                    </button>
                    {row.is_held && (
                      <span className="px-1 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-[8.5px] font-bold text-emerald-300">
                        HELD
                      </span>
                    )}
                    {!row.is_held && row.is_staged && (
                      <span className="px-1 py-0.5 rounded bg-indigo-500/20 border border-indigo-500/40 text-[8.5px] font-bold text-indigo-300">
                        STAGED
                      </span>
                    )}
                  </div>
                </td>
                <td className="py-2 px-2.5 text-slate-300 max-w-[220px] truncate">{row.company_name}</td>
                {showDate && (
                  <td className="py-2 px-2.5 text-slate-300 whitespace-nowrap tabular-nums">
                    {row.lockup_date || "—"}
                  </td>
                )}
                {showDate && (
                  <td className="py-2 px-2.5 text-right whitespace-nowrap">
                    {days != null ? (
                      <span className={`px-1.5 py-0.5 rounded border text-[10.5px] font-semibold tabular-nums ${badgeClass}`}>
                        {days < 0 ? `${Math.abs(days)}d ago` : days === 0 ? "Today" : `${days}d`}
                      </span>
                    ) : (
                      <span className="text-slate-500">—</span>
                    )}
                  </td>
                )}
                <td className="py-2 px-2.5 text-right text-slate-200 tabular-nums whitespace-nowrap">
                  {row.shares_unlocking || "—"}
                </td>
                <td className="py-2 px-2.5 text-right font-semibold text-slate-100 tabular-nums whitespace-nowrap">
                  {row.unlock_value || "—"}
                </td>
                <td className="py-2 px-2.5 text-slate-400 max-w-[230px] truncate" title={row.lockup_trigger || ""}>
                  {row.lockup_trigger || "—"}
                </td>
                <td className="py-2 px-2.5 text-right whitespace-nowrap">
                  {row.filing_url ? (
                    <a
                      href={row.filing_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-0.5 text-[10.5px] text-cyan-400 hover:text-cyan-300"
                    >
                      sec.gov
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
  );

  const summary = data?.summary;

  return (
    <div className="space-y-4">
      {/* Slim KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-2.5">
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">Upcoming Lockups</div>
          <div className="text-lg font-bold text-slate-100 tabular-nums mt-0.5">
            {summary?.upcoming_lockups_count ?? "—"}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">Next 7 Days</div>
          <div className="text-lg font-bold text-rose-300 tabular-nums mt-0.5">
            {summary ? `${summary.lockups_7d_count} · ${fmtUsdCompact(summary.lockups_7d_value_usd)}` : "—"}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">Held / Staged</div>
          <div className={`text-lg font-bold tabular-nums mt-0.5 ${(summary?.held_or_staged_lockups ?? 0) > 0 ? "text-amber-300" : "text-slate-300"}`}>
            {summary?.held_or_staged_lockups ?? "—"}
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">{data?.year ?? 2026} IPOs</div>
          <div className="text-sm font-bold tabular-nums mt-1 flex items-center gap-2">
            <span className="text-rose-300">{summary?.recent_pullbacks_count ?? 0} down</span>
            <span className="text-slate-600">/</span>
            <span className="text-emerald-300">{summary?.recent_winners_count ?? 0} up</span>
          </div>
        </div>
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">S-1 Filings</div>
          <div className="text-lg font-bold text-cyan-300 tabular-nums mt-0.5">
            {summary?.filings_count ?? "—"}
          </div>
        </div>
      </div>

      {/* Sub-tab bar + Search + Refresh */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2">
        <div className="flex flex-wrap items-center gap-1">
          {[
            { id: "lockups" as SubTab, label: "Lockups", icon: LockOpen, count: summary?.upcoming_lockups_count },
            { id: "recent" as SubTab, label: "Recent IPOs", icon: TrendingDown, count: summary?.recent_ipos_count },
            { id: "upcoming" as SubTab, label: "Upcoming", icon: Calendar, count: summary?.upcoming_ipos_count },
            { id: "filings" as SubTab, label: "S-1 Filings", icon: FileText, count: summary?.filings_count },
          ].map((t) => {
            const Icon = t.icon;
            const active = subTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setSubTab(t.id)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium transition ${
                  active
                    ? "bg-cyan-500/20 border border-cyan-500/40 text-cyan-300"
                    : "border border-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {t.label}
                {t.count != null && (
                  <span className="px-1 rounded bg-slate-950/80 text-[10px] tabular-nums text-slate-400">
                    {t.count}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3 h-3 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search ticker or company..."
              className="w-44 pl-7 pr-2.5 py-1 rounded-md bg-slate-950 border border-slate-700 text-[11px] text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>
          <button
            type="button"
            onClick={() => void loadData(true)}
            disabled={refreshing || loading}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50"
            title="Refresh IPO & Lockup feed"
          >
            <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-lg px-3 py-2">
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 flex items-center justify-center text-xs text-slate-400 gap-2">
          <RefreshCw className="w-4 h-4 animate-spin text-cyan-400" />
          Loading IPO & lockup calendar...
        </div>
      ) : null}

      {/* LOCKUPS TAB */}
      {data && subTab === "lockups" && (
        <div className="space-y-3">
          {BUCKET_META.map((bm) => {
            const rows = groupedLockups[bm.key] ?? [];
            return (
              <div key={bm.key} className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                <div className="px-3.5 py-2 border-b border-slate-800 flex items-center justify-between">
                  <div>
                    <span className="text-xs font-bold text-slate-100">{bm.title}</span>
                    <span className="text-[11px] text-slate-500 ml-2">{bm.subtitle}</span>
                  </div>
                  <span className="text-[11px] text-slate-400 tabular-nums">{rows.length}</span>
                </div>
                {rows.length > 0 ? (
                  renderLockupRows(rows, true)
                ) : (
                  <div className="px-3.5 py-4 text-xs text-slate-500">No lockup expirations in this window.</div>
                )}
              </div>
            );
          })}

          {groupedLockups.conditional.length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
              <button
                type="button"
                onClick={() => setShowConditional((v) => !v)}
                className="w-full px-3.5 py-2 flex items-center justify-between text-left hover:bg-slate-800/40"
              >
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-300">
                  {showConditional ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                  Conditional Lockups
                </span>
                <span className="text-[11px] text-slate-500 tabular-nums">{groupedLockups.conditional.length}</span>
              </button>
              {showConditional && (
                <div className="border-t border-slate-800">{renderLockupRows(groupedLockups.conditional, false)}</div>
              )}
            </div>
          )}

          {groupedLockups.expired.length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
              <button
                type="button"
                onClick={() => setShowExpired((v) => !v)}
                className="w-full px-3.5 py-2 flex items-center justify-between text-left hover:bg-slate-800/40"
              >
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-400">
                  {showExpired ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                  Recently Expired
                </span>
                <span className="text-[11px] text-slate-500 tabular-nums">{groupedLockups.expired.length}</span>
              </button>
              {showExpired && (
                <div className="border-t border-slate-800">{renderLockupRows(groupedLockups.expired, true)}</div>
              )}
            </div>
          )}
        </div>
      )}

      {/* RECENT IPOS TAB */}
      {data && subTab === "recent" && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-3.5 py-2 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1">
              {[
                { id: "all" as RecentFilter, label: "All", icon: null },
                { id: "pullbacks" as RecentFilter, label: "Pullbacks", icon: TrendingDown },
                { id: "winners" as RecentFilter, label: "Winners", icon: TrendingUp },
              ].map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setRecentFilter(f.id)}
                  className={`px-2 py-0.5 rounded text-[11px] border transition ${
                    recentFilter === f.id
                      ? "bg-cyan-500/20 border-cyan-500/40 text-cyan-300 font-semibold"
                      : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
            <span className="text-[11px] text-slate-500 tabular-nums">{filteredRecent.length} shown</span>
          </div>
          <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="sticky top-0 bg-[#0d1424] z-10">
                <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 px-2.5">IPO Date</th>
                  <th className="py-2 px-2.5">Symbol</th>
                  <th className="py-2 px-2.5">Company</th>
                  <th className="py-2 px-2.5 text-right">IPO Price</th>
                  <th className="py-2 px-2.5 text-right">Current</th>
                  <th className="py-2 px-2.5 text-right">Return</th>
                  {onStagePreBuy && <th className="py-2 px-2.5 text-right">Action</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredRecent.map((row) => {
                  const ret = row.return_pct;
                  const alreadyStaged = row.is_staged || stagedFlash.has(row.symbol);
                  return (
                    <tr key={`${row.symbol}-${row.ipo_date ?? ""}`} className="hover:bg-slate-800/40">
                      <td className="py-2 px-2.5 text-slate-400 whitespace-nowrap tabular-nums">{row.ipo_date || "—"}</td>
                      <td className="py-2 px-2.5 whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => onSelectStock(row.symbol)}
                          className="font-bold text-cyan-300 hover:text-cyan-200"
                        >
                          {row.symbol}
                        </button>
                      </td>
                      <td className="py-2 px-2.5 text-slate-300 max-w-[260px] truncate">{row.company_name}</td>
                      <td className="py-2 px-2.5 text-right text-slate-300 tabular-nums">
                        {row.ipo_price != null ? `$${row.ipo_price.toFixed(2)}` : "—"}
                      </td>
                      <td className="py-2 px-2.5 text-right text-slate-100 tabular-nums font-medium">
                        {row.current_price != null ? `$${row.current_price.toFixed(2)}` : "—"}
                      </td>
                      <td className="py-2 px-2.5 text-right tabular-nums font-semibold">
                        {ret != null ? (
                          <span className={ret >= 0 ? "text-emerald-300" : "text-rose-300"}>
                            {ret >= 0 ? "+" : ""}
                            {ret.toFixed(2)}%
                          </span>
                        ) : (
                          <span className="text-slate-500">—</span>
                        )}
                      </td>
                      {onStagePreBuy && (
                        <td className="py-2 px-2.5 text-right whitespace-nowrap">
                          {row.is_held ? (
                            <span className="text-[10px] text-emerald-400 font-semibold">Held</span>
                          ) : alreadyStaged ? (
                            <span className="text-[10px] text-indigo-300 font-semibold">Staged</span>
                          ) : (
                            <button
                              type="button"
                              onClick={() => void handleStage(row.symbol)}
                              disabled={stagingSym === row.symbol}
                              className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded bg-slate-900 hover:bg-cyan-500/20 border border-slate-700 hover:border-cyan-500/40 text-[10.5px] text-slate-200 hover:text-cyan-200 disabled:opacity-50"
                            >
                              <Plus className="w-3 h-3" />
                              Pre-Buy
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
                {filteredRecent.length === 0 && (
                  <tr>
                    <td colSpan={onStagePreBuy ? 7 : 6} className="py-6 text-center text-slate-500">
                      No matching IPOs found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* UPCOMING TAB */}
      {data && subTab === "upcoming" && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          {filteredUpcoming.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-500">
              No scheduled upcoming IPOs on the calendar right now. Check the S-1 Filings tab for companies in the pipeline.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-500">
                    <th className="py-2 px-2.5">Date</th>
                    <th className="py-2 px-2.5">Symbol</th>
                    <th className="py-2 px-2.5">Company</th>
                    <th className="py-2 px-2.5 text-right">Price Range</th>
                    <th className="py-2 px-2.5 text-right">Shares</th>
                    <th className="py-2 px-2.5">Exchange</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {filteredUpcoming.map((row, idx) => (
                    <tr key={`${row.symbol}-${idx}`} className="hover:bg-slate-800/40">
                      <td className="py-2 px-2.5 text-slate-300 tabular-nums whitespace-nowrap">{row.ipo_date || "TBD"}</td>
                      <td className="py-2 px-2.5 font-bold text-cyan-300">{row.symbol}</td>
                      <td className="py-2 px-2.5 text-slate-200">{row.company_name}</td>
                      <td className="py-2 px-2.5 text-right text-slate-300 tabular-nums">{row.price_range || "—"}</td>
                      <td className="py-2 px-2.5 text-right text-slate-300 tabular-nums">{row.shares_offered || "—"}</td>
                      <td className="py-2 px-2.5 text-slate-400">{row.exchange || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* S-1 FILINGS TAB */}
      {data && subTab === "filings" && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-3.5 py-2 border-b border-slate-800 flex items-center justify-between text-[11px] text-slate-500">
            <span>Source: {data.sources?.filings === "sec_efts" ? "SEC EDGAR EFTS" : "StockAnalysis"}</span>
            <span className="tabular-nums">{filteredFilings.length} filings</span>
          </div>
          <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="sticky top-0 bg-[#0d1424] z-10">
                <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 px-2.5">Filing Date</th>
                  <th className="py-2 px-2.5">Symbol</th>
                  <th className="py-2 px-2.5">Company</th>
                  <th className="py-2 px-2.5">Form</th>
                  <th className="py-2 px-2.5 text-right">Price Range</th>
                  <th className="py-2 px-2.5 text-right">Shares</th>
                  <th className="py-2 px-2.5 text-right">Link</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredFilings.map((row, idx) => (
                  <tr key={`${row.company_name}-${row.filing_date ?? idx}-${idx}`} className="hover:bg-slate-800/40">
                    <td className="py-2 px-2.5 text-slate-400 tabular-nums whitespace-nowrap">{row.filing_date || "—"}</td>
                    <td className="py-2 px-2.5 font-semibold text-slate-200">{row.symbol || "TBD"}</td>
                    <td className="py-2 px-2.5 text-slate-300 max-w-[260px] truncate">{row.company_name}</td>
                    <td className="py-2 px-2.5">
                      <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] text-slate-300">
                        {row.form || "S-1"}
                      </span>
                    </td>
                    <td className="py-2 px-2.5 text-right text-slate-300 tabular-nums">{row.price_range || "—"}</td>
                    <td className="py-2 px-2.5 text-right text-slate-300 tabular-nums">{row.shares_offered || "—"}</td>
                    <td className="py-2 px-2.5 text-right">
                      {row.filing_url ? (
                        <a
                          href={row.filing_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-0.5 text-[10.5px] text-cyan-400 hover:text-cyan-300"
                        >
                          sec.gov
                          <ExternalLink className="w-3 h-3" />
                        </a>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
