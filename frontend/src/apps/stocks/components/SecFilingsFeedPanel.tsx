import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Clock,
  Cloud,
  Cpu,
  ExternalLink,
  FileText,
  GitCompareArrows,
  Loader2,
  Play,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { coreApi } from "../../../core/api";
import type { BackgroundJobRuntimeStatus } from "../../../core/types";
import { api } from "../api";
import { PreBuyPillButton } from "./PreBuyPillButton";
import type {
  FilingBriefResponse,
  PreBuyItem,
  PreBuyStage,
  SecFilingDiffResponse,
  SecQuarterlyFilingFeedItem,
  SecQuarterlyFilingsFeedResponse,
} from "../types";

interface Props {
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSelectStock: (symbol: string) => void;
}

type FormFilter = "ALL" | "10-Q" | "10-K";
type SortKey = "date" | "symbol" | "form";
type DrawerTab = "summary" | "diff";

function toneBadge(tone?: string | null): string {
  switch (tone) {
    case "Bullish":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Cautious":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    default:
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  }
}

function driftBadge(drift?: string | null): string {
  switch (drift) {
    case "Improving":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Escalating":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    default:
      return "bg-slate-800 border-slate-700 text-slate-300";
  }
}

function formatRefreshTimestamp(iso?: string | null): string {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "";
  const formatted = new Date(ms).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
  const diffMin = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (diffMin < 1) return `${formatted} (just now)`;
  if (diffMin < 60) return `${formatted} (${diffMin}m ago)`;
  const diffHrs = Math.floor(diffMin / 60);
  if (diffHrs < 24) return `${formatted} (${diffHrs}h ago)`;
  return `${formatted} (${Math.floor(diffHrs / 24)}d ago)`;
}

export const SecFilingsFeedPanel: React.FC<Props> = ({
  ownedSymbols,
  prebuyMap,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
}) => {
  const [feed, setFeed] = useState<SecQuarterlyFilingsFeedResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [localOnly, setLocalOnly] = useState(false);
  const [filingsJob, setFilingsJob] = useState<BackgroundJobRuntimeStatus | null>(null);
  const [localLlmEnabled, setLocalLlmEnabled] = useState(false);
  const [sweepBusy, setSweepBusy] = useState(false);
  const [sweepNotice, setSweepNotice] = useState<string | null>(null);

  const [formFilter, setFormFilter] = useState<FormFilter>("ALL");
  const [onlyPortfolio, setOnlyPortfolio] = useState(false);
  const [onlyPrebuy, setOnlyPrebuy] = useState(false);
  const [onlyWatchlist, setOnlyWatchlist] = useState(false);
  const [search, setSearch] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("date");
  const [sortAsc, setSortAsc] = useState(false);

  const [activeRowKey, setActiveRowKey] = useState<string | null>(null);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("summary");
  const [briefCache, setBriefCache] = useState<Record<string, FilingBriefResponse>>({});
  const [diffCache, setDiffCache] = useState<Record<string, SecFilingDiffResponse>>({});
  const [drawerBusyKey, setDrawerBusyKey] = useState<string | null>(null);
  const [drawerError, setDrawerError] = useState<string | null>(null);

  const reqIdRef = useRef(0);

  const loadFeed = async (force = false) => {
    const reqId = ++reqIdRef.current;
    if (force) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await api.getQuarterlyFilingsFeed(force);
      if (reqIdRef.current !== reqId) return;
      setFeed(res);
    } catch (err) {
      if (reqIdRef.current !== reqId) return;
      setError(err instanceof Error ? err.message : "Failed to load 10-Q / 10-K feed");
    } finally {
      if (reqIdRef.current === reqId) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  };

  const loadJobStatus = async () => {
    try {
      const snap = await coreApi.getSystemJobs();
      setLocalLlmEnabled(Boolean(snap.local_llm_enabled));
      const found = (snap.jobs || []).find((j) => j.id === "stocks_local_filings") ?? null;
      setFilingsJob(found);
    } catch {
      // Ignore job telemetry errors
    }
  };

  useEffect(() => {
    void loadFeed(false);
    void loadJobStatus();
  }, []);

  const handleRunLocalSweep = async () => {
    setSweepBusy(true);
    setSweepNotice(null);
    setError(null);
    try {
      const res = await coreApi.runSystemJob("stocks_local_filings");
      setFilingsJob(res.job);
      setSweepNotice(res.job.last_summary || res.message);
      await loadFeed(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Local 10-Q/10-K sweep failed");
    } finally {
      setSweepBusy(false);
      void loadJobStatus();
    }
  };

  const filtered = useMemo(() => {
    const list = feed?.filings ?? [];
    const q = search.trim().toLowerCase();
    const out = list.filter((item) => {
      const owned = item.is_owned || Boolean(ownedSymbols?.has(item.symbol));
      const inPrebuy = item.in_prebuy || Boolean(prebuyMap?.[item.symbol]);
      if (formFilter !== "ALL" && item.form_group !== formFilter) return false;
      if (onlyPortfolio && !owned) return false;
      if (onlyPrebuy && !inPrebuy) return false;
      if (onlyWatchlist && !item.in_watchlist) return false;
      if (!q) return true;
      return (
        item.symbol.toLowerCase().includes(q) ||
        item.company_name.toLowerCase().includes(q) ||
        item.form.toLowerCase().includes(q) ||
        (item.summary_headline || "").toLowerCase().includes(q)
      );
    });

    return [...out].sort((a, b) => {
      if (sortKey === "symbol") {
        return sortAsc ? a.symbol.localeCompare(b.symbol) : b.symbol.localeCompare(a.symbol);
      }
      if (sortKey === "form") {
        return sortAsc ? a.form.localeCompare(b.form) : b.form.localeCompare(a.form);
      }
      const da = a.filing_date || a.filed_at || "";
      const db = b.filing_date || b.filed_at || "";
      return sortAsc ? da.localeCompare(db) : db.localeCompare(da);
    });
  }, [
    feed?.filings,
    ownedSymbols,
    prebuyMap,
    formFilter,
    onlyPortfolio,
    onlyPrebuy,
    onlyWatchlist,
    search,
    sortKey,
    sortAsc,
  ]);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) setSortAsc((v) => !v);
    else {
      setSortKey(key);
      setSortAsc(key === "symbol");
    }
  };

  const renderSortIcon = (key: SortKey) => {
    if (sortKey !== key) return <ArrowUpDown className="w-3 h-3 text-slate-600" />;
    return sortAsc ? (
      <ArrowUp className="w-3 h-3 text-cyan-400" />
    ) : (
      <ArrowDown className="w-3 h-3 text-cyan-400" />
    );
  };

  const rowKeyOf = (item: SecQuarterlyFilingFeedItem) =>
    `${item.symbol}:${item.accession_number}`;
  const diffKeyOf = (item: SecQuarterlyFilingFeedItem) =>
    `${item.symbol}:${item.form_group === "10-K" ? "10-K" : "10-Q"}`;

  const runSummary = async (item: SecQuarterlyFilingFeedItem, forceRefresh = false) => {
    const rKey = rowKeyOf(item);
    const busyId = `sum:${rKey}`;
    setDrawerBusyKey(busyId);
    setDrawerError(null);
    try {
      const res = await api.summarizeSecFiling(item.symbol, {
        accession_number: item.accession_number,
        form: item.form_group || item.form,
        primary_document: item.primary_document || "",
        filing_url: item.filing_url,
        filing_date: item.filing_date,
        force_refresh: forceRefresh,
        local_only: localOnly,
      });
      setBriefCache((prev) => ({ ...prev, [rKey]: res }));
      setFeed((prev) =>
        prev
          ? {
              ...prev,
              filings: prev.filings.map((f) =>
                rowKeyOf(f) === rKey
                  ? {
                      ...f,
                      has_summary: true,
                      summary_tone: res.tone,
                      summary_headline: res.headline,
                    }
                  : f
              ),
            }
          : prev
      );
    } catch (err) {
      setDrawerError(err instanceof Error ? err.message : "Failed to summarize filing");
    } finally {
      setDrawerBusyKey(null);
    }
  };

  const runDiff = async (item: SecQuarterlyFilingFeedItem, forceRefresh = false) => {
    const formTarget: "10-Q" | "10-K" = item.form_group === "10-K" ? "10-K" : "10-Q";
    const dKey = diffKeyOf(item);
    const busyId = `diff:${dKey}`;
    setDrawerBusyKey(busyId);
    setDrawerError(null);
    try {
      const res = await api.diffSecFilings(item.symbol, {
        form: formTarget,
        force_refresh: forceRefresh,
        local_only: localOnly,
      });
      setDiffCache((prev) => ({ ...prev, [dKey]: res }));
      setFeed((prev) =>
        prev
          ? {
              ...prev,
              filings: prev.filings.map((f) =>
                diffKeyOf(f) === dKey
                  ? { ...f, has_diff: true, risk_drift: res.risk_drift }
                  : f
              ),
            }
          : prev
      );
    } catch (err) {
      setDrawerError(err instanceof Error ? err.message : "Failed to compare YoY filings");
    } finally {
      setDrawerBusyKey(null);
    }
  };

  const handleOpenTool = (item: SecQuarterlyFilingFeedItem, mode: DrawerTab) => {
    const rKey = rowKeyOf(item);
    if (activeRowKey === rKey && drawerTab === mode) {
      setActiveRowKey(null);
      setDrawerError(null);
      return;
    }
    setActiveRowKey(rKey);
    setDrawerTab(mode);
    setDrawerError(null);
    if (mode === "summary" && !briefCache[rKey]) {
      void runSummary(item, false);
    } else if (mode === "diff" && !diffCache[diffKeyOf(item)]) {
      void runDiff(item, false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Slim KPI Strip + Refresh */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-4 text-xs">
          <div className="flex items-center gap-1.5">
            <FileText className="w-4 h-4 text-cyan-400" />
            <span className="font-bold text-slate-100">SEC 10-Q &amp; 10-K Filings</span>
          </div>
          {feed && (
            <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400 tabular-nums">
              <span>
                Total <strong className="text-slate-200">{feed.total_filings}</strong>
              </span>
              <span>
                10-Q <strong className="text-cyan-300">{feed.count_10q}</strong>
              </span>
              <span>
                10-K <strong className="text-violet-300">{feed.count_10k}</strong>
              </span>
              <span>
                Portfolio <strong className="text-emerald-300">{feed.portfolio_matches}</strong>
              </span>
              <span>
                Pre-Buy <strong className="text-amber-300">{feed.prebuy_matches}</strong>
              </span>
              <span>
                AI Analyzed <strong className="text-cyan-200">{feed.analyzed_count}</strong>
              </span>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {feed?.updated_at && (
            <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
              <Clock className="w-3 h-3 text-slate-500" />
              {formatRefreshTimestamp(feed.updated_at)}
            </span>
          )}
          {filingsJob && (
            <span
              title={
                filingsJob.last_summary ||
                (filingsJob.enabled
                  ? `Scheduled every ${Math.round((filingsJob.effective_interval_sec || 1800) / 60)}m`
                  : "Enable Alpha Local 10-Q/10-K Analyzer in System Settings → Background Jobs")
              }
              className={`px-2 py-1 rounded-lg border text-[11px] font-semibold ${
                filingsJob.running || sweepBusy
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                  : filingsJob.can_run && filingsJob.enabled
                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                  : "bg-slate-900 border-slate-700/80 text-slate-400"
              }`}
            >
              {filingsJob.running || sweepBusy
                ? "Auto Local: Running..."
                : filingsJob.can_run && filingsJob.enabled
                ? `Auto Local: ${Math.max(1, Math.round((filingsJob.effective_interval_sec || 1800) / 60))}m`
                : `Auto Local: ${filingsJob.state_label || "Paused"}`}
            </span>
          )}
          <button
            type="button"
            onClick={() => void handleRunLocalSweep()}
            disabled={sweepBusy || refreshing || !localLlmEnabled}
            title={
              localLlmEnabled
                ? "Run local Gemma 4 sweep on top 4 un-summarized 10-Q/10-K filings now"
                : "Enable Local LLM Runtime in System Settings first"
            }
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-300 text-[11px] font-semibold disabled:opacity-45 transition"
          >
            {sweepBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Play className="w-3 h-3" />}
            {sweepBusy ? "Sweeping..." : "Run Local Sweep"}
          </button>
          <button
            type="button"
            onClick={() => setLocalOnly((v) => !v)}
            title={
              localOnly
                ? "Manual Summary/Diff clicks use Local Gemma 4 GPU — click to switch to Gemini Cloud"
                : "Manual Summary/Diff clicks use Gemini Cloud — click to use Local Gemma 4 GPU"
            }
            className={`inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border text-[11px] font-medium transition ${
              localOnly
                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                : "bg-slate-900 border-slate-700/80 text-slate-300 hover:bg-slate-800"
            }`}
          >
            {localOnly ? <Cpu className="w-3 h-3" /> : <Cloud className="w-3 h-3 text-cyan-400" />}
            <span>{localOnly ? "Local" : "Cloud"}</span>
          </button>
          <button
            type="button"
            onClick={() => void loadFeed(true)}
            disabled={refreshing || sweepBusy}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-300 text-xs font-semibold disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
            {refreshing ? "Refreshing..." : "Refresh SEC"}
          </button>
        </div>
      </div>

      {sweepNotice && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between gap-2">
          <span>Local Sweep: {sweepNotice}</span>
          <button type="button" onClick={() => setSweepNotice(null)} className="text-emerald-300 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 bg-[#0d1424] border border-slate-800 p-0.5 rounded-lg text-xs">
            {(["ALL", "10-Q", "10-K"] as FormFilter[]).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setFormFilter(f)}
                className={`px-2.5 py-1 rounded font-semibold transition ${
                  formFilter === f
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                {f === "ALL" ? "All Forms" : f}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setOnlyPortfolio((v) => !v)}
            className={`px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
              onlyPortfolio
                ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-200"
                : "bg-[#0d1424] border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            Portfolio
          </button>
          <button
            type="button"
            onClick={() => setOnlyPrebuy((v) => !v)}
            className={`px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
              onlyPrebuy
                ? "bg-amber-500/20 border-amber-500/40 text-amber-200"
                : "bg-[#0d1424] border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            Pre-Buy
          </button>
          <button
            type="button"
            onClick={() => setOnlyWatchlist((v) => !v)}
            className={`px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
              onlyWatchlist
                ? "bg-cyan-500/20 border-cyan-500/40 text-cyan-200"
                : "bg-[#0d1424] border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            Watchlist
          </button>
        </div>

        <div className="relative w-full sm:w-64">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter ticker, company, headline..."
            className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-[#0d1424] border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-500/50"
          />
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading && !feed ? (
        <div className="py-12 text-center text-xs text-slate-400 inline-flex items-center justify-center gap-2 w-full">
          <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
          Loading Portfolio, Pre-Buy &amp; live SEC EDGAR 10-Q / 10-K filings...
        </div>
      ) : filtered.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
          No 10-Q / 10-K filings match your current filters. Try clearing filters or clicking Refresh SEC.
        </div>
      ) : (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-800 bg-slate-950/50 text-[10px] uppercase tracking-wider text-slate-400">
                  <th className="py-2.5 px-3">
                    <button
                      type="button"
                      onClick={() => toggleSort("symbol")}
                      className="inline-flex items-center gap-1 hover:text-slate-200"
                    >
                      Company {renderSortIcon("symbol")}
                    </button>
                  </th>
                  <th className="py-2.5 px-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort("form")}
                      className="inline-flex items-center gap-1 hover:text-slate-200"
                    >
                      Form {renderSortIcon("form")}
                    </button>
                  </th>
                  <th className="py-2.5 px-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort("date")}
                      className="inline-flex items-center gap-1 hover:text-slate-200"
                    >
                      Filed / Period {renderSortIcon("date")}
                    </button>
                  </th>
                  <th className="py-2.5 px-2.5">AI Status</th>
                  <th className="py-2.5 px-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filtered.map((item) => {
                  const rKey = rowKeyOf(item);
                  const dKey = diffKeyOf(item);
                  const isOpen = activeRowKey === rKey;
                  const owned = item.is_owned || Boolean(ownedSymbols?.has(item.symbol));
                  const inPrebuy = item.in_prebuy || Boolean(prebuyMap?.[item.symbol]);
                  const brief = briefCache[rKey];
                  const diff = diffCache[dKey];
                  const rowTone = brief?.tone || item.summary_tone;
                  const rowHeadline = brief?.headline || item.summary_headline;
                  const rowDrift = diff?.risk_drift || item.risk_drift;
                  const isSumBusy = drawerBusyKey === `sum:${rKey}`;
                  const isDiffBusy = drawerBusyKey === `diff:${dKey}`;

                  return (
                    <React.Fragment key={rKey}>
                      <tr className="hover:bg-slate-900/50 transition">
                        <td className="py-2.5 px-3 min-w-[200px]">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => onSelectStock(item.symbol)}
                              className="font-bold text-cyan-300 hover:text-cyan-200"
                            >
                              {item.symbol}
                            </button>
                            {owned && (
                              <span className="px-1.5 py-0.2 rounded bg-emerald-500/15 border border-emerald-500/40 text-[9px] font-bold text-emerald-300">
                                OWNED
                              </span>
                            )}
                            {inPrebuy && (
                              <span className="px-1.5 py-0.2 rounded bg-amber-500/15 border border-amber-500/40 text-[9px] font-bold text-amber-300">
                                PRE-BUY
                              </span>
                            )}
                            {!owned && !inPrebuy && item.in_watchlist && (
                              <span className="px-1.5 py-0.2 rounded bg-cyan-500/10 border border-cyan-500/30 text-[9px] font-bold text-cyan-300">
                                WATCH
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-slate-400 truncate max-w-[260px]">
                            {item.company_name}
                          </div>
                        </td>

                        <td className="py-2.5 px-2.5 whitespace-nowrap">
                          <span
                            className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                              item.form_group === "10-K"
                                ? "bg-violet-500/15 border-violet-500/40 text-violet-300"
                                : "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                            }`}
                          >
                            {item.form}
                          </span>
                        </td>

                        <td className="py-2.5 px-2.5 whitespace-nowrap tabular-nums">
                          <div className="font-medium text-slate-200">{item.filing_date || "—"}</div>
                          <div className="text-[10px] text-slate-500">
                            {item.report_date ? `Period ${item.report_date}` : item.source === "edgar" ? "EDGAR Live" : "Book"}
                          </div>
                        </td>

                        <td className="py-2.5 px-2.5 max-w-[300px]">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {rowTone && (
                              <span
                                className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${toneBadge(
                                  rowTone
                                )}`}
                              >
                                {rowTone}
                              </span>
                            )}
                            {rowDrift && (
                              <span
                                className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${driftBadge(
                                  rowDrift
                                )}`}
                              >
                                Drift: {rowDrift}
                              </span>
                            )}
                            {!rowTone && !rowDrift && (
                              <span className="text-[11px] text-slate-500 truncate max-w-[220px]">
                                {item.description || "Ready for AI read"}
                              </span>
                            )}
                          </div>
                          {rowHeadline && (
                            <div className="text-[11px] text-slate-300 truncate mt-0.5" title={rowHeadline}>
                              {rowHeadline}
                            </div>
                          )}
                        </td>

                        <td className="py-2.5 px-3 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => handleOpenTool(item, "summary")}
                              className={`inline-flex items-center gap-1 px-2 py-1 rounded border text-[11px] font-semibold transition ${
                                isOpen && drawerTab === "summary"
                                  ? "bg-cyan-500/25 border-cyan-400 text-cyan-200"
                                  : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-cyan-300"
                              }`}
                            >
                              {isSumBusy ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <Sparkles className="w-3 h-3" />
                              )}
                              Summary
                            </button>
                            <button
                              type="button"
                              onClick={() => handleOpenTool(item, "diff")}
                              className={`inline-flex items-center gap-1 px-2 py-1 rounded border text-[11px] font-semibold transition ${
                                isOpen && drawerTab === "diff"
                                  ? "bg-violet-500/25 border-violet-400 text-violet-200"
                                  : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-violet-300"
                              }`}
                            >
                              {isDiffBusy ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <GitCompareArrows className="w-3 h-3" />
                              )}
                              Risk Diff
                            </button>
                            {onStagePreBuy && onRemovePreBuy && !owned && (
                              <PreBuyPillButton
                                compact
                                symbol={item.symbol}
                                item={prebuyMap?.[item.symbol]}
                                onStage={onStagePreBuy}
                                onRemove={onRemovePreBuy}
                              />
                            )}
                            <a
                              href={item.filing_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              title="Open filing on SEC EDGAR"
                              className="p-1.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 hover:text-cyan-300"
                            >
                              <ExternalLink className="w-3 h-3" />
                            </a>
                          </div>
                        </td>
                      </tr>

                      {isOpen && (
                        <tr className="bg-slate-950/70">
                          <td colSpan={5} className="p-4 border-t border-cyan-500/25">
                            <div className="space-y-3">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => handleOpenTool(item, "summary")}
                                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-semibold border ${
                                      drawerTab === "summary"
                                        ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                                    }`}
                                  >
                                    <Sparkles className="w-3 h-3" />
                                    AI Summary
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleOpenTool(item, "diff")}
                                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-semibold border ${
                                      drawerTab === "diff"
                                        ? "bg-violet-500/20 border-violet-500/45 text-violet-200"
                                        : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                                    }`}
                                  >
                                    <GitCompareArrows className="w-3 h-3" />
                                    YoY Risk &amp; MD&amp;A Diff
                                  </button>
                                </div>

                                <div className="flex items-center gap-2">
                                  <button
                                    type="button"
                                    disabled={isSumBusy || isDiffBusy}
                                    onClick={() =>
                                      drawerTab === "summary"
                                        ? void runSummary(item, true)
                                        : void runDiff(item, true)
                                    }
                                    className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300 disabled:opacity-50"
                                  >
                                    <RefreshCw
                                      className={`w-3 h-3 ${
                                        isSumBusy || isDiffBusy ? "animate-spin" : ""
                                      }`}
                                    />
                                    Re-run
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => setActiveRowKey(null)}
                                    className="p-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-400 hover:text-slate-200"
                                  >
                                    <X className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              </div>

                              {drawerError && (
                                <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
                                  {drawerError}
                                </div>
                              )}

                              {drawerTab === "summary" ? (
                                isSumBusy && !brief ? (
                                  <div className="py-6 text-xs text-slate-400 flex items-center gap-2">
                                    <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
                                    Downloading &amp; summarizing {item.symbol} {item.form} from SEC EDGAR...
                                  </div>
                                ) : brief ? (
                                  <div className="space-y-3">
                                    <div className="flex flex-wrap items-center gap-2">
                                      <span
                                        className={`px-2 py-0.5 rounded border text-[10px] font-bold ${toneBadge(
                                          brief.tone
                                        )}`}
                                      >
                                        {brief.tone}
                                      </span>
                                      <span className="text-sm font-bold text-slate-100">
                                        {brief.headline}
                                      </span>
                                    </div>
                                    <p className="text-xs text-slate-300 leading-relaxed">
                                      {brief.executive_summary}
                                    </p>
                                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2.5">
                                      {brief.key_metrics.length > 0 && (
                                        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
                                          <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-400">
                                            Key Metrics
                                          </div>
                                          <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                            {brief.key_metrics.map((m, i) => (
                                              <li key={i}>{m}</li>
                                            ))}
                                          </ul>
                                        </div>
                                      )}
                                      {brief.guidance_updates.length > 0 && (
                                        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
                                          <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-400">
                                            Guidance Updates
                                          </div>
                                          <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                            {brief.guidance_updates.map((g, i) => (
                                              <li key={i}>{g}</li>
                                            ))}
                                          </ul>
                                        </div>
                                      )}
                                      {brief.segment_highlights.length > 0 && (
                                        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
                                          <div className="text-[10px] font-bold uppercase tracking-wider text-amber-400">
                                            Segment Highlights
                                          </div>
                                          <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                            {brief.segment_highlights.map((s, i) => (
                                              <li key={i}>{s}</li>
                                            ))}
                                          </ul>
                                        </div>
                                      )}
                                      {brief.risk_flags.length > 0 && (
                                        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
                                          <div className="text-[10px] font-bold uppercase tracking-wider text-rose-400">
                                            Risk Flags
                                          </div>
                                          <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                            {brief.risk_flags.map((r, i) => (
                                              <li key={i}>{r}</li>
                                            ))}
                                          </ul>
                                        </div>
                                      )}
                                    </div>
                                  </div>
                                ) : null
                              ) : isDiffBusy && !diff ? (
                                <div className="py-6 text-xs text-slate-400 flex items-center gap-2">
                                  <Loader2 className="w-4 h-4 animate-spin text-violet-400" />
                                  Comparing {item.symbol}&apos;s latest {item.form_group} against prior year...
                                </div>
                              ) : diff ? (
                                <div className="space-y-3">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span
                                      className={`px-2 py-0.5 rounded border text-[10px] font-bold ${driftBadge(
                                        diff.risk_drift
                                      )}`}
                                    >
                                      Risk Drift: {diff.risk_drift}
                                    </span>
                                    <span className="text-sm font-bold text-slate-100">
                                      {diff.headline}
                                    </span>
                                    <span className="text-[11px] text-slate-500">
                                      ({diff.prior_filing_date} vs {diff.current_filing_date})
                                    </span>
                                  </div>
                                  <p className="text-xs text-slate-300 leading-relaxed">
                                    {diff.executive_summary}
                                  </p>
                                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                                    {diff.demand_and_backlog_shifts.length > 0 && (
                                      <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
                                        <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-400">
                                          Demand &amp; Backlog Shifts
                                        </div>
                                        <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                          {diff.demand_and_backlog_shifts.map((x, i) => (
                                            <li key={i}>{x}</li>
                                          ))}
                                        </ul>
                                      </div>
                                    )}
                                    {diff.margin_and_pricing_shifts.length > 0 && (
                                      <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
                                        <div className="text-[10px] font-bold uppercase tracking-wider text-amber-400">
                                          Margin &amp; Pricing Shifts
                                        </div>
                                        <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                          {diff.margin_and_pricing_shifts.map((x, i) => (
                                            <li key={i}>{x}</li>
                                          ))}
                                        </ul>
                                      </div>
                                    )}
                                    {diff.customer_concentration_changes.length > 0 && (
                                      <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
                                        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-300">
                                          Customer Concentration
                                        </div>
                                        <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                          {diff.customer_concentration_changes.map((x, i) => (
                                            <li key={i}>{x}</li>
                                          ))}
                                        </ul>
                                      </div>
                                    )}
                                    {diff.new_risk_factors.length > 0 && (
                                      <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
                                        <div className="text-[10px] font-bold uppercase tracking-wider text-rose-400">
                                          New / Sharpened Risks
                                        </div>
                                        <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                          {diff.new_risk_factors.map((x, i) => (
                                            <li key={i}>{x}</li>
                                          ))}
                                        </ul>
                                      </div>
                                    )}
                                    {diff.removed_or_eased_risks.length > 0 && (
                                      <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
                                        <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-400">
                                          Eased / Removed Risks
                                        </div>
                                        <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                          {diff.removed_or_eased_risks.map((x, i) => (
                                            <li key={i}>{x}</li>
                                          ))}
                                        </ul>
                                      </div>
                                    )}
                                  </div>
                                </div>
                              ) : null}
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
