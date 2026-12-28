import React, { useState } from "react";
import {
  AlertTriangle,
  Briefcase,
  Check,
  ChevronDown,
  ChevronRight,
  Cloud,
  Copy,
  Cpu,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
} from "lucide-react";
import { THEATER_LABELS, alertBadgeStyle, formatRelativeTime, statusDotClass, statusTextClass } from "../api";
import type { GlobalBriefResponse, PortfolioExposureItem } from "../types";

interface Props {
  brief: GlobalBriefResponse | null;
  hasGeminiKey: boolean;
  loading: boolean;
  updating?: boolean;
  error: string | null;
  intelUpdatedAt?: string | null;
  exposedHoldings?: PortfolioExposureItem[];
  alphaLocked?: boolean;
  standalone?: boolean;
  onGenerate: (force: boolean, localOnly: boolean) => void;
  onUpdate: (localOnly: boolean) => void;
  onNavigateHash?: (hash: string) => void;
}

export const GlobalBriefCard: React.FC<Props> = ({
  brief,
  hasGeminiKey,
  loading,
  updating = false,
  error,
  intelUpdatedAt,
  exposedHoldings = [],
  alphaLocked = false,
  standalone = false,
  onGenerate,
  onUpdate,
  onNavigateHash,
}) => {
  const isStandalone = standalone || import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
  const [copied, setCopied] = useState(false);
  const [localOnly, setLocalOnly] = useState(false);
  const [showHistory, setShowHistory] = useState(false);

  const busy = loading || updating;
  const updates = brief?.updates ?? [];
  const latestUpdate = updates.length > 0 ? updates[updates.length - 1] : null;
  const earlierUpdates = updates.length > 1 ? updates.slice(0, -1).reverse() : [];
  const liveHeadline = brief ? brief.current_headline || latestUpdate?.headline || brief.headline : "";
  const livePosture = brief
    ? brief.current_posture || latestUpdate?.overall_posture || brief.overall_posture
    : "ELEVATED";
  const liveTime = brief ? brief.last_updated_at || latestUpdate?.generated_at || brief.generated_at : null;
  const shifted = Boolean(brief && latestUpdate && livePosture !== brief.overall_posture);

  const intelMs = intelUpdatedAt ? Date.parse(intelUpdatedAt) : NaN;
  const genMs = liveTime ? Date.parse(liveTime) : NaN;
  const hasNewerIntel =
    Boolean(brief) && Number.isFinite(intelMs) && Number.isFinite(genMs) && intelMs - genMs > 60_000;

  const handleCopyMarkdown = async () => {
    if (!brief) return;
    const lines = [
      `# ${liveHeadline}`,
      `Posture: **${livePosture}** | Baseline: ${brief.generated_at} | Updates: ${updates.length}`,
      "",
      ...(latestUpdate
        ? [
            `## Latest Intraday Check-In (${latestUpdate.generated_at})`,
            ...latestUpdate.what_changed.map((w) => `- ${w}`),
            "### Action & Watch Next 6-12h",
            ...latestUpdate.action_watch.map((a) => `- ${a}`),
            "",
          ]
        : []),
      brief.executive_summary,
      "",
      "## Theater Status",
      ...brief.theater_bullets.map((t) => `- **${t.theater} [${t.status}]**: ${t.summary}`),
      "",
      "## Top Escalation Risks",
      ...brief.top_escalation_risks.map((r) => `- ${r}`),
      ...(brief.portfolio_action_notes.length > 0
        ? [
            "",
            `## ${isStandalone ? "Market & Exposure Notes" : "Portfolio Action Notes"}`,
            ...brief.portfolio_action_notes.map((p) => `- ${p}`),
          ]
        : []),
      "",
      "## Watch Next 24h",
      ...brief.watch_next_24h.map((w) => `- ${w}`),
    ].join("\n");
    try {
      await navigator.clipboard.writeText(lines);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard denial
    }
  };

  const renderBaselineBody = () => {
    if (!brief) return null;
    const hasPortfolioNotes = brief.portfolio_action_notes.length > 0;
    return (
      <div className="space-y-4">
        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3.5 space-y-1.5">
          <div className="text-sm font-semibold text-slate-100">{brief.headline}</div>
          <p className="text-xs text-slate-300 leading-relaxed">{brief.executive_summary}</p>
        </div>

        {brief.theater_bullets.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-2.5">
            {brief.theater_bullets.map((tb, i) => (
              <div
                key={i}
                className="bg-slate-900/50 border border-slate-800 rounded-lg p-2.5 space-y-1"
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[11px] font-semibold text-slate-200 truncate">
                    {tb.theater}
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 text-[9px] font-bold uppercase shrink-0 ${statusTextClass(
                      tb.status
                    )}`}
                  >
                    <span className={`w-1.5 h-1.5 rounded-full ${statusDotClass(tb.status)}`} />
                    {tb.status}
                  </span>
                </div>
                <p className="text-[11px] text-slate-400 leading-snug">{tb.summary}</p>
              </div>
            ))}
          </div>
        )}

        <div className={`grid grid-cols-1 ${hasPortfolioNotes ? "md:grid-cols-3" : "md:grid-cols-2"} gap-3`}>
          <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-3 space-y-1.5">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-rose-300/90">
              Top Escalation Risks
            </div>
            <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
              {brief.top_escalation_risks.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>

          {hasPortfolioNotes && (
            <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-3 space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300/90">
                {isStandalone ? "Market & Exposure Notes" : "Portfolio Action Notes"}
              </div>
              <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                {brief.portfolio_action_notes.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-3 space-y-1.5">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-cyan-300/90">
              Watch Next 24h
            </div>
            <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
              {brief.watch_next_24h.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <ShieldCheck className="w-5 h-5 text-cyan-400 shrink-0" />
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-slate-100">
              Our Abiding Planet
            </h3>
            {brief ? (
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                <span>
                  {latestUpdate
                    ? `Baseline ${formatRelativeTime(brief.generated_at)} · +${updates.length} update${updates.length > 1 ? "s" : ""} · Last ${formatRelativeTime(liveTime)}`
                    : `Generated ${formatRelativeTime(brief.generated_at)} · ${brief.model}`}
                </span>
                {hasNewerIntel && (
                  <span className="px-1.5 py-0.5 rounded bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 text-[10px] font-medium">
                    Newer intel available
                  </span>
                )}
              </div>
            ) : (
              <p className="text-[11px] text-slate-400">
                {isStandalone
                  ? "Cross-theater intelligence rollup & macro proxy risk brief"
                  : "Cross-theater intelligence rollup + Alpha portfolio risk brief"}
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {brief && (
            <>
              {shifted && (
                <span
                  className={`px-2.5 py-0.5 rounded-md border text-[11px] font-bold ${alertBadgeStyle(
                    livePosture
                  )}`}
                >
                  POSTURE: {brief.overall_posture} → {livePosture}
                </span>
              )}
              <button
                type="button"
                onClick={() => void handleCopyMarkdown()}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200"
              >
                {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                {copied ? "Copied" : "Copy Brief"}
              </button>
            </>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() => setLocalOnly((v) => !v)}
            title={
              localOnly
                ? "Using Local Gemma 4 GPU — click to switch to Gemini Cloud"
                : "Using Gemini Cloud — click to switch to Local Gemma 4 GPU"
            }
            className={`inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border text-[11px] font-medium transition disabled:opacity-50 ${
              localOnly
                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800"
            }`}
          >
            {localOnly ? <Cpu className="w-3 h-3" /> : <Cloud className="w-3 h-3 text-cyan-400" />}
            <span>{localOnly ? "Local" : "Cloud"}</span>
          </button>
          {brief && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onUpdate(localOnly)}
              title="Append an intraday delta check-in while keeping the Morning PDB baseline"
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition"
            >
              <Plus className={`w-3.5 h-3.5 ${updating ? "animate-spin" : ""}`} />
              {updating ? "Checking In..." : "Check-In"}
            </button>
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() => onGenerate(Boolean(brief), localOnly)}
            title={
              brief
                ? "Reset & rebuild Morning PDB baseline from scratch (clears today's check-ins)"
                : "Generate Global Morning Brief"
            }
            className={
              brief
                ? "inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-amber-500/15 border border-slate-700 hover:border-amber-500/40 text-slate-400 hover:text-amber-200 text-[11px] font-medium disabled:opacity-50 transition"
                : "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 text-xs font-semibold disabled:opacity-50 transition"
            }
          >
            {brief ? (
              <RotateCcw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
            ) : (
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            )}
            {loading ? (brief ? "Rebuilding..." : "Synthesizing PDB...") : brief ? "Reset Baseline" : "Generate Morning Brief"}
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {!brief ? (
        <div className="text-xs text-slate-400 bg-slate-900/60 border border-slate-800 rounded-lg p-3.5">
          {hasGeminiKey || localOnly
            ? isStandalone
              ? "Synthesizes active war zones, flashpoint surges, and live macro/commodity proxies into one executive brief."
              : "Synthesizes active war zones (Iran/ME, Ukraine), flashpoint surges (Korea, Taiwan Strait, Red Sea), live market proxies, and your Alpha holdings into one executive brief."
            : "Add your Gemini API key in System Settings (#/system) — or toggle Local GPU above — to generate the Global Morning Brief."}
        </div>
      ) : (
        <div className="space-y-3.5">
          {!isStandalone && !alphaLocked && exposedHoldings.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 rounded-lg bg-slate-900/60 border border-slate-800 px-3 py-2">
              <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-emerald-300 mr-1">
                <Briefcase className="w-3 h-3" /> Your Exposed Holdings:
              </span>
              {exposedHoldings.slice(0, 8).map((h) => (
                <button
                  key={h.symbol}
                  type="button"
                  onClick={() => onNavigateHash?.(`#/stock/${encodeURIComponent(h.symbol)}`)}
                  title={`${h.channel} (${h.sensitivity})`}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-950 hover:bg-slate-800 border border-cyan-500/35 text-[11px] text-cyan-300 font-semibold transition"
                >
                  <span>{h.symbol}</span>
                  <span className="text-[10px] text-slate-400 font-normal">{h.sensitivity}</span>
                </button>
              ))}
            </div>
          )}

          {latestUpdate ? (
            <div className="border border-slate-800 rounded-lg bg-slate-900/40">
              <div className="w-full flex items-center justify-between px-3 py-2 text-[11px] font-semibold text-slate-300">
                <span>
                  Morning PDB Baseline · {formatRelativeTime(brief.generated_at)} · {brief.overall_posture}
                </span>
                <span className="text-[10px] text-slate-500">Full Synthesis</span>
              </div>
              <div className="border-t border-slate-800 p-3">{renderBaselineBody()}</div>
            </div>
          ) : (
            renderBaselineBody()
          )}

          {latestUpdate && (
            <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/[0.04] p-3.5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
                    Latest Check-In · {formatRelativeTime(latestUpdate.generated_at)}
                  </span>
                  {latestUpdate.model && (
                    <span className="text-[10px] font-mono text-slate-400">{latestUpdate.model}</span>
                  )}
                </div>
                {latestUpdate.deltas_vs_baseline?.theater_score_deltas &&
                  Object.keys(latestUpdate.deltas_vs_baseline.theater_score_deltas).length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {Object.entries(latestUpdate.deltas_vs_baseline.theater_score_deltas)
                        .slice(0, 4)
                        .map(([tid, d]) => (
                          <span
                            key={tid}
                            className={`px-1.5 py-0.5 rounded border text-[10px] font-mono ${
                              d > 0
                                ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                : "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                            }`}
                          >
                            {THEATER_LABELS[tid] || tid} {d > 0 ? `+${d}` : d}
                          </span>
                        ))}
                    </div>
                  )}
              </div>

              <div className="text-sm font-semibold text-slate-100">{latestUpdate.headline}</div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-cyan-300">
                    What Changed
                  </div>
                  <ul className="space-y-1 text-xs text-slate-200 list-disc pl-4">
                    {latestUpdate.what_changed.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </div>

                <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                    Action &amp; Watch Next 6–12h
                  </div>
                  <ul className="space-y-1 text-xs text-slate-200 list-disc pl-4">
                    {latestUpdate.action_watch.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          )}

          {earlierUpdates.length > 0 && (
            <div className="border border-slate-800 rounded-lg bg-slate-900/40">
              <button
                type="button"
                onClick={() => setShowHistory((s) => !s)}
                className="w-full flex items-center justify-between px-3 py-2 text-left text-[11px] font-semibold text-slate-300 hover:text-slate-100"
              >
                <span className="inline-flex items-center gap-1.5">
                  {showHistory ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                  Earlier Check-Ins ({earlierUpdates.length})
                </span>
                <span className="text-[10px] text-slate-500">Timeline</span>
              </button>
              {showHistory && (
                <div className="border-t border-slate-800 p-3 space-y-2">
                  {earlierUpdates.map((upd) => (
                    <div key={upd.id} className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5 space-y-1">
                      <div className="flex items-center justify-between gap-2 text-[10px]">
                        <span className="text-cyan-300 font-semibold">{formatRelativeTime(upd.generated_at)}</span>
                        <span className={`px-1.5 py-0.5 rounded border font-bold ${alertBadgeStyle(upd.overall_posture)}`}>
                          {upd.overall_posture}
                        </span>
                      </div>
                      <div className="text-xs font-semibold text-slate-200">{upd.headline}</div>
                      <ul className="space-y-0.5 text-[11px] text-slate-400 list-disc pl-4">
                        {upd.what_changed.map((w, i) => (
                          <li key={i}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
