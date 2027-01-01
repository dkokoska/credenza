import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Compass,
  ExternalLink,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Settings2,
  Target,
} from "lucide-react";
import { api } from "../api";
import { InfoTooltip } from "../components/InfoTooltip";
import type { SwapSimulatorSeed } from "../components/SwapSimulatorModal";
import type {
  InvestorProfileSettings,
  PtCalibrationAuditItem,
  PtCustomSummaryItem,
  StockSummary,
} from "../types";
import { fmtPct, fmtPrice } from "../utils/format";

interface Props {
  watchlist: StockSummary[];
  ownedSymbols?: string[];
  initialSymbol?: string;
  openNonce?: number;
  onSelectStock: (symbol: string) => void;
  onOpenValuation?: (symbol: string) => void;
  onOpenSwapSimulator?: (seed?: Partial<SwapSimulatorSeed>) => void;
  onOpenMacroHorizon?: () => void;
  onPtPublished: () => Promise<void> | void;
}

type LedgerFilter = "all" | "owned" | "watchlist" | "flagged" | "stale";

function daysAgo(iso?: string | null): number | null {
  if (!iso) return null;
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return null;
  return Math.max(0, Math.floor((Date.now() - ts) / 86_400_000));
}

function formatFlagLabel(flag: string): string {
  switch (flag) {
    case "stale_custom":
      return "Stale";
    case "wide_street_divergence":
      return "vs Street";
    case "below_spot":
      return "Below Spot";
    case "missing_pt":
      return "Missing PT";
    case "post_earnings":
      return "Post-Earnings";
    default:
      return flag.replace(/_/g, " ");
  }
}

export const PtBuilderPage: React.FC<Props> = ({
  watchlist,
  ownedSymbols = [],
  onSelectStock,
  onOpenValuation,
  onOpenMacroHorizon,
  onPtPublished,
}) => {
  const [customList, setCustomList] = useState<PtCustomSummaryItem[]>([]);
  const [auditQueue, setAuditQueue] = useState<PtCalibrationAuditItem[]>([]);
  const [playbook, setPlaybook] = useState<InvestorProfileSettings | null>(null);
  const [macroLabel, setMacroLabel] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resettingSym, setResettingSym] = useState<string | null>(null);

  const [ledgerFilter, setLedgerFilter] = useState<LedgerFilter>("all");
  const [tableSearch, setTableSearch] = useState("");
  const [jumpQuery, setJumpQuery] = useState("");
  const [jumpOpen, setJumpOpen] = useState(false);

  const [editingHurdles, setEditingHurdles] = useState(false);
  const [hurdleUpside, setHurdleUpside] = useState("18");
  const [hurdleRr, setHurdleRr] = useState("1.75");
  const [savingHurdles, setSavingHurdles] = useState(false);

  const openTickerValuation = useCallback(
    (sym: string) => {
      const clean = sym.trim().toUpperCase();
      if (!clean) return;
      if (onOpenValuation) {
        onOpenValuation(clean);
      } else {
        onSelectStock(clean);
      }
    },
    [onOpenValuation, onSelectStock]
  );

  const loadLedger = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const [custRes, auditRes, pbRes, macroRes] = await Promise.allSettled([
        api.getPtBuilderCustomList(),
        api.getPtCalibrationAudit(50),
        api.getInvestorPlaybook(),
        api.getMacroHorizon(false),
      ]);
      if (custRes.status === "fulfilled") setCustomList(custRes.value);
      if (auditRes.status === "fulfilled") setAuditQueue(auditRes.value);
      if (pbRes.status === "fulfilled") {
        setPlaybook(pbRes.value);
        setHurdleUpside(String(pbRes.value.min_upside_to_base_pct ?? 18));
        setHurdleRr(String(pbRes.value.min_asymmetry_rr ?? 1.75));
      }
      if (macroRes.status === "fulfilled" && macroRes.value) {
        const quad = macroRes.value.quadrant;
        setMacroLabel(quad ? String(quad) : null);
      }
      if (custRes.status === "rejected" && auditRes.status === "rejected") {
        setError("Could not load Target Lock ledger data.");
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadLedger(false);
  }, [loadLedger]);

  const ownedSet = useMemo(
    () => new Set(ownedSymbols.map((s) => s.trim().toUpperCase())),
    [ownedSymbols]
  );

  const flaggedSet = useMemo(
    () => new Set(auditQueue.map((a) => a.symbol.toUpperCase())),
    [auditQueue]
  );

  const watchlistSet = useMemo(
    () => new Set(watchlist.map((w) => w.symbol.toUpperCase())),
    [watchlist]
  );

  const jumpMatches = useMemo(() => {
    const q = jumpQuery.trim().toLowerCase();
    const pool = q
      ? watchlist.filter(
          (w) =>
            w.symbol.toLowerCase().includes(q) ||
            (w.name || "").toLowerCase().includes(q)
        )
      : watchlist.filter((w) => ownedSet.has(w.symbol.toUpperCase())).slice(0, 8);
    return (pool.length > 0 ? pool : watchlist).slice(0, 8);
  }, [jumpQuery, watchlist, ownedSet]);

  const kpis = useMemo(() => {
    const lockedCount = customList.length;
    const totalBook = watchlist.length;
    const ownedLocked = customList.filter((c) => ownedSet.has(c.symbol.toUpperCase())).length;
    const upsides = customList
      .map((c) => c.upside_pct)
      .filter((v): v is number => v != null && Number.isFinite(v));
    const avgUpside = upsides.length > 0 ? upsides.reduce((a, b) => a + b, 0) / upsides.length : null;
    const criticalCount = auditQueue.filter((a) => a.severity === "critical").length;
    const warningCount = auditQueue.length - criticalCount;
    return { lockedCount, totalBook, ownedLocked, avgUpside, criticalCount, warningCount };
  }, [customList, watchlist.length, ownedSet, auditQueue]);

  const filteredCustomList = useMemo(() => {
    const q = tableSearch.trim().toLowerCase();
    return customList.filter((item) => {
      const sym = item.symbol.toUpperCase();
      if (ledgerFilter === "owned" && !ownedSet.has(sym)) return false;
      if (ledgerFilter === "watchlist" && (!watchlistSet.has(sym) || ownedSet.has(sym))) return false;
      if (ledgerFilter === "flagged" && !flaggedSet.has(sym)) return false;
      if (ledgerFilter === "stale") {
        const age = daysAgo(item.updated_at);
        if (age == null || age < 30) return false;
      }
      if (q) {
        const hay = `${sym} ${item.name || ""} ${item.sector || ""} ${item.thesis_note || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [customList, ledgerFilter, tableSearch, ownedSet, watchlistSet, flaggedSet]);

  const handleResetCustom = async (symbol: string) => {
    setResettingSym(symbol);
    setError(null);
    try {
      await api.resetCustomPt(symbol);
      await loadLedger(true);
      await onPtPublished();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to reset Custom PT for ${symbol}`);
    } finally {
      setResettingSym(null);
    }
  };

  const handleSaveHurdles = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!playbook) return;
    const minUp = Number(hurdleUpside);
    const minR = Number(hurdleRr);
    if (!Number.isFinite(minUp) || !Number.isFinite(minR)) return;
    setSavingHurdles(true);
    try {
      const next = await api.saveInvestorPlaybook({
        ...playbook,
        min_upside_to_base_pct: minUp,
        min_asymmetry_rr: minR,
      });
      setPlaybook(next);
      setEditingHurdles(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save investor hurdles");
    } finally {
      setSavingHurdles(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Compact Header & Quick Jump to Single-Stock Valuation */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Target className="w-5 h-5 text-indigo-400 shrink-0" />
          <div>
            <h2 className="text-base font-bold text-slate-100 leading-tight">
              Target Lock Ledger &amp; Calibration
            </h2>
            <p className="text-xs text-slate-400">
              Book-wide view of locked Custom PTs &amp; calibration alerts — click any ticker to tune it on Stock Detail → Valuation
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {/* Quick Ticker Jump */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={jumpQuery}
              onFocus={() => setJumpOpen(true)}
              onBlur={() => window.setTimeout(() => setJumpOpen(false), 160)}
              onChange={(e) => {
                setJumpQuery(e.target.value);
                setJumpOpen(true);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && jumpQuery.trim()) {
                  e.preventDefault();
                  openTickerValuation(jumpQuery.trim());
                  setJumpOpen(false);
                }
              }}
              placeholder="Open ticker in Valuation..."
              className="w-52 pl-8 pr-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-indigo-500"
            />
            {jumpOpen && jumpMatches.length > 0 && (
              <div className="absolute right-0 mt-1 w-64 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl p-1 z-30 max-h-64 overflow-y-auto">
                {jumpMatches.map((w) => (
                  <button
                    key={w.symbol}
                    type="button"
                    onMouseDown={(e) => {
                      e.preventDefault();
                      openTickerValuation(w.symbol);
                      setJumpOpen(false);
                    }}
                    className="w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg hover:bg-slate-800 text-left transition"
                  >
                    <div className="min-w-0">
                      <span className="font-bold text-slate-100">{w.symbol}</span>
                      {w.name && (
                        <span className="ml-1.5 text-[11px] text-slate-400 truncate">
                          {w.name}
                        </span>
                      )}
                    </div>
                    <span className="text-[10.5px] text-indigo-300 font-semibold shrink-0">
                      Tune →
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {onOpenMacroHorizon && (
            <button
              type="button"
              onClick={onOpenMacroHorizon}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 font-semibold transition"
            >
              <Compass className="w-3.5 h-3.5 text-cyan-400" />
              {macroLabel ? `Macro: ${macroLabel}` : "Macro Horizon"}
              <ExternalLink className="w-3 h-3 text-slate-500" />
            </button>
          )}

          <button
            type="button"
            disabled={refreshing}
            onClick={() => void loadLedger(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/40 text-indigo-200 font-semibold disabled:opacity-50 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-200">
          {error}
        </div>
      )}

      {/* 4-Card KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-0.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
            <InfoTooltip term="pt_builder_coverage" showIcon>
              <span>Custom PT Coverage</span>
            </InfoTooltip>
          </div>
          <div className="text-xl font-bold tabular-nums text-slate-100">
            {kpis.lockedCount}
            <span className="text-sm font-medium text-slate-500"> / {kpis.totalBook}</span>
          </div>
          <div className="text-[11px] text-indigo-300 tabular-nums">
            {kpis.ownedLocked} owned position{kpis.ownedLocked === 1 ? "" : "s"} locked
          </div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-0.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
            <InfoTooltip term="detail_model_pt" showIcon>
              <span>Avg Implied Upside (Locked)</span>
            </InfoTooltip>
          </div>
          <div
            className={`text-xl font-bold tabular-nums ${
              kpis.avgUpside == null
                ? "text-slate-400"
                : kpis.avgUpside >= 0
                ? "text-emerald-400"
                : "text-rose-400"
            }`}
          >
            {kpis.avgUpside != null ? fmtPct(kpis.avgUpside / 100, true) : "—"}
          </div>
          <div className="text-[11px] text-slate-500">Across saved Custom PTs</div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-0.5">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
            <InfoTooltip
              title="Calibration Alerts"
              summary="Flags locked targets that have grown stale, sit far from current spot, or diverge sharply from updated fundamentals/filings."
              showIcon
            >
              <span>Calibration Alerts</span>
            </InfoTooltip>
          </div>
          <div className="text-xl font-bold tabular-nums text-amber-300">
            {auditQueue.length}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums">
            <span className="text-rose-300">{kpis.criticalCount} critical</span>
            {" · "}
            <span className="text-amber-300">{kpis.warningCount} warning</span>
          </div>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-1">
          <div className="flex items-center justify-between">
            <span className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
              <InfoTooltip term="hurdle_max_buy" showIcon>
                <span>Investor Hurdles</span>
              </InfoTooltip>
            </span>
            {playbook && (
              <button
                type="button"
                onClick={() => setEditingHurdles((v) => !v)}
                className="text-slate-400 hover:text-indigo-300 transition"
                title="Edit default upside & R:R hurdles"
              >
                <Settings2 className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
          {editingHurdles ? (
            <form onSubmit={(e) => void handleSaveHurdles(e)} className="flex items-center gap-1.5 text-xs">
              <input
                type="number"
                step="1"
                min="0"
                max="100"
                value={hurdleUpside}
                onChange={(e) => setHurdleUpside(e.target.value)}
                className="w-14 px-1.5 py-1 rounded bg-slate-950 border border-slate-700 tabular-nums text-slate-100"
                title="Min Upside %"
              />
              <span className="text-slate-500">%</span>
              <input
                type="number"
                step="0.05"
                min="0.5"
                max="10"
                value={hurdleRr}
                onChange={(e) => setHurdleRr(e.target.value)}
                className="w-14 px-1.5 py-1 rounded bg-slate-950 border border-slate-700 tabular-nums text-slate-100"
                title="Min R:R"
              />
              <button
                type="submit"
                disabled={savingHurdles}
                className="p-1 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/30"
                title="Save hurdles"
              >
                <Save className="w-3.5 h-3.5" />
              </button>
            </form>
          ) : (
            <>
              <div className="text-xl font-bold tabular-nums text-slate-100">
                +{playbook?.min_upside_to_base_pct ?? 18}%
                <span className="text-slate-500 text-sm font-medium mx-1.5">/</span>
                {(playbook?.min_asymmetry_rr ?? 1.75).toFixed(2)}x
              </div>
              <div className="text-[11px] text-slate-500">Min upside / Bear-Base R:R</div>
            </>
          )}
        </div>
      </div>

      {/* Calibration Queue */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-400" />
            <h3 className="text-sm font-semibold text-slate-100">
              Calibration Queue ({auditQueue.length})
            </h3>
          </div>
          <span className="text-[11px] text-slate-400">
            Tickers with stale overrides, wide Street divergence, or price trading below target
          </span>
        </div>

        {loading && auditQueue.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400 animate-pulse">
            Scanning book calibration queue...
          </div>
        ) : auditQueue.length === 0 ? (
          <div className="py-6 text-center text-xs text-emerald-300/90 border border-dashed border-emerald-500/25 rounded-lg flex items-center justify-center gap-2">
            <CheckCircle2 className="w-4 h-4" />
            All targets look fresh and calibrated.
          </div>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950/50">
            <table className="w-full text-xs">
              <thead className="bg-slate-950 text-[10px] uppercase tracking-wider text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 px-3 text-left">Ticker</th>
                  <th className="py-2 px-2.5 text-right">Price</th>
                  <th className="py-2 px-2.5 text-right">Model / Locked PT</th>
                  <th className="py-2 px-2.5 text-right">Street</th>
                  <th className="py-2 px-2.5 text-right">Age</th>
                  <th className="py-2 px-3 text-left">Flags &amp; Summary</th>
                  <th className="py-2 px-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {auditQueue.map((item) => (
                  <tr key={item.symbol} className="hover:bg-slate-900/60 transition">
                    <td className="py-2.5 px-3 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => openTickerValuation(item.symbol)}
                        className="text-left group"
                      >
                        <div className="flex items-center gap-1.5">
                          <span className="font-bold text-slate-100 group-hover:text-indigo-300">
                            {item.symbol}
                          </span>
                          {item.in_portfolio && (
                            <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[9.5px] font-bold">
                              OWNED
                            </span>
                          )}
                          {item.in_prebuy && !item.in_portfolio && (
                            <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-300 text-[9.5px] font-bold">
                              PRE-BUY
                            </span>
                          )}
                          {item.is_custom && (
                            <span className="px-1.5 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/35 text-indigo-300 text-[9.5px] font-bold">
                              LOCKED
                            </span>
                          )}
                        </div>
                        {item.name && (
                          <div className="text-[10.5px] text-slate-500 truncate max-w-[180px]">
                            {item.name}
                          </div>
                        )}
                      </button>
                    </td>
                    <td className="py-2.5 px-2.5 text-right tabular-nums text-slate-200">
                      {fmtPrice(item.price)}
                    </td>
                    <td className="py-2.5 px-2.5 text-right tabular-nums font-bold text-slate-100">
                      {fmtPrice(item.model_base_target)}
                    </td>
                    <td className="py-2.5 px-2.5 text-right tabular-nums text-slate-300">
                      {fmtPrice(item.street_target)}
                      {item.vs_street_pct != null && (
                        <div
                          className={`text-[10px] ${
                            item.vs_street_pct >= 0 ? "text-emerald-400" : "text-amber-300"
                          }`}
                        >
                          {fmtPct(item.vs_street_pct / 100, true)}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 px-2.5 text-right tabular-nums text-slate-400">
                      {item.days_since_update != null ? `${item.days_since_update}d` : "—"}
                    </td>
                    <td className="py-2.5 px-3 max-w-[300px]">
                      <div className="flex flex-wrap gap-1 mb-0.5">
                        {item.flags.map((f) => (
                          <span
                            key={f}
                            className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold uppercase ${
                              item.severity === "critical"
                                ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                : "bg-amber-500/15 border-amber-500/35 text-amber-300"
                            }`}
                          >
                            {formatFlagLabel(f)}
                          </span>
                        ))}
                      </div>
                      <div className="text-[11px] text-slate-400 line-clamp-1">{item.summary}</div>
                    </td>
                    <td className="py-2.5 px-3 text-right whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => openTickerValuation(item.symbol)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/40 text-indigo-200 font-semibold transition"
                      >
                        Tune <ArrowRight className="w-3 h-3" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Saved Custom PTs Ledger */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-slate-100">
              Saved Custom PTs ({filteredCustomList.length})
            </h3>
            <div className="inline-flex flex-wrap rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
              {(
                [
                  { id: "all", label: "All" },
                  { id: "owned", label: "Owned" },
                  { id: "watchlist", label: "Watchlist" },
                  { id: "flagged", label: "Flagged" },
                  { id: "stale", label: "Stale 30d+" },
                ] as const
              ).map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setLedgerFilter(f.id)}
                  className={`px-2.5 py-1 rounded-md font-semibold transition ${
                    ledgerFilter === f.id
                      ? "bg-indigo-500/25 text-indigo-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={tableSearch}
              onChange={(e) => setTableSearch(e.target.value)}
              placeholder="Filter ledger..."
              className="w-44 pl-8 pr-3 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-indigo-500"
            />
          </div>
        </div>

        {loading && customList.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400 animate-pulse">
            Loading saved Custom PTs...
          </div>
        ) : filteredCustomList.length === 0 ? (
          <div className="py-8 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-lg">
            {customList.length === 0
              ? "No locked Custom PTs yet. Open any ticker using the search bar above and click Lock PT on Stock Detail → Valuation."
              : "No saved Custom PTs match the current filter."}
          </div>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950/50">
            <table className="w-full text-xs">
              <thead className="bg-slate-950 text-[10px] uppercase tracking-wider text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 px-3 text-left">Ticker</th>
                  <th className="py-2 px-2.5 text-right">Price</th>
                  <th className="py-2 px-2.5 text-right">Bear / Base / Bull</th>
                  <th className="py-2 px-2.5 text-right">Upside</th>
                  <th className="py-2 px-2.5 text-right">R:R</th>
                  <th className="py-2 px-2.5 text-right">MoS / Cut</th>
                  <th className="py-2 px-3 text-left">Thesis Note</th>
                  <th className="py-2 px-2.5 text-right">Updated</th>
                  <th className="py-2 px-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {filteredCustomList.map((item) => {
                  const sym = item.symbol.toUpperCase();
                  const isOwned = ownedSet.has(sym);
                  const isFlagged = flaggedSet.has(sym);
                  const age = daysAgo(item.updated_at);
                  return (
                    <tr key={item.symbol} className="hover:bg-slate-900/60 transition">
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => openTickerValuation(sym)}
                          className="text-left group"
                        >
                          <div className="flex items-center gap-1.5">
                            <span className="font-bold text-slate-100 group-hover:text-indigo-300">
                              {sym}
                            </span>
                            {isOwned && (
                              <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[9.5px] font-bold">
                                OWNED
                              </span>
                            )}
                            {isFlagged && (
                              <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-300 text-[9.5px] font-bold">
                                CHECK
                              </span>
                            )}
                          </div>
                          {item.name && (
                            <div className="text-[10.5px] text-slate-500 truncate max-w-[165px]">
                              {item.name}
                            </div>
                          )}
                        </button>
                      </td>
                      <td className="py-2.5 px-2.5 text-right tabular-nums text-slate-200">
                        {fmtPrice(item.price)}
                      </td>
                      <td className="py-2.5 px-2.5 text-right tabular-nums whitespace-nowrap">
                        <span className="text-rose-300">{fmtPrice(item.bear_pt)}</span>
                        <span className="text-slate-600 mx-1">/</span>
                        <span className="font-bold text-slate-100">{fmtPrice(item.final_base_pt)}</span>
                        <span className="text-slate-600 mx-1">/</span>
                        <span className="text-sky-300">{fmtPrice(item.bull_pt)}</span>
                      </td>
                      <td
                        className={`py-2.5 px-2.5 text-right tabular-nums font-semibold ${
                          item.upside_pct == null
                            ? "text-slate-400"
                            : item.upside_pct >= 0
                            ? "text-emerald-400"
                            : "text-rose-400"
                        }`}
                      >
                        {item.upside_pct != null ? fmtPct(item.upside_pct / 100, true) : "—"}
                      </td>
                      <td className="py-2.5 px-2.5 text-right tabular-nums text-slate-200">
                        {item.asymmetry_rr != null ? `${item.asymmetry_rr.toFixed(2)}x` : "—"}
                      </td>
                      <td className="py-2.5 px-2.5 text-right tabular-nums text-slate-400 whitespace-nowrap">
                        -{item.mos_discount_pct.toFixed(0)}% / -{item.cyclical_haircut_pct.toFixed(0)}%
                      </td>
                      <td className="py-2.5 px-3 text-[11px] text-slate-400 max-w-[220px] truncate">
                        {item.thesis_note || item.haircut_note || "—"}
                      </td>
                      <td className="py-2.5 px-2.5 text-right tabular-nums text-slate-400 whitespace-nowrap">
                        {age != null ? `${age}d ago` : new Date(item.updated_at).toLocaleDateString()}
                      </td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => openTickerValuation(sym)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/40 text-indigo-200 font-semibold transition"
                          >
                            Tune <ArrowRight className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            disabled={resettingSym === sym}
                            onClick={() => void handleResetCustom(sym)}
                            className="p-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/15 border border-slate-700 hover:border-rose-500/40 text-slate-400 hover:text-rose-200 disabled:opacity-50 transition"
                            title="Reset to Auto Model"
                          >
                            <RotateCcw className={`w-3.5 h-3.5 ${resettingSym === sym ? "animate-spin" : ""}`} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
