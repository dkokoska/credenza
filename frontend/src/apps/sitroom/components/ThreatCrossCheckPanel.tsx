import React from "react";
import { Activity, ExternalLink, Globe, Newspaper, RefreshCw, ShieldCheck, TrendingUp } from "lucide-react";
import { alertBadgeStyle, crossCheckVerdictStyle, formatRelativeTime } from "../api";
import type { ThreatCrossCheckResponse } from "../types";

interface Props {
  data: ThreatCrossCheckResponse | null;
  loading?: boolean;
  rechecking?: boolean;
  onRecheck?: () => void;
}

function pillarIcon(key: string) {
  switch (key) {
    case "media":
      return <Newspaper className="w-3.5 h-3.5 text-cyan-400 shrink-0" />;
    case "polymarket":
      return <TrendingUp className="w-3.5 h-3.5 text-violet-400 shrink-0" />;
    case "markets":
      return <Activity className="w-3.5 h-3.5 text-emerald-400 shrink-0" />;
    default:
      return <Globe className="w-3.5 h-3.5 text-amber-400 shrink-0" />;
  }
}

function barColor(score: number | null | undefined, available: boolean): string {
  if (!available || score == null) return "bg-slate-700";
  if (score >= 78) return "bg-rose-500";
  if (score >= 58) return "bg-orange-400";
  if (score >= 38) return "bg-amber-400";
  return "bg-cyan-400";
}

export const ThreatCrossCheckPanel: React.FC<Props> = ({
  data,
  loading = false,
  rechecking = false,
  onRecheck,
}) => {
  if (!data) {
    if (!loading) return null;
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 text-xs text-slate-400">
        Cross-checking Threat Level against Crowd Odds, Market Stress &amp; External Benchmarks...
      </div>
    );
  }

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
      {/* Header Row */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-cyan-400 shrink-0" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Threat Gauge Cross-Check · {data.theater_name}
            </h3>
            <span
              className={`px-2 py-0.5 rounded-md border text-[10.5px] font-bold ${crossCheckVerdictStyle(
                data.verdict
              )}`}
            >
              {data.verdict_label}
            </span>
          </div>
          <p className="text-xs text-slate-400 leading-relaxed">{data.verdict_summary}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <div className="px-3 py-1.5 rounded-lg bg-slate-900/90 border border-slate-800 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">
              Calibrated vs Media
            </div>
            <div className="text-xs font-bold tabular-nums text-slate-100 mt-0.5">
              <span>{data.calibrated_score}</span>
              <span className="text-slate-500 font-normal"> vs </span>
              <span className="text-cyan-300">{data.media_score}</span>
              {data.spread != null && (
                <span
                  className={`ml-1.5 text-[11px] ${
                    data.spread >= 18
                      ? "text-cyan-300"
                      : data.spread <= -18
                      ? "text-amber-300"
                      : "text-emerald-300"
                  }`}
                >
                  ({data.spread >= 0 ? `+${data.spread}` : data.spread})
                </span>
              )}
            </div>
          </div>

          {onRecheck && (
            <button
              type="button"
              disabled={rechecking}
              onClick={onRecheck}
              title="Refresh live State Dept, ReliefWeb, GDACS & CISA KEV benchmarks"
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-slate-200 disabled:opacity-50 transition"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${rechecking ? "animate-spin text-cyan-400" : ""}`} />
              <span>{rechecking ? "Checking..." : "Re-Check"}</span>
            </button>
          )}
        </div>
      </div>

      {/* 4-Pillar Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
        {data.pillars.map((p) => {
          const pct = p.available && p.score != null ? Math.max(0, Math.min(100, p.score)) : 0;
          return (
            <div
              key={p.key}
              className="rounded-lg bg-slate-900/70 border border-slate-800 p-3 space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-200">
                  {pillarIcon(p.key)}
                  {p.label}
                </span>
                <span
                  className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold ${
                    p.available
                      ? alertBadgeStyle(p.level)
                      : "bg-slate-800 border-slate-700 text-slate-500"
                  }`}
                >
                  {p.available && p.score != null ? `${p.score}/100` : "N/A"}
                </span>
              </div>

              <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all ${barColor(p.score, p.available)}`}
                  style={{ width: `${pct}%` }}
                />
              </div>

              <div className="text-[11px] text-slate-400 line-clamp-2" title={p.detail}>
                {p.detail}
              </div>
            </div>
          );
        })}
      </div>

      {/* External Benchmark Sources Strip */}
      {data.external_sources.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-[11px]">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">
              Benchmarks:
            </span>
            {data.external_sources.map((src) => (
              <a
                key={src.id}
                href={src.url || "#"}
                target="_blank"
                rel="noopener noreferrer"
                title={src.summary}
                className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md border transition ${
                  src.available
                    ? "bg-slate-900/80 border-slate-700/80 text-slate-200 hover:border-cyan-500/45"
                    : "bg-slate-900/40 border-slate-800 text-slate-500"
                }`}
              >
                <span className="font-semibold">{src.name}</span>
                <span className="text-cyan-300 font-medium">{src.badge}</span>
                {src.url && <ExternalLink className="w-2.5 h-2.5 text-slate-500" />}
              </a>
            ))}
          </div>
          <span className="text-[10px] text-slate-500 shrink-0">
            Updated {formatRelativeTime(data.updated_at)}
          </span>
        </div>
      )}
    </div>
  );
};
