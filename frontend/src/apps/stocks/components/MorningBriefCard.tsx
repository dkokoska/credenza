import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Clock,
  Cloud,
  Cpu,
  ListOrdered,
  Plus,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { api } from "../api";
import {
  isLocalModelName,
  PREBUY_RANKER_EVENT,
  RankerDeltaBadges,
  RankerFreshnessBadges,
  rankerActionBadgeCls,
  shortRankerAction,
} from "./RankerBadges";
import type {
  BriefActionCall,
  BriefIntradayUpdate,
  BriefSnapshot,
  LocalWatchlistDigestResponse,
  MorningBriefResponse,
  PreBuyAiRankResponse,
} from "../types";

type DeckTab = "brief" | "ranker" | "sweep";

interface Props {
  onSelectStock: (symbol: string) => void;
  onOpenPreBuyRanker?: () => void;
  localDigest?: LocalWatchlistDigestResponse | null;
  localDigestLoading?: boolean;
  localDigestError?: string | null;
  onRunLocalDigest?: () => void;
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
}

function regimeBadge(regime: string): string {
  switch (regime) {
    case "Risk-On":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Risk-Off":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    default:
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  }
}

function stanceBadge(stance: string): string {
  switch (stance) {
    case "Bullish":
      return "bg-emerald-500/15 border-emerald-500/35 text-emerald-300";
    case "Bearish":
      return "bg-rose-500/15 border-rose-500/35 text-rose-300";
    default:
      return "bg-amber-500/15 border-amber-500/35 text-amber-300";
  }
}

function actionBadge(action: string): string {
  const low = action.toLowerCase();
  if (low.includes("buy") || low.includes("stage")) {
    return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  }
  if (low.includes("trim") || low.includes("stop") || low.includes("sell")) {
    return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  }
  if (low.includes("hold") || low.includes("wait")) {
    return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  }
  return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
}

function fmtSignedPct(val?: number | null, digits = 2): string | null {
  if (val === null || val === undefined || Number.isNaN(val)) return null;
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(digits)}%`;
}

function fmtSignedUsd(val?: number | null): string | null {
  if (val === null || val === undefined || Number.isNaN(val)) return null;
  const sign = val > 0 ? "+" : val < 0 ? "-" : "";
  return `${sign}$${Math.round(Math.abs(val)).toLocaleString()}`;
}

function fmtShortTime(iso?: string | null): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  } catch {
    return "";
  }
}

function cleanBriefText(raw: string): string {
  if (!raw) return raw;
  return raw
    .replace(/\bprebuy_ranker\b/gi, "Pre-Buy Ranker")
    .replace(/\bnear_buy_zone\b/gi, "near buy zone")
    .replace(/\bin_buy_zone\b/gi, "in buy zone")
    .replace(/\btactical_outlook\b/gi, "Tactical Outlook")
    .replace(/\binvestor_playbook\b/gi, "Investor Playbook")
    .replace(/\bopening_tape\b/gi, "opening tape");
}

function actionUrgencyTier(action: string): number {
  const low = (action || "").toLowerCase();
  if (low.includes("trim") || low.includes("stop") || low.includes("sell") || low.includes("avoid") || low.includes("exit")) {
    return 0;
  }
  if (low.includes("buy") || low.includes("stage") || low.includes("add") || low.includes("deploy")) {
    return 1;
  }
  if (low.includes("watch") || low.includes("monitor") || low.includes("review")) {
    return 2;
  }
  return 3;
}

const ActionCallsList: React.FC<{
  calls: BriefActionCall[];
  onSelectStock: (symbol: string) => void;
}> = ({ calls, onSelectStock }) => {
  if (!calls || calls.length === 0) return null;
  const sorted = [...calls].sort((a, b) => actionUrgencyTier(a.action) - actionUrgencyTier(b.action));
  return (
    <div className="space-y-1.5">
      {sorted.map((call, idx) => {
        const tier = actionUrgencyTier(call.action);
        const accentCls =
          tier === 0
            ? "border-slate-800/80 border-l-2 border-l-rose-500/70"
            : tier === 1
            ? "border-slate-800/80 border-l-2 border-l-emerald-500/60"
            : tier === 3
            ? "border-slate-800/70 opacity-85"
            : "border-slate-800/80";
        return (
          <div
            key={`${call.action}-${call.symbol || "gen"}-${idx}`}
            className={`flex items-start gap-2 rounded-lg bg-slate-950/60 border px-2.5 py-2 ${accentCls}`}
          >
            <span
              className={`shrink-0 px-1.5 py-0.5 rounded border text-[10px] font-bold uppercase tracking-wide ${actionBadge(
                call.action
              )}`}
            >
              {call.action}
            </span>
            {call.symbol && (
              <button
                type="button"
                onClick={() => onSelectStock(call.symbol!)}
                className="shrink-0 px-1.5 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-300 text-[10px] font-bold transition"
              >
                {call.symbol}
              </button>
            )}
            <span className="text-xs text-slate-200 leading-snug">{cleanBriefText(call.rationale)}</span>
          </div>
        );
      })}
    </div>
  );
};

const TickerPills: React.FC<{
  tickers: string[];
  label?: string;
  onSelectStock: (symbol: string) => void;
}> = ({ tickers, label = "Tickers:", onSelectStock }) => {
  if (!tickers || tickers.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 pt-1">
      <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">{label}</span>
      {tickers.map((sym) => (
        <button
          key={sym}
          type="button"
          onClick={() => onSelectStock(sym)}
          className="px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-300 text-[11px] font-semibold transition"
        >
          {sym}
        </button>
      ))}
    </div>
  );
};

const SnapshotChips: React.FC<{
  snapshot?: BriefSnapshot | null;
  deltas?: Record<string, number | null> | null;
  timeLabel?: string;
}> = ({ snapshot, deltas, timeLabel }) => {
  if (!snapshot) return null;
  const chips: { label: string; value: string; delta?: string | null }[] = [];

  const spx = fmtSignedPct(snapshot.spx_chg_pct);
  const spxD = deltas?.spx_delta_pp;
  if (spx) {
    chips.push({
      label: "SPX",
      value: spx,
      delta: spxD !== null && spxD !== undefined && spxD !== 0 ? `${fmtSignedPct(spxD)} vs open` : null,
    });
  }
  if (snapshot.tactical_score !== null && snapshot.tactical_score !== undefined) {
    const tacD = deltas?.tactical_delta;
    chips.push({
      label: "2-5D",
      value: `${snapshot.tactical_score > 0 ? "+" : ""}${snapshot.tactical_score}`,
      delta:
        tacD !== null && tacD !== undefined && tacD !== 0
          ? `${tacD > 0 ? "+" : ""}${tacD} vs open`
          : null,
    });
  }
  const book = fmtSignedUsd(snapshot.portfolio_day_pnl);
  if (book) {
    const bookD = deltas?.portfolio_day_pnl_delta;
    chips.push({
      label: "Book",
      value: book,
      delta:
        bookD !== null && bookD !== undefined && Math.abs(bookD) >= 1
          ? `${fmtSignedUsd(bookD)} vs open`
          : null,
    });
  }
  if (snapshot.in_buy_zone_count !== null && snapshot.in_buy_zone_count !== undefined) {
    chips.push({
      label: "Buy Zone",
      value: String(snapshot.in_buy_zone_count),
    });
  }
  if (chips.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {timeLabel && (
        <span className="text-[10px] font-medium text-slate-500 mr-0.5">
          At {timeLabel}
        </span>
      )}
      {chips.map((c) => (
        <span
          key={c.label}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900/90 border border-slate-800 text-[10px] font-mono text-slate-400"
        >
          <span className="text-slate-500">{c.label}</span>
          <span className="font-semibold text-slate-200">{c.value}</span>
          {c.delta && <span className="text-cyan-300">({c.delta})</span>}
        </span>
      ))}
    </div>
  );
};

export const MorningBriefCard: React.FC<Props> = ({
  onSelectStock,
  onOpenPreBuyRanker,
  localDigest = null,
  localDigestLoading = false,
  localDigestError = null,
  onRunLocalDigest,
  collapsed: controlledCollapsed,
  onToggleCollapsed,
}) => {
  const [activeDeckTab, setActiveDeckTab] = useState<DeckTab>("brief");
  const [brief, setBrief] = useState<MorningBriefResponse | null>(null);
  const [ranker, setRanker] = useState<PreBuyAiRankResponse | null>(null);
  const [busyAction, setBusyAction] = useState<
    "generate" | "update" | "rebuild" | "rank_only" | "chain_brief" | "chain_rank" | null
  >(null);
  const [localOnly, setLocalOnly] = useState(false);
  const [internalCollapsed, setInternalCollapsed] = useState(false);
  const [showBaseline, setShowBaseline] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rankerError, setRankerError] = useState<string | null>(null);
  const [moreMenuOpen, setMoreMenuOpen] = useState(false);
  const moreMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!moreMenuOpen) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (moreMenuRef.current && !moreMenuRef.current.contains(ev.target as Node)) {
        setMoreMenuOpen(false);
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setMoreMenuOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [moreMenuOpen]);

  const loading = busyAction !== null;
  const collapsed = controlledCollapsed ?? internalCollapsed;
  const setCollapsed = (next: boolean | ((prev: boolean) => boolean)) => {
    const resolved = typeof next === "function" ? next(collapsed) : next;
    if (onToggleCollapsed) {
      if (resolved !== collapsed) onToggleCollapsed();
    } else {
      setInternalCollapsed(resolved);
    }
  };

  const loadCachedRanker = useCallback(async () => {
    try {
      const res = await api.getCachedPreBuyRanker(true);
      setRanker(res ?? null);
    } catch {
      // non-fatal
    }
  }, []);

  useEffect(() => {
    api
      .getCachedMorningBrief()
      .then((res) => {
        if (res) setBrief(res);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    void loadCachedRanker();
  }, [loadCachedRanker]);

  useEffect(() => {
    const onRankerEvent = (ev: Event) => {
      const detail = (ev as CustomEvent<PreBuyAiRankResponse | null>).detail;
      if (detail && typeof detail === "object" && "ranked_picks" in detail) {
        setRanker(detail);
        setRankerError(null);
      } else {
        void loadCachedRanker();
      }
    };
    window.addEventListener(PREBUY_RANKER_EVENT, onRankerEvent);
    return () => window.removeEventListener(PREBUY_RANKER_EVENT, onRankerEvent);
  }, [loadCachedRanker]);

  const handleGenerate = async (forceRefresh = false) => {
    setBusyAction(forceRefresh ? "rebuild" : "generate");
    setError(null);
    try {
      const res = await api.generateMorningBrief(forceRefresh, localOnly);
      setBrief(res);
      setShowBaseline(true);
      setShowHistory(false);
      setActiveDeckTab("brief");
      setCollapsed(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate morning brief");
    } finally {
      setBusyAction(null);
    }
  };

  const handleUpdate = async () => {
    setBusyAction("update");
    setError(null);
    try {
      const res = await api.augmentMorningBrief(localOnly);
      setBrief(res);
      setShowBaseline(false);
      setActiveDeckTab("brief");
      setCollapsed(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update brief");
    } finally {
      setBusyAction(null);
    }
  };

  const handleRunRankerOnly = async () => {
    setBusyAction("rank_only");
    setRankerError(null);
    try {
      const rankRes = await api.generatePreBuyRanker(true, localOnly, true);
      setRanker(rankRes);
      window.dispatchEvent(new CustomEvent(PREBUY_RANKER_EVENT, { detail: rankRes }));
      setActiveDeckTab("ranker");
      setCollapsed(false);
    } catch (err) {
      setRankerError(err instanceof Error ? err.message : "AI Deploy Ranker failed");
    } finally {
      setBusyAction(null);
    }
  };

  const handleBriefAndRank = async (mode: "generate" | "update") => {
    setBusyAction("chain_brief");
    setError(null);
    setRankerError(null);
    try {
      const res =
        mode === "generate"
          ? await api.generateMorningBrief(false, localOnly)
          : await api.augmentMorningBrief(localOnly);
      setBrief(res);
      setShowBaseline(mode === "generate");
      setShowHistory(false);
      setCollapsed(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update brief");
      setBusyAction(null);
      return;
    }

    setBusyAction("chain_rank");
    try {
      const rankRes = await api.generatePreBuyRanker(true, localOnly, true);
      setRanker(rankRes);
      window.dispatchEvent(new CustomEvent(PREBUY_RANKER_EVENT, { detail: rankRes }));
    } catch (err) {
      setRankerError(err instanceof Error ? err.message : "AI Deploy Ranker failed");
    } finally {
      setBusyAction(null);
    }
  };

  const modelToggleButton = (
    <button
      type="button"
      onClick={() => setLocalOnly((v) => !v)}
      disabled={loading}
      title={
        localOnly
          ? "Using Local Gemma 4 GPU — click to switch back to Gemini Cloud"
          : "Using Gemini Cloud (default) — click to use Local Gemma 4 GPU"
      }
      className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-[11px] font-medium transition disabled:opacity-50 ${
        localOnly
          ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/25"
          : "bg-slate-900 border-slate-700/80 text-slate-300 hover:bg-slate-800"
      }`}
    >
      {localOnly ? <Cpu className="w-3 h-3" /> : <Cloud className="w-3 h-3 text-cyan-400" />}
      <span>{localOnly ? "Local" : "Cloud"}</span>
    </button>
  );

  const updates: BriefIntradayUpdate[] = brief?.updates ?? [];
  const latestUpdate = updates.length > 0 ? updates[updates.length - 1] : null;
  const earlierUpdates = updates.length > 1 ? updates.slice(0, -1).reverse() : [];
  const liveHeadline = brief ? brief.current_headline || latestUpdate?.headline || brief.headline : "";
  const liveRegime = brief ? brief.current_regime || latestUpdate?.regime || brief.regime : "";
  const liveTime = brief ? brief.last_updated_at || latestUpdate?.generated_at || brief.generated_at : "";
  const latestModel = brief ? latestUpdate?.model_used || brief.model_used : "";
  const shifted = Boolean(brief && latestUpdate && liveRegime !== brief.regime);
  const baselineActions = brief?.action_calls ?? [];

  const renderMorningBaselineBody = () => {
    if (!brief) return null;
    return (
      <div className="space-y-3">
        {latestUpdate && (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold text-slate-100">{brief.headline}</div>
            <SnapshotChips snapshot={brief.baseline_snapshot} />
          </div>
        )}

        <p className="text-xs text-slate-300 leading-relaxed">{brief.macro_summary}</p>

        {brief.portfolio_pulse && latestUpdate && (
          <div className="bg-slate-900/70 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-300">
            <span className="text-[10px] font-bold uppercase tracking-wider text-cyan-400 mr-2">
              Morning Book Pulse:
            </span>
            {brief.portfolio_pulse}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-cyan-400">
              Key Macro Themes
            </div>
            <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
              {brief.key_themes.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>

          <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
              Watchlist Highlights
            </div>
            <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
              {brief.watchlist_highlights.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>

          <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-rose-400">
              Risks to Watch
            </div>
            <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
              {brief.risks_to_watch.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>
        </div>

        {brief.bargain_highlights && brief.bargain_highlights.length > 0 && (
          <div className="bg-emerald-500/[0.06] border border-emerald-500/30 rounded-lg p-3 space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-300">
              Unstaged Bargain Radar Highlights
            </div>
            <ul className="space-y-1 text-xs text-slate-200 list-disc pl-4">
              {brief.bargain_highlights.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>
        )}

        <TickerPills
          tickers={brief.featured_tickers}
          label="Featured Tickers:"
          onSelectStock={onSelectStock}
        />
      </div>
    );
  };

  return (
    <div
      className={`bg-[#0d1424] border rounded-xl overflow-visible ${
        activeDeckTab === "brief" && brief
          ? "border-cyan-500/30"
          : "border-slate-800"
      }`}
    >
      {/* Unified 3-Tab AI Command Deck Header (Underline Folder Tabs) */}
      <div className="px-3.5 bg-slate-950/60 border-b border-slate-800/80 rounded-t-xl flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-1 text-xs -mb-px">
          <button
            type="button"
            onClick={() => {
              setActiveDeckTab("brief");
              if (collapsed) setCollapsed(false);
            }}
            className={`inline-flex items-center gap-1.5 px-3 py-2.5 border-b-2 font-semibold transition ${
              activeDeckTab === "brief"
                ? "border-cyan-400 text-slate-100"
                : "border-transparent text-slate-400 hover:text-slate-200 hover:border-slate-700"
            }`}
          >
            <Sparkles className={`w-3.5 h-3.5 ${activeDeckTab === "brief" ? "text-cyan-400" : "text-slate-500"}`} />
            <span>Desk Brief</span>
            {brief && (
              <span
                className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold leading-none ${regimeBadge(
                  liveRegime
                )}`}
              >
                {liveRegime}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={() => {
              setActiveDeckTab("ranker");
              if (collapsed) setCollapsed(false);
            }}
            className={`inline-flex items-center gap-1.5 px-3 py-2.5 border-b-2 font-semibold transition ${
              activeDeckTab === "ranker"
                ? "border-indigo-400 text-slate-100"
                : "border-transparent text-slate-400 hover:text-slate-200 hover:border-slate-700"
            }`}
          >
            <ListOrdered className={`w-3.5 h-3.5 ${activeDeckTab === "ranker" ? "text-indigo-400" : "text-slate-500"}`} />
            <span>Deploy Ranker</span>
            {ranker?.ranked_picks?.[0] && (
              <span className="px-1.5 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/35 text-[9.5px] font-bold text-indigo-200 leading-none tabular-nums">
                #1 {ranker.ranked_picks[0].symbol}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={() => {
              setActiveDeckTab("sweep");
              if (collapsed) setCollapsed(false);
            }}
            className={`inline-flex items-center gap-1.5 px-3 py-2.5 border-b-2 font-semibold transition ${
              activeDeckTab === "sweep"
                ? "border-emerald-400 text-slate-100"
                : "border-transparent text-slate-400 hover:text-slate-200 hover:border-slate-700"
            }`}
          >
            <Cpu className={`w-3.5 h-3.5 ${activeDeckTab === "sweep" ? "text-emerald-400" : "text-slate-500"}`} />
            <span>Local Sweep</span>
            {localDigest && (
              <span className="px-1.5 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-[9.5px] font-mono text-emerald-300 leading-none tabular-nums">
                {localDigest.ticker_signals.length}
                {localDigest.generated_at ? ` · ${fmtShortTime(localDigest.generated_at)}` : ""}
              </span>
            )}
          </button>
        </div>

        {/* Context-Specific Actions */}
        <div className="flex flex-wrap items-center justify-end gap-1.5 py-2 shrink-0">
          {activeDeckTab === "brief" && (
            <>
              {error && (
                <span className="text-[11px] text-rose-400 max-w-[180px] truncate" title={error}>
                  {error}
                </span>
              )}
              {modelToggleButton}
              {!brief ? (
                <>
                  <button
                    type="button"
                    onClick={() => void handleGenerate(false)}
                    disabled={loading}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[11px] font-medium disabled:opacity-50 transition"
                  >
                    <Sparkles className={`w-3.5 h-3.5 ${busyAction === "generate" ? "animate-spin" : ""}`} />
                    {busyAction === "generate" ? "Generating..." : "Generate Brief"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleBriefAndRank("generate")}
                    disabled={loading}
                    title="Generate today's Morning Brief and immediately run the AI Deploy Ranker"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 text-[11px] font-semibold disabled:opacity-50 transition"
                  >
                    <Sparkles
                      className={`w-3.5 h-3.5 ${
                        busyAction === "chain_brief" || busyAction === "chain_rank" ? "animate-spin" : ""
                      }`}
                    />
                    {busyAction === "chain_brief"
                      ? "1/2 Brief..."
                      : busyAction === "chain_rank"
                      ? "2/2 Rank..."
                      : "Brief + Rank"}
                  </button>
                </>
              ) : (
                <div className="relative flex items-center" ref={moreMenuRef}>
                  <button
                    type="button"
                    onClick={() => void handleUpdate()}
                    disabled={loading}
                    title="Append an intraday check-in using live tape, Portfolio P&L, Antechamber & Tactical Outlook"
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-l-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-[11px] font-semibold text-cyan-200 disabled:opacity-50 transition"
                  >
                    <Plus
                      className={`w-3.5 h-3.5 ${
                        busyAction === "update" || busyAction === "chain_brief" || busyAction === "chain_rank" || busyAction === "rebuild"
                          ? "animate-spin"
                          : ""
                      }`}
                    />
                    {busyAction === "update"
                      ? "Checking In..."
                      : busyAction === "chain_brief"
                      ? "1/2 Brief..."
                      : busyAction === "chain_rank"
                      ? "2/2 Rank..."
                      : busyAction === "rebuild"
                      ? "Rebuilding..."
                      : "Check-In"}
                  </button>
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => setMoreMenuOpen((v) => !v)}
                    title="More brief actions"
                    aria-label="More brief actions"
                    aria-expanded={moreMenuOpen}
                    className="inline-flex items-center px-1.5 py-1 rounded-r-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-l-0 border-cyan-500/45 text-cyan-200 disabled:opacity-50 transition"
                  >
                    <ChevronDown className="w-3.5 h-3.5" />
                  </button>
                  {moreMenuOpen && (
                    <div className="absolute right-0 top-full mt-1.5 w-60 rounded-xl bg-slate-950 border border-slate-700/90 shadow-2xl p-1 z-30">
                      <button
                        type="button"
                        onClick={() => {
                          setMoreMenuOpen(false);
                          void handleBriefAndRank("update");
                        }}
                        className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-slate-800/80 transition flex items-start gap-2"
                      >
                        <Sparkles className="w-3.5 h-3.5 text-cyan-400 mt-0.5 shrink-0" />
                        <div className="min-w-0">
                          <div className="text-[11px] font-semibold text-slate-100">Check-In + Re-Rank</div>
                          <div className="text-[10px] text-slate-400 leading-tight mt-0.5">
                            Append check-in &amp; refresh Deploy Ranker
                          </div>
                        </div>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setMoreMenuOpen(false);
                          void handleGenerate(true);
                        }}
                        className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-slate-800/80 transition flex items-start gap-2"
                      >
                        <RefreshCw className="w-3.5 h-3.5 text-slate-400 mt-0.5 shrink-0" />
                        <div className="min-w-0">
                          <div className="text-[11px] font-semibold text-slate-100">Rebuild Baseline</div>
                          <div className="text-[10px] text-slate-400 leading-tight mt-0.5">
                            Regenerate today&apos;s morning baseline from scratch
                          </div>
                        </div>
                      </button>
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          {activeDeckTab === "ranker" && (
            <>
              {modelToggleButton}
              <button
                type="button"
                onClick={() => void handleRunRankerOnly()}
                disabled={loading}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-indigo-500/20 hover:bg-indigo-500/30 border border-indigo-500/45 text-indigo-200 text-[11px] font-semibold disabled:opacity-50 transition"
              >
                <RefreshCw className={`w-3 h-3 ${busyAction === "rank_only" ? "animate-spin" : ""}`} />
                {busyAction === "rank_only" ? "Ranking..." : ranker ? "Re-Rank" : "Run Ranker"}
              </button>
              {onOpenPreBuyRanker && (
                <button
                  type="button"
                  onClick={onOpenPreBuyRanker}
                  className="inline-flex items-center gap-1 px-2 py-1 text-[11px] font-semibold text-cyan-300 hover:text-cyan-200 transition"
                >
                  Full <ArrowRight className="w-3 h-3" />
                </button>
              )}
            </>
          )}

          {activeDeckTab === "sweep" && onRunLocalDigest && (
            <button
              type="button"
              disabled={localDigestLoading}
              onClick={onRunLocalDigest}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-[11px] font-semibold text-emerald-300 disabled:opacity-50 transition"
            >
              <Cpu className={`w-3.5 h-3.5 ${localDigestLoading ? "animate-spin" : ""}`} />
              {localDigestLoading ? "Sweeping..." : localDigest ? "Refresh Sweep" : "Run Sweep"}
            </button>
          )}

          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300"
            title={collapsed ? "Expand AI Command Deck" : "Collapse AI Command Deck"}
          >
            {collapsed ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {/* Tab Body */}
      {!collapsed && (
        <div className="p-4 space-y-3">
          {/* TAB 1: DESK BRIEF */}
          {activeDeckTab === "brief" && (
            !brief ? (
              <div className="py-4 px-2 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-400">
                <div>
                  <div className="font-semibold text-slate-200">No Desk Brief generated yet today</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    Generate a morning baseline + intraday check-ins tied to your Portfolio, Antechamber queue &amp; 2–5D Tactical tape.
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => void handleGenerate(false)}
                    disabled={loading}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100 font-semibold disabled:opacity-50"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                    Generate Brief
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleBriefAndRank("generate")}
                    disabled={loading}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 font-semibold disabled:opacity-50"
                  >
                    Brief + Rank
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="space-y-0.5 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded border text-[10px] font-bold ${regimeBadge(
                          liveRegime
                        )}`}
                      >
                        {shifted ? `${brief.regime} → ${liveRegime}` : liveRegime}
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                        <Clock className="w-3 h-3 text-slate-500" />
                        {latestUpdate
                          ? `${latestUpdate.session_label} · +${updates.length} · ${fmtShortTime(liveTime)}`
                          : `${brief.session_label || "Morning"} · ${fmtShortTime(liveTime)}`}
                      </span>
                      {isLocalModelName(latestModel) && (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[10px] font-semibold text-emerald-300">
                          Local
                        </span>
                      )}
                    </div>
                    <h2 className="text-sm font-bold text-slate-100">{cleanBriefText(liveHeadline)}</h2>
                  </div>
                </div>

                {latestUpdate ? (
                  <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/[0.04] p-3.5 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
                          {latestUpdate.session_label} Check-In · {fmtShortTime(latestUpdate.generated_at)}
                        </span>
                        {isLocalModelName(latestUpdate.model_used) && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[10px] font-semibold text-emerald-300">
                            Local GPU
                          </span>
                        )}
                      </div>
                      <SnapshotChips
                        snapshot={latestUpdate.snapshot}
                        deltas={latestUpdate.deltas_vs_baseline}
                        timeLabel={fmtShortTime(latestUpdate.generated_at)}
                      />
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div className="space-y-1.5">
                        <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
                          What to Do Now
                        </div>
                        {latestUpdate.action_calls.length > 0 ? (
                          <ActionCallsList
                            calls={latestUpdate.action_calls}
                            onSelectStock={onSelectStock}
                          />
                        ) : (
                          <div className="text-xs text-slate-400 italic">
                            No urgent trade actions flagged for this check-in.
                          </div>
                        )}
                      </div>

                      <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-1.5">
                        <div className="text-[11px] font-bold uppercase tracking-wider text-cyan-400">
                          What Shifted
                        </div>
                        <ul className="space-y-1 text-xs text-slate-200 list-disc pl-4">
                          {latestUpdate.what_changed.map((item, idx) => (
                            <li key={idx}>{cleanBriefText(item)}</li>
                          ))}
                        </ul>
                        <TickerPills
                          tickers={latestUpdate.featured_tickers}
                          label="Focus:"
                          onSelectStock={onSelectStock}
                        />
                      </div>
                    </div>
                  </div>
                ) : (
                  (baselineActions.length > 0 || brief.portfolio_pulse) && (
                    <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/[0.04] p-3.5 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
                          What to Do Now &amp; Book Pulse
                        </span>
                        <SnapshotChips
                          snapshot={brief.baseline_snapshot}
                          timeLabel={fmtShortTime(brief.generated_at)}
                        />
                      </div>
                      {brief.portfolio_pulse && (
                        <p className="text-xs text-slate-200 leading-relaxed">{brief.portfolio_pulse}</p>
                      )}
                      <ActionCallsList calls={baselineActions} onSelectStock={onSelectStock} />
                    </div>
                  )
                )}

                {earlierUpdates.length > 0 && (
                  <div className="border border-slate-800 rounded-lg bg-slate-900/40">
                    <button
                      type="button"
                      onClick={() => setShowHistory((s) => !s)}
                      className="w-full flex items-center justify-between px-3 py-2 text-left text-[11px] font-semibold text-slate-300 hover:text-slate-100"
                    >
                      <span className="inline-flex items-center gap-1.5">
                        {showHistory ? (
                          <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                        ) : (
                          <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
                        )}
                        Earlier Today ({earlierUpdates.length} check-in{earlierUpdates.length > 1 ? "s" : ""})
                      </span>
                      <span className="text-[10px] text-slate-500">Timeline</span>
                    </button>
                    {showHistory && (
                      <div className="border-t border-slate-800 p-3 space-y-2.5">
                        {earlierUpdates.map((upd) => (
                          <div
                            key={upd.id}
                            className="rounded-lg border border-slate-800/90 bg-slate-950/60 p-2.5 space-y-1.5"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-2">
                                <span className="text-[10px] font-bold uppercase tracking-wider text-cyan-400">
                                  {upd.session_label} · {fmtShortTime(upd.generated_at)}
                                </span>
                                <span
                                  className={`px-1.5 py-0.5 rounded border text-[9px] font-bold ${regimeBadge(
                                    upd.regime
                                  )}`}
                                >
                                  {upd.regime}
                                </span>
                              </div>
                              <SnapshotChips
                                snapshot={upd.snapshot}
                                deltas={upd.deltas_vs_baseline}
                                timeLabel={fmtShortTime(upd.generated_at)}
                              />
                            </div>
                            <div className="text-xs font-semibold text-slate-200">{upd.headline}</div>
                            {upd.what_changed.length > 0 && (
                              <ul className="space-y-0.5 text-[11px] text-slate-300 list-disc pl-4">
                                {upd.what_changed.map((w, i) => (
                                  <li key={i}>{w}</li>
                                ))}
                              </ul>
                            )}
                            {upd.action_calls.length > 0 && (
                              <ActionCallsList calls={upd.action_calls} onSelectStock={onSelectStock} />
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {latestUpdate ? (
                  <div className="border border-slate-800 rounded-lg bg-slate-900/40">
                    <button
                      type="button"
                      onClick={() => setShowBaseline((s) => !s)}
                      className="w-full flex items-center justify-between px-3 py-2 text-left text-[11px] font-semibold text-slate-300 hover:text-slate-100"
                    >
                      <span className="inline-flex items-center gap-1.5">
                        {showBaseline ? (
                          <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                        ) : (
                          <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
                        )}
                        Morning Baseline · {brief.session_label || "Morning"} ·{" "}
                        {fmtShortTime(brief.generated_at)} · {brief.regime}
                      </span>
                      <span className="text-[10px] text-slate-500">Full Thesis</span>
                    </button>
                    {showBaseline && (
                      <div className="border-t border-slate-800 p-3">{renderMorningBaselineBody()}</div>
                    )}
                  </div>
                ) : (
                  renderMorningBaselineBody()
                )}
              </div>
            )
          )}

          {/* TAB 2: DEPLOY RANKER (Synced with Antechamber AI Ranker) */}
          {activeDeckTab === "ranker" && (
            <div className="space-y-3">
              {rankerError && (
                <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-lg px-3 py-2">
                  {rankerError}
                </div>
              )}

              {!ranker || ranker.ranked_picks.length === 0 ? (
                <div className="py-4 px-2 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-400">
                  <div>
                    <div className="font-semibold text-slate-200">No cached Deploy Ranker run yet</div>
                    <div className="text-[11px] text-slate-400 mt-0.5">
                      Rank your Antechamber candidates (and optional Portfolio adds) with dollar sizing &amp; live macro posture.
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() => void handleRunRankerOnly()}
                      disabled={loading}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-500/20 hover:bg-indigo-500/30 border border-indigo-500/45 text-indigo-200 font-semibold disabled:opacity-50"
                    >
                      <ListOrdered className="w-3.5 h-3.5" />
                      Run Deploy Ranker
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleBriefAndRank(brief ? "update" : "generate")}
                      disabled={loading}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold disabled:opacity-50"
                    >
                      Brief + Rank
                    </button>
                  </div>
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <RankerFreshnessBadges ranker={ranker} />
                      {ranker.tactical_regime && (
                        <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-400 tabular-nums">
                          2–5D: {ranker.tactical_regime}
                          {ranker.tactical_score != null
                            ? ` (${ranker.tactical_score > 0 ? "+" : ""}${ranker.tactical_score})`
                            : ""}
                        </span>
                      )}
                    </div>
                    {onOpenPreBuyRanker && (
                      <button
                        type="button"
                        onClick={onOpenPreBuyRanker}
                        className="inline-flex items-center gap-1 text-[11px] font-semibold text-cyan-300 hover:text-cyan-200"
                      >
                        Open Full Antechamber Ranker <ArrowRight className="w-3 h-3" />
                      </button>
                    )}
                  </div>

                  {ranker.cash_plan && (
                    <div className="rounded-lg bg-emerald-500/[0.06] border border-emerald-500/30 px-3 py-2 text-xs text-emerald-200/95 leading-snug">
                      <strong className="text-emerald-300">Cash Plan:</strong> {ranker.cash_plan}
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
                    {ranker.ranked_picks.slice(0, 8).map((pick) => (
                      <div
                        key={pick.symbol}
                        role="button"
                        tabIndex={0}
                        onClick={() => onSelectStock(pick.symbol)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onSelectStock(pick.symbol);
                          }
                        }}
                        className="rounded-lg bg-slate-950/70 hover:bg-slate-900 border border-slate-800 hover:border-cyan-500/40 p-2.5 space-y-1.5 cursor-pointer transition text-left"
                      >
                        <div className="flex items-center justify-between gap-1.5">
                          <div className="flex items-center gap-1 min-w-0">
                            <span className="text-[10px] font-bold text-slate-400 tabular-nums">
                              #{pick.rank}
                            </span>
                            <span className="text-xs font-bold text-cyan-300">{pick.symbol}</span>
                            {pick.in_portfolio && (
                              <span className="px-1 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/35 text-[8.5px] font-semibold text-indigo-200">
                                HELD
                              </span>
                            )}
                          </div>
                          <span
                            className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold shrink-0 ${rankerActionBadgeCls(
                              pick.action
                            )}`}
                          >
                            {shortRankerAction(pick.action)}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-1 text-[10.5px] tabular-nums">
                          <span className="text-slate-200 font-semibold">
                            {pick.suggested_allocation != null && pick.suggested_allocation > 0
                              ? `$${pick.suggested_allocation.toLocaleString("en-US", {
                                  maximumFractionDigits: 0,
                                })}`
                              : "—"}
                          </span>
                          <RankerDeltaBadges pick={pick} />
                        </div>

                        <div className="text-[11px] text-slate-400 line-clamp-2 leading-snug">
                          {pick.rationale}
                        </div>
                        {pick.risk_flag && (
                          <div className="text-[10px] text-amber-300/90 truncate" title={pick.risk_flag}>
                            ⚠ {pick.risk_flag}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 3: LOCAL WATCHLIST SWEEP */}
          {activeDeckTab === "sweep" && (
            <div className="space-y-3">
              {localDigestError && (
                <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
                  {localDigestError}
                </div>
              )}

              {!localDigest ? (
                <div className="py-4 px-2 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-400">
                  <div>
                    <div className="font-semibold text-slate-200">No local GPU sweep cached yet</div>
                    <div className="text-[11px] text-slate-400 mt-0.5">
                      Scan watchlist quant scores, earnings &amp; cached SEC filings strictly on your local GPU.
                    </div>
                  </div>
                  {onRunLocalDigest && (
                    <button
                      type="button"
                      disabled={localDigestLoading}
                      onClick={onRunLocalDigest}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 font-semibold disabled:opacity-50"
                    >
                      <Cpu className={`w-3.5 h-3.5 ${localDigestLoading ? "animate-spin" : ""}`} />
                      {localDigestLoading ? "Sweeping..." : "Run Sweep"}
                    </button>
                  )}
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[10px] font-mono text-emerald-300">
                          {localDigest.tickers_scanned} scanned · {localDigest.model_used}
                        </span>
                        {localDigest.generated_at && (
                          <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                            <Clock className="w-3 h-3 text-slate-500" />
                            {fmtShortTime(localDigest.generated_at)}
                          </span>
                        )}
                      </div>
                      <div className="text-sm font-bold text-slate-100">{localDigest.headline}</div>
                    </div>
                  </div>

                  {localDigest.ticker_signals.length > 0 && (
                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2">
                      {localDigest.ticker_signals.slice(0, 8).map((sig) => (
                        <button
                          key={sig.symbol}
                          type="button"
                          onClick={() => onSelectStock(sig.symbol)}
                          className="text-left bg-slate-950/60 hover:bg-slate-900 border border-slate-800 hover:border-emerald-500/40 rounded-lg p-2.5 space-y-1 transition"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-bold text-cyan-300">{sig.symbol}</span>
                            <span
                              className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${stanceBadge(
                                sig.stance
                              )}`}
                            >
                              {sig.stance}
                            </span>
                          </div>
                          {sig.catalyst && (
                            <div className="text-[11px] text-emerald-300/90 truncate">{sig.catalyst}</div>
                          )}
                          <div className="text-[11px] text-slate-400 line-clamp-2">{sig.summary}</div>
                          {sig.risk_flag && (
                            <div className="text-[10px] text-amber-300/90 truncate">Risk: {sig.risk_flag}</div>
                          )}
                        </button>
                      ))}
                    </div>
                  )}

                  {localDigest.top_action_items.length > 0 && (
                    <div className="flex flex-wrap gap-2 text-[11px] text-slate-300 pt-1">
                      {localDigest.top_action_items.map((item, idx) => (
                        <span
                          key={idx}
                          className="px-2.5 py-1 rounded-md bg-slate-950/70 border border-slate-800"
                        >
                          • {item}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
