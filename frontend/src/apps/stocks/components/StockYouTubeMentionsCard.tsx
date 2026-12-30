import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ExternalLink, Loader2, Sparkles, Youtube } from "lucide-react";
import { api } from "../api";
import type { YouTubeAnalysis, YouTubeConsensusResponse } from "../types";

interface Props {
  symbol: string;
  mentions: YouTubeAnalysis[];
}

type WindowOpt = 7 | 14 | 30 | 0;
type StanceOpt = "all" | "Bullish" | "Bearish" | "Neutral";

function videoTimestamp(yt: YouTubeAnalysis): number {
  const raw = yt.published_at || yt.analyzed_at || "";
  const ts = Date.parse(raw);
  return Number.isFinite(ts) ? ts : 0;
}

export const StockYouTubeMentionsCard: React.FC<Props> = ({ symbol, mentions }) => {
  const [windowDays, setWindowDays] = useState<WindowOpt>(14);
  const [stanceFilter, setStanceFilter] = useState<StanceOpt>("all");
  const [showAll, setShowAll] = useState(false);
  const [consensus, setConsensus] = useState<YouTubeConsensusResponse | null>(null);
  const [synthLoading, setSynthLoading] = useState(false);
  const [synthError, setSynthError] = useState<string | null>(null);

  // Load cached 30d consensus (0 LLM cost) & pick a sensible default window on symbol change
  useEffect(() => {
    let active = true;
    setSynthError(null);
    setShowAll(false);
    setStanceFilter("all");
    const now = Date.now();
    const has14d = mentions.some((m) => now - videoTimestamp(m) <= 14 * 86400 * 1000);
    const has30d = mentions.some((m) => now - videoTimestamp(m) <= 30 * 86400 * 1000);
    setWindowDays(has14d ? 14 : has30d ? 30 : 0);

    api
      .getYouTubeConsensus(symbol, 30)
      .then((res) => {
        if (active) setConsensus(res || null);
      })
      .catch(() => {
        if (active) setConsensus(null);
      });
    return () => {
      active = false;
    };
  }, [symbol, mentions]);

  const stats30d = useMemo(() => {
    const cutoff = Date.now() - 30 * 86400 * 1000;
    const recentSplit = Date.now() - 10 * 86400 * 1000;
    const in30 = mentions.filter((m) => videoTimestamp(m) >= cutoff);
    const total = in30.length;
    if (total === 0) return null;
    const bull = in30.filter((m) => m.stance === "Bullish").length;
    const bear = in30.filter((m) => m.stance === "Bearish").length;
    const neut = total - bull - bear;
    const rec = in30.filter((m) => videoTimestamp(m) >= recentSplit);
    const ear = in30.filter((m) => videoTimestamp(m) < recentSplit);
    const recBull = rec.length > 0 ? (rec.filter((m) => m.stance === "Bullish").length / rec.length) * 100 : null;
    const earBull = ear.length > 0 ? (ear.filter((m) => m.stance === "Bullish").length / ear.length) * 100 : null;
    let trend: "Improving" | "Cooling" | "Stable" = "Stable";
    if (recBull != null && earBull != null) {
      if (recBull - earBull >= 12) trend = "Improving";
      else if (recBull - earBull <= -12) trend = "Cooling";
    }
    return {
      total,
      bullPct: Math.round((bull / total) * 100),
      neutPct: Math.round((neut / total) * 100),
      bearPct: Math.round((bear / total) * 100),
      trend,
    };
  }, [mentions]);

  const filtered = useMemo(() => {
    const now = Date.now();
    const cutoff = windowDays > 0 ? now - windowDays * 86400 * 1000 : 0;
    return mentions
      .filter((m) => (cutoff > 0 ? videoTimestamp(m) >= cutoff : true))
      .filter((m) => (stanceFilter === "all" ? true : m.stance === stanceFilter))
      .sort((a, b) => videoTimestamp(b) - videoTimestamp(a));
  }, [mentions, stanceFilter, windowDays]);

  const visible = useMemo(
    () => (showAll ? filtered : filtered.slice(0, 6)),
    [filtered, showAll]
  );

  const handleSynthesize = useCallback(async () => {
    setSynthLoading(true);
    setSynthError(null);
    try {
      const res = await api.synthesizeYouTubeConsensus(symbol, {
        days: 30,
        force_refresh: Boolean(consensus),
      });
      setConsensus(res);
    } catch (err) {
      setSynthError(err instanceof Error ? err.message : "Failed to synthesize 30d video trends");
    } finally {
      setSynthLoading(false);
    }
  }, [consensus, symbol]);

  if (mentions.length === 0) return null;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      {/* Header + 30d Synthesize Button */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Youtube className="w-4 h-4 text-rose-400 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Analyzed YouTube Commentary ({mentions.length} total)
            </h3>
            <p className="text-[11px] text-slate-400">
              Auto-pruned after 90 days · Showing newest commentary first
            </p>
          </div>
        </div>
        {stats30d && (
          <button
            type="button"
            disabled={synthLoading}
            onClick={() => void handleSynthesize()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition"
          >
            {synthLoading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sparkles className="w-3.5 h-3.5" />
            )}
            {consensus ? "Refresh 30d Trends" : "Synthesize 30d Trends"}
          </button>
        )}
      </div>

      {/* 30d Objective Sentiment Bar */}
      {stats30d && (
        <div className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2 space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] tabular-nums">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-slate-200">
                30d Consensus ({stats30d.total} videos):
              </span>
              <span className="text-emerald-300 font-semibold">{stats30d.bullPct}% Bull</span>
              <span className="text-amber-300">{stats30d.neutPct}% Neut</span>
              <span className="text-rose-300 font-semibold">{stats30d.bearPct}% Bear</span>
            </div>
            <span
              className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${
                stats30d.trend === "Improving"
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                  : stats30d.trend === "Cooling"
                  ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                  : "bg-slate-800 border-slate-700 text-slate-300"
              }`}
              title="Compares last 10d bullish share against prior 20d"
            >
              {stats30d.trend === "Improving"
                ? "Trend: Improving ↑"
                : stats30d.trend === "Cooling"
                ? "Trend: Cooling ↓"
                : "Trend: Stable →"}
            </span>
          </div>
          <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden flex">
            <div className="bg-emerald-400" style={{ width: `${stats30d.bullPct}%` }} />
            <div className="bg-amber-400/80" style={{ width: `${stats30d.neutPct}%` }} />
            <div className="bg-rose-400" style={{ width: `${stats30d.bearPct}%` }} />
          </div>
        </div>
      )}

      {synthError && (
        <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-lg px-3 py-2">
          {synthError}
        </div>
      )}

      {/* AI 30d Trend Synthesis Rollup */}
      {consensus && (
        <div className="rounded-lg bg-cyan-500/[0.06] border border-cyan-500/30 p-3 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="font-semibold text-slate-100 leading-snug">{consensus.headline}</div>
            <span
              className={`px-1.5 py-0.5 rounded border text-[10px] font-bold shrink-0 ${
                consensus.sentiment_trend === "Improving"
                  ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-200"
                  : consensus.sentiment_trend === "Cooling"
                  ? "bg-rose-500/20 border-rose-500/40 text-rose-200"
                  : "bg-slate-800 border-slate-700 text-slate-300"
              }`}
            >
              {consensus.sentiment_trend}
            </span>
          </div>
          {consensus.trend_summary && (
            <p className="text-slate-300 leading-relaxed text-[11.5px]">{consensus.trend_summary}</p>
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-[11px]">
            {consensus.bull_themes.length > 0 && (
              <div className="space-y-1">
                <div className="text-[10px] uppercase tracking-wider font-bold text-emerald-300">
                  Bull Themes
                </div>
                <ul className="space-y-0.5 text-slate-300 list-disc list-inside">
                  {consensus.bull_themes.map((b, i) => (
                    <li key={i}>{b}</li>
                  ))}
                </ul>
              </div>
            )}
            {consensus.bear_themes.length > 0 && (
              <div className="space-y-1">
                <div className="text-[10px] uppercase tracking-wider font-bold text-rose-300">
                  Bear Risks
                </div>
                <ul className="space-y-0.5 text-slate-300 list-disc list-inside">
                  {consensus.bear_themes.map((b, i) => (
                    <li key={i}>{b}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
          {consensus.emerging_catalysts.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-cyan-500/20">
              <span className="text-[10px] uppercase font-bold text-cyan-300 mr-1">Emerging:</span>
              {consensus.emerging_catalysts.map((ec, i) => (
                <span
                  key={i}
                  className="px-1.5 py-0.5 rounded bg-slate-950/80 border border-slate-800 text-[10.5px] text-slate-200"
                >
                  {ec}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Window & Stance Filters */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex flex-wrap items-center gap-1.5">
          <div className="inline-flex rounded-md border border-slate-800 overflow-hidden">
            {([
              { v: 7 as WindowOpt, label: "7D" },
              { v: 14 as WindowOpt, label: "14D" },
              { v: 30 as WindowOpt, label: "30D" },
              { v: 0 as WindowOpt, label: "All" },
            ]).map((opt) => (
              <button
                key={opt.v}
                type="button"
                onClick={() => {
                  setWindowDays(opt.v);
                  setShowAll(false);
                }}
                className={`px-2 py-1 font-medium transition ${
                  windowDays === opt.v
                    ? "bg-cyan-500/20 text-cyan-300"
                    : "bg-slate-950 text-slate-400 hover:text-slate-200"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="inline-flex rounded-md border border-slate-800 overflow-hidden">
            {(["all", "Bullish", "Bearish", "Neutral"] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => {
                  setStanceFilter(st);
                  setShowAll(false);
                }}
                className={`px-2 py-1 font-medium transition ${
                  stanceFilter === st
                    ? "bg-slate-800 text-slate-100"
                    : "bg-slate-950 text-slate-400 hover:text-slate-200"
                }`}
              >
                {st === "all" ? "All" : st}
              </button>
            ))}
          </div>
        </div>
        <span className="text-slate-500 tabular-nums">
          Showing {visible.length} of {filtered.length}
        </span>
      </div>

      {/* Capped Video Grid */}
      {visible.length === 0 ? (
        <div className="text-xs text-slate-500 py-4 text-center border border-dashed border-slate-800 rounded-lg">
          No analyzed videos match the selected window and stance filter.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {visible.map((yt) => (
            <div
              key={yt.video_id}
              className="bg-slate-950/70 border border-slate-800 rounded-lg p-3.5 space-y-2"
            >
              <div className="flex items-center justify-between gap-2 text-[11px]">
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    className={`px-1.5 py-0.5 rounded border text-[10px] font-bold shrink-0 ${
                      yt.stance === "Bullish"
                        ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                        : yt.stance === "Bearish"
                        ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                        : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                    }`}
                  >
                    {yt.stance}
                  </span>
                  <span className="font-semibold text-rose-300 truncate">{yt.channel_name}</span>
                </div>
                <a
                  href={yt.video_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-slate-400 hover:text-cyan-300 shrink-0"
                >
                  Watch <ExternalLink className="w-3 h-3" />
                </a>
              </div>
              <div className="text-xs font-semibold text-slate-100">{yt.title}</div>
              <p className="text-xs text-slate-400 leading-relaxed">{yt.summary}</p>
            </div>
          ))}
        </div>
      )}

      {filtered.length > 6 && (
        <div className="flex justify-center pt-1">
          <button
            type="button"
            onClick={() => setShowAll((v) => !v)}
            className="px-3 py-1 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-slate-300 hover:text-cyan-200 transition"
          >
            {showAll ? "Show fewer" : `Show all ${filtered.length} videos`}
          </button>
        </div>
      )}
    </div>
  );
};
