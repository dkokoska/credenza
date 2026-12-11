import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronUp, RefreshCw, Sparkles } from "lucide-react";
import { api } from "../api";
import type { MorningBriefResponse } from "../types";

interface Props {
  onSelectStock: (symbol: string) => void;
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

export const MorningBriefCard: React.FC<Props> = ({
  onSelectStock,
  collapsed: controlledCollapsed,
  onToggleCollapsed,
}) => {
  const [brief, setBrief] = useState<MorningBriefResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [internalCollapsed, setInternalCollapsed] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const collapsed = controlledCollapsed ?? internalCollapsed;
  const setCollapsed = (next: boolean | ((prev: boolean) => boolean)) => {
    const resolved = typeof next === "function" ? next(collapsed) : next;
    if (onToggleCollapsed) {
      if (resolved !== collapsed) onToggleCollapsed();
    } else {
      setInternalCollapsed(resolved);
    }
  };

  useEffect(() => {
    api
      .getCachedMorningBrief()
      .then((res) => {
        if (res) setBrief(res);
      })
      .catch(() => {});
  }, []);

  const handleGenerate = async (forceRefresh = false) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.generateMorningBrief(forceRefresh);
      setBrief(res);
      setCollapsed(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate morning brief");
    } finally {
      setLoading(false);
    }
  };

  if (!brief) {
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0 flex-1">
          <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
          <div className="min-w-0">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-100">
              AI Morning Brief
            </div>
            <div className="text-[11px] text-slate-400 truncate">
              Synthesize global markets, sentiment, news &amp; Strong Buy setups
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {error && <span className="text-xs text-rose-400">{error}</span>}
          <button
            type="button"
            onClick={() => handleGenerate(false)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition"
          >
            <Sparkles className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            {loading ? "Generating..." : "Generate Brief"}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-4 space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-1 min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
            <span className="text-xs font-bold uppercase tracking-wider text-cyan-300">
              AI Morning Brief
            </span>
            <span
              className={`px-2 py-0.5 rounded border text-[10px] font-bold ${regimeBadge(
                brief.regime
              )}`}
            >
              {brief.regime}
            </span>
            <span className="text-[11px] text-slate-500">
              {new Date(brief.generated_at).toLocaleTimeString()}
            </span>
          </div>
          <h2 className={`text-xs font-semibold text-slate-200 ${collapsed ? "truncate" : "text-sm font-bold text-slate-100"}`}>
            {brief.headline}
          </h2>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {error && <span className="text-xs text-rose-400">{error}</span>}
          <button
            type="button"
            onClick={() => handleGenerate(true)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-medium text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
            {loading ? "Refreshing..." : "Regenerate"}
          </button>
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300"
            title={collapsed ? "Expand brief" : "Collapse brief"}
          >
            {collapsed ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {!collapsed && (
        <>
          <p className="text-xs text-slate-300 leading-relaxed">{brief.macro_summary}</p>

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

          {brief.featured_tickers.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">
                Featured Tickers:
              </span>
              {brief.featured_tickers.map((sym) => (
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
          )}
        </>
      )}
    </div>
  );
};
