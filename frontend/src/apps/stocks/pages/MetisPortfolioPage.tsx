import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  Bookmark,
  Calendar,
  ChevronDown,
  ChevronRight,
  Clock,
  Lock,
  Play,
  RefreshCw,
  RotateCcw,
  Scale,
  Send,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Trophy,
  Wrench,
} from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { api } from "../api";
import { InfoTooltip } from "../components/InfoTooltip";
import type {
  MetisPortfolioPosition,
  MetisPortfolioWorkspaceResponse,
} from "../types";
import { fmtPct, fmtPrice } from "../utils/format";

type WorkspaceTab = "active" | "journal" | "ledger";

interface Props {
  onSelectStock: (symbol: string) => void;
  onStagePreBuy?: (symbol: string) => void;
  onNavigateHash?: (hash: string) => void;
  refreshVersion?: number;
}

function fmtUsd(val?: number | null, digits = 0): string {
  if (val == null || Number.isNaN(val)) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(val);
}

function fmtSignedUsd(val?: number | null, digits = 0): string {
  if (val == null || Number.isNaN(val)) return "—";
  const sign = val > 0 ? "+" : "";
  return `${sign}${fmtUsd(val, digits)}`;
}

function fmtSignedPct(val?: number | null): string {
  if (val == null || Number.isNaN(val)) return "—";
  return fmtPct(val, true);
}

function exitReasonMeta(reason?: string | null): { label: string; cls: string } {
  switch ((reason || "").toLowerCase()) {
    case "take_profit":
      return { label: "TP Hit", cls: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35" };
    case "trailing_stop":
      return { label: "Trail Stop", cls: "bg-cyan-500/15 text-cyan-300 border-cyan-500/35" };
    case "stop_loss":
      return { label: "SL Hit", cls: "bg-rose-500/15 text-rose-300 border-rose-500/35" };
    case "pm_rotate":
      return { label: "Rotated", cls: "bg-amber-500/15 text-amber-300 border-amber-500/35" };
    case "pm_trim_close":
      return { label: "Trimmed", cls: "bg-indigo-500/15 text-indigo-300 border-indigo-500/35" };
    case "season_reset":
      return { label: "Season End", cls: "bg-slate-700/60 text-slate-300 border-slate-600" };
    default:
      return { label: reason || "Closed", cls: "bg-slate-800 text-slate-300 border-slate-700" };
  }
}

function nextRunLabel(iso?: string): string {
  if (!iso) return "6:00 PM ET";
  try {
    const dt = new Date(iso);
    return dt.toLocaleString("en-US", {
      weekday: "short",
      hour: "numeric",
      minute: "2-digit",
      timeZone: "America/New_York",
    }) + " ET";
  } catch {
    return "6:00 PM ET";
  }
}

export const MetisPortfolioPage: React.FC<Props> = ({
  onSelectStock,
  onStagePreBuy,
  onNavigateHash,
  refreshVersion = 0,
}) => {
  const [data, setData] = useState<MetisPortfolioWorkspaceResponse | null>(null);
  const [selectedSeasonId, setSelectedSeasonId] = useState<number | undefined>(undefined);
  const [tab, setTab] = useState<WorkspaceTab>("active");
  const [sideFilter, setSideFilter] = useState<"all" | "long" | "short">("all");
  const [ledgerMode, setLedgerMode] = useState<"closed" | "events">("closed");
  const [expandedPosId, setExpandedPosId] = useState<number | null>(null);
  const [expandedClosedId, setExpandedClosedId] = useState<number | null>(null);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [savingSettings, setSavingSettings] = useState(false);
  const [toast, setToast] = useState<{ tone: "ok" | "err"; msg: string } | null>(null);
  const toolsRef = useRef<HTMLDivElement>(null);

  const showToast = useCallback((tone: "ok" | "err", msg: string) => {
    setToast({ tone, msg });
    setTimeout(() => setToast((cur) => (cur?.msg === msg ? null : cur)), 5000);
  }, []);

  const loadWorkspace = useCallback(async (sid?: number) => {
    try {
      const ws = await api.getMetisPortfolio(sid);
      setData(ws);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Failed to load Metis Portfolio");
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    loadWorkspace(selectedSeasonId);
  }, [loadWorkspace, selectedSeasonId, refreshVersion]);

  useEffect(() => {
    if (!toolsOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (toolsRef.current && !toolsRef.current.contains(e.target as Node)) {
        setToolsOpen(false);
        setConfirmReset(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [toolsOpen]);

  const filteredPositions = useMemo(() => {
    const list = data?.open_positions ?? [];
    if (sideFilter === "all") return list;
    return list.filter((p) => p.side === sideFilter);
  }, [data?.open_positions, sideFilter]);

  const latestSession = useMemo(() => (data?.sessions ?? [])[0] ?? null, [data?.sessions]);

  const handleRunSession = useCallback(async (force = false) => {
    setRunning(true);
    setToolsOpen(false);
    try {
      const res = await api.runMetisPortfolioSession(force);
      setData(res.workspace);
      if (res.status === "skipped_already_ran") {
        showToast("ok", `Already ran for ${res.trade_date}. Use Tools → Force Re-Run to refresh.`);
      } else {
        const modeLabel = res.engine_mode === "cloud_llm" ? "Cloud LLM PM" : "Quant PM fallback";
        showToast("ok", `${res.summary || "Session complete"} (${modeLabel})`);
      }
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Failed to run 6 PM session");
    } finally {
      setRunning(false);
    }
  }, [showToast]);

  const handleToggleTelegram = useCallback(async () => {
    if (!data) return;
    setSavingSettings(true);
    try {
      const next = !data.schedule.telegram_enabled;
      const ws = await api.updateMetisPortfolioSettings({ telegram_enabled: next });
      setData(ws);
      showToast("ok", next ? "6 PM Telegram pick card enabled" : "6 PM Telegram pick card disabled");
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Failed to update settings");
    } finally {
      setSavingSettings(false);
    }
  }, [data, showToast]);

  const handleResetSeason = useCallback(async () => {
    setRunning(true);
    setToolsOpen(false);
    setConfirmReset(false);
    try {
      const ws = await api.resetMetisPortfolioSeason({ starting_capital: 100_000 });
      setSelectedSeasonId(undefined);
      setData(ws);
      showToast("ok", `Archived previous season and started ${ws.season.name} ($100,000).`);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Failed to start new season");
    } finally {
      setRunning(false);
    }
  }, [showToast]);

  const handleDebatePick = useCallback((p: { symbol: string; side: "long" | "short"; thesis?: string }) => {
    const foil = p.side === "long" ? "contrarian" : "futurist";
    const topic = p.side === "long"
      ? `Challenge Metis's Rising Star LONG pick in ${p.symbol}: ${p.thesis || "is short-term momentum sustainable?"}`
      : `Challenge Metis's Floundering SHORT pick in ${p.symbol}: ${p.thesis || "could this squeeze or rebound?"}`;
    const target = `#/metis?tab=debate&mode=stock&symbol=${encodeURIComponent(p.symbol)}&foil=${foil}&topic=${encodeURIComponent(topic)}`;
    if (onNavigateHash) onNavigateHash(target);
    else window.location.hash = target;
  }, [onNavigateHash]);

  const stats = data?.stats;
  const schedule = data?.schedule;
  const isArchived = data?.season.status === "archived";

  if (loading && !data) {
    return (
      <div className="p-6 text-center text-sm text-slate-400">
        Loading Metis Portfolio...
      </div>
    );
  }

  return (
    <div className="space-y-3 min-w-0">
      {toast && (
        <div
          className={`px-3 py-2 rounded-lg border text-xs flex items-center justify-between gap-2 ${
            toast.tone === "ok"
              ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-200"
              : "bg-rose-500/10 border-rose-500/35 text-rose-200"
          }`}
        >
          <span>{toast.msg}</span>
          <button type="button" onClick={() => setToast(null)} className="text-[11px] opacity-75 hover:opacity-100">
            Dismiss
          </button>
        </div>
      )}

      {/* Slim KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2.5">
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5 min-w-0">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold flex items-center justify-between">
            <InfoTooltip term="metis_book_equity" showIcon>
              <span>Equity</span>
            </InfoTooltip>
            <span className="text-cyan-300">{data?.season.name ?? "Season 1"}</span>
          </div>
          <div className="text-lg font-bold tabular-nums text-slate-100 mt-0.5 truncate">
            {fmtUsd(stats?.equity)}
          </div>
          <div className={`text-[11px] font-semibold tabular-nums ${(stats?.total_pnl ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
            {fmtSignedUsd(stats?.total_pnl)} ({fmtSignedPct(stats?.total_pnl_pct)})
          </div>
        </div>

        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5 min-w-0">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
            <InfoTooltip term="metis_cash_exposure" showIcon>
              <span>Cash &amp; Exposure</span>
            </InfoTooltip>
          </div>
          <div className="text-lg font-bold tabular-nums text-slate-100 mt-0.5 truncate">
            {fmtUsd(stats?.cash)}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums truncate">
            Gross {Math.round((stats?.gross_exposure_pct ?? 0) * 100)}% · Net {Math.round((stats?.net_exposure_pct ?? 0) * 100)}%
          </div>
        </div>

        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5 min-w-0">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
            <InfoTooltip term="metis_vs_spy" showIcon>
              <span>vs. SPY</span>
            </InfoTooltip>
          </div>
          <div className={`text-lg font-bold tabular-nums mt-0.5 ${
            stats?.vs_spy_pct == null ? "text-slate-400" : stats.vs_spy_pct >= 0 ? "text-emerald-400" : "text-rose-400"
          }`}>
            {stats?.vs_spy_pct != null ? fmtSignedPct(stats.vs_spy_pct) : "—"}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums">
            SPY {stats?.spy_return_pct != null ? fmtSignedPct(stats.spy_return_pct) : "baseline pending"}
          </div>
        </div>

        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5 min-w-0">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
            <InfoTooltip term="metis_vs_book" showIcon>
              <span>vs. Your Book</span>
            </InfoTooltip>
          </div>
          <div className={`text-lg font-bold tabular-nums mt-0.5 ${
            stats?.vs_user_pct == null ? "text-slate-400" : stats.vs_user_pct >= 0 ? "text-emerald-400" : "text-rose-400"
          }`}>
            {stats?.vs_user_pct != null ? fmtSignedPct(stats.vs_user_pct) : "—"}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums">
            You {stats?.user_return_pct != null ? fmtSignedPct(stats.user_return_pct) : "no baseline"}
          </div>
        </div>

        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5 min-w-0">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
            <InfoTooltip term="metis_hit_rate" showIcon>
              <span>Hit Rate &amp; Streak</span>
            </InfoTooltip>
          </div>
          <div className="text-lg font-bold tabular-nums text-slate-100 mt-0.5">
            {stats?.win_rate != null ? `${Math.round(stats.win_rate * 100)}%` : "—"}
          </div>
          <div className="text-[11px] text-slate-400 tabular-nums">
            {stats?.total_closed ?? 0} closed · Streak{" "}
            <span className={(stats?.current_streak ?? 0) > 0 ? "text-emerald-400 font-semibold" : (stats?.current_streak ?? 0) < 0 ? "text-rose-400 font-semibold" : "text-slate-300"}>
              {(stats?.current_streak ?? 0) > 0 ? `W${stats?.current_streak}` : (stats?.current_streak ?? 0) < 0 ? `L${Math.abs(stats?.current_streak ?? 0)}` : "—"}
            </span>
          </div>
        </div>

        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2.5 min-w-0">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
            <InfoTooltip
              title="Open Slots & Nightly Run"
              summary="Maximum simultaneous Long and Short slots Metis can hold, plus when her next automated 6:00 PM ET review runs."
              showIcon
            >
              <span>Slots &amp; Next Run</span>
            </InfoTooltip>
          </div>
          <div className="text-base font-bold tabular-nums text-slate-100 mt-0.5">
            <span className="text-emerald-400">{stats?.open_longs ?? 0}/{schedule?.max_longs ?? 5}L</span>
            <span className="text-slate-600 mx-1">·</span>
            <span className="text-rose-400">{stats?.open_shorts ?? 0}/{schedule?.max_shorts ?? 5}S</span>
          </div>
          <div className="text-[11px] text-slate-400 flex items-center gap-1 truncate">
            <Clock className="w-3 h-3 text-cyan-400 shrink-0" />
            <span className="truncate">{schedule?.ran_today ? "Done · " : ""}{nextRunLabel(schedule?.next_run_et)}</span>
          </div>
        </div>
      </div>

      {/* Unified FolderTabShell */}
      <FolderTabShell
        accent="cyan"
        activeTab={tab}
        onTabChange={(t) => setTab(t as WorkspaceTab)}
        tabs={[
          { id: "active", label: `Active Book (${data?.open_positions.length ?? 0})`, icon: <Activity className="w-3.5 h-3.5" /> },
          { id: "journal", label: `Picks & Journal (${data?.sessions.length ?? 0})`, icon: <Calendar className="w-3.5 h-3.5" /> },
          { id: "ledger", label: `Ledger & Scoreboard`, icon: <Trophy className="w-3.5 h-3.5" /> },
        ]}
        rightSlot={
          <div className="flex items-center gap-2 pb-1.5">
            {!isArchived && (
              <button
                type="button"
                disabled={running}
                onClick={() => handleRunSession(false)}
                className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-gradient-to-r from-cyan-500 to-emerald-500 hover:from-cyan-400 hover:to-emerald-400 text-slate-950 inline-flex items-center gap-1.5 transition disabled:opacity-50"
              >
                {running ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                <span>Run 6 PM Session</span>
              </button>
            )}
            <div className="relative" ref={toolsRef}>
              <button
                type="button"
                onClick={() => setToolsOpen((v) => !v)}
                className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 inline-flex items-center gap-1.5 transition"
              >
                <Wrench className="w-3.5 h-3.5 text-cyan-400" />
                <span>Tools</span>
                <ChevronDown className="w-3 h-3 text-slate-400" />
              </button>
              {toolsOpen && (
                <div className="absolute right-0 mt-1.5 w-64 rounded-xl bg-[#0d1424] border border-slate-700 shadow-2xl p-2 z-40 space-y-2 text-xs">
                  {(data?.seasons?.length ?? 0) > 1 && (
                    <div className="space-y-1 pb-2 border-b border-slate-800">
                      <div className="px-1.5 text-[10px] uppercase tracking-wider text-slate-400 font-semibold">Season</div>
                      <select
                        value={data?.season.id ?? ""}
                        onChange={(e) => {
                          const sid = Number(e.target.value);
                          setSelectedSeasonId(sid || undefined);
                          setToolsOpen(false);
                        }}
                        className="w-full px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-xs"
                      >
                        {data?.seasons.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name} ({s.status})
                          </option>
                        ))}
                      </select>
                    </div>
                  )}

                  {!isArchived && (
                    <>
                      <button
                        type="button"
                        disabled={savingSettings}
                        onClick={handleToggleTelegram}
                        className="w-full px-2 py-1.5 rounded-lg hover:bg-slate-800 flex items-center justify-between text-slate-200 transition"
                      >
                        <span className="inline-flex items-center gap-2">
                          <Send className="w-3.5 h-3.5 text-cyan-400" />
                          <span>6 PM Telegram Card</span>
                        </span>
                        <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${schedule?.telegram_enabled ? "bg-emerald-500/20 text-emerald-300" : "bg-slate-800 text-slate-400"}`}>
                          {schedule?.telegram_enabled ? "ON" : "OFF"}
                        </span>
                      </button>

                      <button
                        type="button"
                        disabled={running}
                        onClick={() => handleRunSession(true)}
                        className="w-full px-2 py-1.5 rounded-lg hover:bg-slate-800 flex items-center gap-2 text-slate-200 transition"
                      >
                        <RefreshCw className="w-3.5 h-3.5 text-amber-400" />
                        <span>Force Re-Run Today</span>
                      </button>

                      <div className="pt-1.5 border-t border-slate-800">
                        {!confirmReset ? (
                          <button
                            type="button"
                            onClick={() => setConfirmReset(true)}
                            className="w-full px-2 py-1.5 rounded-lg hover:bg-rose-500/15 flex items-center gap-2 text-rose-300 transition"
                          >
                            <RotateCcw className="w-3.5 h-3.5" />
                            <span>Start New Season ($100k)</span>
                          </button>
                        ) : (
                          <div className="p-2 rounded-lg bg-rose-950/40 border border-rose-500/35 space-y-2">
                            <p className="text-[11px] text-rose-200">
                              Archive {data?.season.name} and start fresh with $100,000?
                            </p>
                            <div className="flex gap-1.5">
                              <button
                                type="button"
                                onClick={handleResetSeason}
                                className="flex-1 px-2 py-1 rounded bg-rose-600 hover:bg-rose-500 text-white font-semibold"
                              >
                                Archive & Reset
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmReset(false)}
                                className="px-2 py-1 rounded bg-slate-800 text-slate-300"
                              >
                                Cancel
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        }
      />

        {/* TAB 1: ACTIVE BOOK */}
        {tab === "active" && (
          <div className="space-y-3">
            {latestSession && (
              <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-slate-950/70 border border-slate-800 text-xs">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                  <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-cyan-300">
                    <Sparkles className="w-3.5 h-3.5" />
                    Latest ({latestSession.trade_date})
                  </span>
                  {latestSession.rising_star_symbol && (
                    <button
                      type="button"
                      onClick={() => onSelectStock(latestSession.rising_star_symbol!)}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 font-semibold hover:bg-emerald-500/25 transition"
                    >
                      <TrendingUp className="w-3 h-3" />
                      <span>LONG {latestSession.rising_star_symbol}</span>
                    </button>
                  )}
                  {latestSession.floundering_symbol && (
                    <button
                      type="button"
                      onClick={() => onSelectStock(latestSession.floundering_symbol!)}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-500/15 border border-rose-500/35 text-rose-300 font-semibold hover:bg-rose-500/25 transition"
                    >
                      <TrendingDown className="w-3 h-3" />
                      <span>SHORT {latestSession.floundering_symbol}</span>
                    </button>
                  )}
                  <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] text-slate-400">
                    {latestSession.engine_mode === "cloud_llm" ? "Cloud LLM PM" : "Quant Fallback"}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setTab("journal")}
                  className="text-[11px] font-semibold text-cyan-300 hover:text-cyan-200"
                >
                  Read Journal →
                </button>
              </div>
            )}

            {filteredPositions.length === 0 && (data?.open_positions.length ?? 0) === 0 ? (
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center space-y-3">
                <div className="inline-flex items-center justify-center w-11 h-11 rounded-2xl bg-cyan-500/10 border border-cyan-500/30 text-cyan-300">
                  <Sparkles className="w-5 h-5" />
                </div>
                <div className="space-y-1">
                  <div className="text-sm font-bold text-slate-100">
                    {data?.season.name} is ready with {fmtUsd(data?.season.starting_capital ?? 100_000)}
                  </div>
                  <p className="text-xs text-slate-400 max-w-md mx-auto">
                    Every weekday at 6:00 PM ET, Metis screens the Alpha universe for one Rising Star (Long) and one Floundering stock (Short), managing stops, targets, and conviction tranches autonomously.
                  </p>
                </div>
                {!isArchived && (
                  <button
                    type="button"
                    disabled={running}
                    onClick={() => handleRunSession(false)}
                    className="px-4 py-2 rounded-lg text-xs font-bold bg-gradient-to-r from-cyan-500 to-emerald-500 hover:from-cyan-400 hover:to-emerald-400 text-slate-950 inline-flex items-center gap-1.5 transition"
                  >
                    {running ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                    <span>Launch {data?.season.name} — Run First 6 PM Session</span>
                  </button>
                )}
              </div>
            ) : (
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                <div className="px-3 py-2 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs">
                    {(["all", "long", "short"] as const).map((s) => (
                      <button
                        key={s}
                        type="button"
                        onClick={() => setSideFilter(s)}
                        className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition ${
                          sideFilter === s
                            ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                            : "bg-slate-900 text-slate-400 border border-slate-800 hover:text-slate-200"
                        }`}
                      >
                        {s === "all" ? `All (${data?.open_positions.length ?? 0})` : s === "long" ? `Longs (${stats?.open_longs ?? 0})` : `Shorts (${stats?.open_shorts ?? 0})`}
                      </button>
                    ))}
                  </div>
                  <div className="text-[11px] text-slate-400 tabular-nums">
                    Unrealized{" "}
                    <span className={(stats?.unrealized_pnl ?? 0) >= 0 ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                      {fmtSignedUsd(stats?.unrealized_pnl)}
                    </span>
                    {" · "}Realized{" "}
                    <span className={(stats?.realized_pnl ?? 0) >= 0 ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                      {fmtSignedUsd(stats?.realized_pnl)}
                    </span>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-slate-950/70 text-[10px] uppercase tracking-wider text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="text-left px-3 py-2">Position</th>
                        <th className="text-right px-2 py-2">Entry / Live</th>
                        <th className="text-right px-2 py-2">Size</th>
                        <th className="text-right px-2 py-2">Open P&L</th>
                        <th className="text-left px-3 py-2 min-w-[170px]">SL ← Live → TP</th>
                        <th className="text-right px-2 py-2">Age</th>
                        <th className="text-right px-3 py-2">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {filteredPositions.map((p: MetisPortfolioPosition) => {
                        const expanded = expandedPosId === p.id;
                        const up = p.unrealized_pnl >= 0;
                        return (
                          <React.Fragment key={p.id}>
                            <tr className="hover:bg-slate-900/60 transition">
                              <td className="px-3 py-2.5">
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => setExpandedPosId(expanded ? null : p.id)}
                                    className="text-slate-500 hover:text-cyan-300"
                                    title="Toggle thesis & tranches"
                                  >
                                    {expanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => onSelectStock(p.symbol)}
                                    className="font-bold text-cyan-300 hover:text-cyan-200"
                                  >
                                    {p.symbol}
                                  </button>
                                  <span className={`px-1.5 py-0.5 rounded text-[9px] font-bold uppercase border ${
                                    p.side === "long"
                                      ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/35"
                                      : "bg-rose-500/15 text-rose-300 border-rose-500/35"
                                  }`}>
                                    {p.side}
                                  </span>
                                  <span className="px-1 py-0.5 rounded bg-slate-800 border border-slate-700 text-[9px] text-slate-300 font-semibold">
                                    {p.tranches_count}T
                                  </span>
                                  {p.trailing_stop_active && (
                                    <span title="Trailing stop locked" className="text-cyan-400">
                                      <Lock className="w-3 h-3" />
                                    </span>
                                  )}
                                </div>
                                <div className="text-[10px] text-slate-500 pl-5 truncate max-w-[190px]">{p.company_name}</div>
                              </td>
                              <td className="px-2 py-2.5 text-right tabular-nums">
                                <div className="font-semibold text-slate-100">{fmtPrice(p.current_price)}</div>
                                <div className="text-[10px] text-slate-500">in {fmtPrice(p.avg_entry_price)}</div>
                              </td>
                              <td className="px-2 py-2.5 text-right tabular-nums">
                                <div className="text-slate-200 font-medium">{fmtUsd(p.entry_notional)}</div>
                                <div className="text-[10px] text-slate-500 capitalize">{p.conviction} conv.</div>
                              </td>
                              <td className="px-2 py-2.5 text-right tabular-nums">
                                <div className={`font-bold ${up ? "text-emerald-400" : "text-rose-400"}`}>
                                  {fmtSignedUsd(p.unrealized_pnl)}
                                </div>
                                <div className={`text-[10px] ${up ? "text-emerald-300/90" : "text-rose-300/90"}`}>
                                  {fmtSignedPct(p.unrealized_pnl_pct)}
                                </div>
                              </td>
                              <td className="px-3 py-2.5">
                                <div className="flex justify-between text-[10px] tabular-nums text-slate-400 mb-1">
                                  <span className="text-rose-300/90">SL {p.stop_loss != null ? fmtPrice(p.stop_loss) : "—"}</span>
                                  <span className="text-emerald-300/90">TP {p.take_profit != null ? fmtPrice(p.take_profit) : "—"}</span>
                                </div>
                                <div className="relative h-1.5 rounded-full bg-slate-800 overflow-hidden">
                                  <div
                                    className={`h-full rounded-full ${
                                      (p.sl_progress_pct ?? 50) >= 60
                                        ? "bg-emerald-400"
                                        : (p.sl_progress_pct ?? 50) <= 25
                                        ? "bg-rose-400"
                                        : "bg-cyan-400"
                                    }`}
                                    style={{ width: `${Math.max(4, Math.min(100, p.sl_progress_pct ?? 50))}%` }}
                                  />
                                </div>
                              </td>
                              <td className="px-2 py-2.5 text-right tabular-nums text-slate-300">{p.days_held}d</td>
                              <td className="px-3 py-2.5 text-right">
                                <div className="inline-flex items-center gap-1">
                                  {onStagePreBuy && p.side === "long" && (
                                    <button
                                      type="button"
                                      onClick={() => onStagePreBuy(p.symbol)}
                                      title="Stage in Pre-Buy Antechamber"
                                      className="px-2 py-1 rounded bg-slate-900 hover:bg-emerald-500/15 border border-slate-700 hover:border-emerald-500/40 text-[10px] font-semibold text-slate-200 hover:text-emerald-300 inline-flex items-center gap-1 transition"
                                    >
                                      <Bookmark className="w-3 h-3" />
                                      <span className="hidden sm:inline">Stage</span>
                                    </button>
                                  )}
                                  <button
                                    type="button"
                                    onClick={() => handleDebatePick(p)}
                                    title="Debate Metis on this pick"
                                    className="px-2 py-1 rounded bg-slate-900 hover:bg-amber-500/15 border border-slate-700 hover:border-amber-500/40 text-[10px] font-semibold text-slate-200 hover:text-amber-300 inline-flex items-center gap-1 transition"
                                  >
                                    <Scale className="w-3 h-3" />
                                    <span className="hidden sm:inline">Debate</span>
                                  </button>
                                </div>
                              </td>
                            </tr>
                            {expanded && (
                              <tr className="bg-slate-950/60">
                                <td colSpan={7} className="px-4 py-3 space-y-2 text-[11px]">
                                  <div className="text-slate-200 leading-relaxed">{p.thesis || "No thesis recorded."}</div>
                                  {p.catalysts.length > 0 && (
                                    <div className="flex flex-wrap gap-1.5">
                                      {p.catalysts.map((c, idx) => (
                                        <span key={idx} className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-[10px] text-slate-300">
                                          {c}
                                        </span>
                                      ))}
                                    </div>
                                  )}
                                  {p.tranches.length > 0 && (
                                    <div className="pt-1 flex flex-wrap gap-2 text-[10px] text-slate-400">
                                      {p.tranches.map((t, i) => (
                                        <span key={i} className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 tabular-nums">
                                          T{i + 1}: {t.date} · {fmtUsd(t.notional)} @ {fmtPrice(t.price)}
                                        </span>
                                      ))}
                                    </div>
                                  )}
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
        )}

        {/* TAB 2: NIGHTLY PICKS & JOURNAL */}
        {tab === "journal" && (
          <div className="space-y-3">
            {latestSession ? (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                <div className="bg-[#0d1424] border border-emerald-500/30 rounded-xl p-4 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-emerald-300">
                      <TrendingUp className="w-3.5 h-3.5" />
                      Rising Star (Long) · {latestSession.trade_date}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-[10px] font-semibold text-emerald-200 capitalize">
                      {latestSession.rising_star_action}
                    </span>
                  </div>
                  <div className="flex items-baseline justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => latestSession.rising_star_symbol && onSelectStock(latestSession.rising_star_symbol)}
                      className="text-xl font-bold text-slate-100 hover:text-emerald-300 transition"
                    >
                      {latestSession.rising_star_symbol || "—"}
                    </button>
                    {latestSession.rising_star_symbol && (
                      <div className="flex items-center gap-1.5">
                        {onStagePreBuy && (
                          <button
                            type="button"
                            onClick={() => onStagePreBuy(latestSession.rising_star_symbol!)}
                            className="px-2 py-1 rounded bg-slate-900 border border-slate-700 hover:border-emerald-500/40 text-[10px] font-semibold text-emerald-300"
                          >
                            + Pre-Buy
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            handleDebatePick({
                              symbol: latestSession.rising_star_symbol!,
                              side: "long",
                              thesis: latestSession.rising_star_thesis,
                            })
                          }
                          className="px-2 py-1 rounded bg-slate-900 border border-slate-700 hover:border-amber-500/40 text-[10px] font-semibold text-amber-300"
                        >
                          Debate
                        </button>
                      </div>
                    )}
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">
                    {latestSession.rising_star_thesis || "No Rising Star thesis recorded."}
                  </p>
                </div>

                <div className="bg-[#0d1424] border border-rose-500/30 rounded-xl p-4 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-rose-300">
                      <TrendingDown className="w-3.5 h-3.5" />
                      Floundering (Short) · {latestSession.trade_date}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-rose-500/15 border border-rose-500/30 text-[10px] font-semibold text-rose-200 capitalize">
                      {latestSession.floundering_action}
                    </span>
                  </div>
                  <div className="flex items-baseline justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => latestSession.floundering_symbol && onSelectStock(latestSession.floundering_symbol)}
                      className="text-xl font-bold text-slate-100 hover:text-rose-300 transition"
                    >
                      {latestSession.floundering_symbol || "—"}
                    </button>
                    {latestSession.floundering_symbol && (
                      <button
                        type="button"
                        onClick={() =>
                          handleDebatePick({
                            symbol: latestSession.floundering_symbol!,
                            side: "short",
                            thesis: latestSession.floundering_thesis,
                          })
                        }
                        className="px-2 py-1 rounded bg-slate-900 border border-slate-700 hover:border-amber-500/40 text-[10px] font-semibold text-amber-300"
                      >
                        Debate
                      </button>
                    )}
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">
                    {latestSession.floundering_thesis || "No Floundering thesis recorded."}
                  </p>
                </div>
              </div>
            ) : (
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-6 text-center text-xs text-slate-400">
                No nightly sessions yet. Click <strong className="text-cyan-300">Run 6 PM Session</strong> to start Metis&apos;s PM Journal.
              </div>
            )}

            <div className="space-y-2.5">
              {(data?.sessions ?? []).map((sess) => (
                <div key={sess.id} className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-slate-100 tabular-nums">{sess.trade_date}</span>
                      {sess.rising_star_symbol && (
                        <button
                          type="button"
                          onClick={() => onSelectStock(sess.rising_star_symbol!)}
                          className="text-emerald-300 font-semibold hover:underline"
                        >
                          +{sess.rising_star_symbol}
                        </button>
                      )}
                      {sess.floundering_symbol && (
                        <button
                          type="button"
                          onClick={() => onSelectStock(sess.floundering_symbol!)}
                          className="text-rose-300 font-semibold hover:underline"
                        >
                          -{sess.floundering_symbol}
                        </button>
                      )}
                    </div>
                    <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-400">
                      {sess.engine_mode === "cloud_llm" ? (sess.model_used || "Cloud LLM PM") : "Quant Fallback"}
                    </span>
                  </div>
                  <p className="text-xs text-slate-200 leading-relaxed">{sess.journal_entry}</p>
                  {sess.actions.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {sess.actions.map((a, idx) => (
                        <span
                          key={idx}
                          className="px-2 py-0.5 rounded-full bg-slate-900 border border-slate-800 text-[10px] text-slate-300 tabular-nums"
                        >
                          {String(a.action || "move").replace("_", " ")} {a.symbol || ""}
                          {a.price != null ? ` @ ${fmtPrice(a.price)}` : ""}
                          {a.new_stop_loss != null ? ` → SL ${fmtPrice(a.new_stop_loss)}` : ""}
                          {a.pnl != null ? ` (${fmtSignedUsd(a.pnl)})` : ""}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB 3: CLOSED LEDGER & SCOREBOARD */}
        {tab === "ledger" && (
          <div className="space-y-3">
            {/* Equity Curve Chart */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-bold uppercase tracking-wider text-slate-200">
                  Normalized Equity Curve ($100k Base)
                </div>
                <div className="flex items-center gap-3 text-[11px]">
                  <span className="inline-flex items-center gap-1.5 text-cyan-300">
                    <span className="w-2.5 h-0.5 bg-cyan-400 rounded" /> Metis Book
                  </span>
                  <span className="inline-flex items-center gap-1.5 text-amber-300">
                    <span className="w-2.5 h-0.5 bg-amber-400 rounded" /> SPY
                  </span>
                  <span className="inline-flex items-center gap-1.5 text-emerald-300">
                    <span className="w-2.5 h-0.5 bg-emerald-400 rounded" /> Your Book
                  </span>
                </div>
              </div>
              <div className="relative isolate z-0 h-56 w-full">
                {(data?.equity_curve.length ?? 0) >= 1 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={data?.equity_curve}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="trade_date" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                      <YAxis
                        domain={["auto", "auto"]}
                        tick={{ fill: "#94a3b8", fontSize: 10 }}
                        tickFormatter={(v) => `$${(Number(v) / 1000).toFixed(0)}k`}
                      />
                      <Tooltip
                        contentStyle={{ backgroundColor: "#0b1120", border: "1px solid #334155", borderRadius: 8, fontSize: 11 }}
                        formatter={(val: number, name: string) => [fmtUsd(val, 0), name]}
                      />
                      <Line type="monotone" dataKey="equity" name="Metis Book" stroke="#22d3ee" strokeWidth={2.2} dot={false} />
                      <Line type="monotone" dataKey="spy_normalized" name="SPY" stroke="#fbbf24" strokeWidth={1.6} strokeDasharray="4 4" dot={false} connectNulls />
                      <Line type="monotone" dataKey="user_normalized" name="Your Book" stroke="#34d399" strokeWidth={1.6} strokeDasharray="4 4" dot={false} connectNulls />
                    </LineChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="h-full flex items-center justify-center text-xs text-slate-500">
                    Run your first 6 PM session to start plotting equity vs. SPY and Your Book.
                  </div>
                )}
              </div>
            </div>

            {/* Long vs Short Scorecards */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
              <div className="bg-[#0d1424] border border-emerald-500/25 rounded-xl p-3 space-y-1">
                <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-300">Rising Stars (Long)</div>
                <div className="text-lg font-bold tabular-nums text-slate-100">{fmtSignedUsd(stats?.long_realized_pnl)}</div>
                <div className="text-[11px] text-slate-400 tabular-nums">
                  {stats?.long_closed ?? 0} closed · Win {stats?.long_win_rate != null ? `${Math.round(stats.long_win_rate * 100)}%` : "—"} · Avg {stats?.long_avg_pct != null ? fmtSignedPct(stats.long_avg_pct) : "—"}
                </div>
              </div>
              <div className="bg-[#0d1424] border border-rose-500/25 rounded-xl p-3 space-y-1">
                <div className="text-[10px] font-bold uppercase tracking-wider text-rose-300">Floundering (Short)</div>
                <div className="text-lg font-bold tabular-nums text-slate-100">{fmtSignedUsd(stats?.short_realized_pnl)}</div>
                <div className="text-[11px] text-slate-400 tabular-nums">
                  {stats?.short_closed ?? 0} closed · Win {stats?.short_win_rate != null ? `${Math.round(stats.short_win_rate * 100)}%` : "—"} · Avg {stats?.short_avg_pct != null ? fmtSignedPct(stats.short_avg_pct) : "—"}
                </div>
              </div>
              <div className="bg-[#0d1424] border border-cyan-500/25 rounded-xl p-3 space-y-1">
                <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-300">
                  <InfoTooltip term="metis_ls_spread" showIcon>
                    <span>L/S Spread &amp; Sharpe</span>
                  </InfoTooltip>
                </div>
                <div className="text-lg font-bold tabular-nums text-slate-100">
                  {stats?.long_short_spread_pct != null ? fmtSignedPct(stats.long_short_spread_pct) : "—"}
                </div>
                <div className="text-[11px] text-slate-400 tabular-nums">
                  Est. Sharpe {stats?.sharpe_approx != null ? stats.sharpe_approx.toFixed(2) : "— (needs 5+ days)"}
                </div>
              </div>
            </div>

            {/* Closed Trades / Activity Log Toggle */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
              <div className="px-3 py-2 border-b border-slate-800 flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setLedgerMode("closed")}
                  className={`px-2.5 py-1 rounded text-[11px] font-semibold ${
                    ledgerMode === "closed"
                      ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Closed Trades ({data?.closed_positions.length ?? 0})
                </button>
                <button
                  type="button"
                  onClick={() => setLedgerMode("events")}
                  className={`px-2.5 py-1 rounded text-[11px] font-semibold ${
                    ledgerMode === "events"
                      ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Activity Log ({data?.events.length ?? 0})
                </button>
              </div>

              {ledgerMode === "closed" ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-slate-950/70 text-[10px] uppercase tracking-wider text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="text-left px-3 py-2">Ticker</th>
                        <th className="text-left px-2 py-2">Dates</th>
                        <th className="text-right px-2 py-2">Entry → Exit</th>
                        <th className="text-left px-2 py-2">Reason</th>
                        <th className="text-right px-3 py-2">Realized P&L</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {(data?.closed_positions ?? []).length === 0 ? (
                        <tr>
                          <td colSpan={5} className="px-3 py-6 text-center text-slate-500">
                            No closed trades yet.
                          </td>
                        </tr>
                      ) : (
                        (data?.closed_positions ?? []).map((p) => {
                          const meta = exitReasonMeta(p.exit_reason);
                          const exp = expandedClosedId === p.id;
                          const win = (p.realized_pnl ?? 0) >= 0;
                          return (
                            <React.Fragment key={p.id}>
                              <tr
                                onClick={() => setExpandedClosedId(exp ? null : p.id)}
                                className="hover:bg-slate-900/60 cursor-pointer transition"
                              >
                                <td className="px-3 py-2">
                                  <div className="flex items-center gap-1.5">
                                    <button
                                      type="button"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        onSelectStock(p.symbol);
                                      }}
                                      className="font-bold text-cyan-300 hover:underline"
                                    >
                                      {p.symbol}
                                    </button>
                                    <span className={`px-1 py-0.5 rounded text-[9px] font-bold uppercase ${
                                      p.side === "long" ? "bg-emerald-500/15 text-emerald-300" : "bg-rose-500/15 text-rose-300"
                                    }`}>
                                      {p.side}
                                    </span>
                                  </div>
                                </td>
                                <td className="px-2 py-2 text-[11px] text-slate-400 tabular-nums">
                                  {p.opened_date} → {p.closed_date} ({p.days_held}d)
                                </td>
                                <td className="px-2 py-2 text-right tabular-nums text-slate-200">
                                  {fmtPrice(p.avg_entry_price)} → {fmtPrice(p.exit_price)}
                                </td>
                                <td className="px-2 py-2">
                                  <span className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${meta.cls}`}>
                                    {meta.label}
                                  </span>
                                </td>
                                <td className={`px-3 py-2 text-right tabular-nums font-bold ${win ? "text-emerald-400" : "text-rose-400"}`}>
                                  {fmtSignedUsd(p.realized_pnl)} ({fmtSignedPct(p.realized_pnl_pct)})
                                </td>
                              </tr>
                              {exp && (
                                <tr className="bg-slate-950/60">
                                  <td colSpan={5} className="px-4 py-2 text-[11px] text-slate-300">
                                    {p.thesis || "No thesis saved."}
                                  </td>
                                </tr>
                              )}
                            </React.Fragment>
                          );
                        })
                      )}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="divide-y divide-slate-800/70 max-h-80 overflow-y-auto text-[11px]">
                  {(data?.events ?? []).map((ev) => (
                    <div key={ev.id} className="px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="text-slate-500 tabular-nums">{ev.trade_date}</span>
                        <span className="font-bold text-slate-200">{ev.symbol}</span>
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] text-cyan-300">
                          {ev.event_type.replace("_", " ")}
                        </span>
                        <span className="text-slate-400 truncate max-w-[380px]">{ev.note}</span>
                      </div>
                      {ev.realized_pnl != null && (
                        <span className={`tabular-nums font-semibold ${ev.realized_pnl >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                          {fmtSignedUsd(ev.realized_pnl)}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
    </div>
  );
};
