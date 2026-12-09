import React, { useState } from "react";
import { AlertTriangle, Check, Copy, RefreshCw, ShieldCheck } from "lucide-react";
import { alertBadgeStyle, formatRelativeTime } from "../api";
import type { GlobalBriefResponse } from "../types";

interface Props {
  brief: GlobalBriefResponse | null;
  hasGeminiKey: boolean;
  loading: boolean;
  error: string | null;
  intelUpdatedAt?: string | null;
  onGenerate: (force: boolean) => void;
}

export const GlobalBriefCard: React.FC<Props> = ({
  brief,
  hasGeminiKey,
  loading,
  error,
  intelUpdatedAt,
  onGenerate,
}) => {
  const [copied, setCopied] = useState(false);
  const intelMs = intelUpdatedAt ? Date.parse(intelUpdatedAt) : NaN;
  const genMs = brief?.generated_at ? Date.parse(brief.generated_at) : NaN;
  const hasNewerIntel =
    Boolean(brief) && Number.isFinite(intelMs) && Number.isFinite(genMs) && intelMs - genMs > 60_000;

  const handleCopyMarkdown = async () => {
    if (!brief) return;
    const lines = [
      `# ${brief.headline}`,
      `Posture: **${brief.overall_posture}** | Generated: ${brief.generated_at}`,
      "",
      brief.executive_summary,
      "",
      "## Theater Status",
      ...brief.theater_bullets.map((t) => `- **${t.theater} [${t.status}]**: ${t.summary}`),
      "",
      "## Top Escalation Risks",
      ...brief.top_escalation_risks.map((r) => `- ${r}`),
      "",
      "## Portfolio Action Notes",
      ...brief.portfolio_action_notes.map((p) => `- ${p}`),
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

  return (
    <div className="bg-[#0d1424] border border-amber-500/30 rounded-xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <ShieldCheck className="w-5 h-5 text-amber-400" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Global Morning Brief (&ldquo;PDB&rdquo; Synthesis)
            </h3>
            {brief ? (
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                <span>
                  Generated {formatRelativeTime(brief.generated_at)} · {brief.model}
                  {brief.cached ? " · cached" : ""}
                </span>
                {hasNewerIntel && (
                  <span className="px-1.5 py-0.2 rounded bg-amber-500/15 border border-amber-500/35 text-amber-300 text-[10px] font-medium">
                    Newer intel available
                  </span>
                )}
              </div>
            ) : (
              <p className="text-[11px] text-slate-400">
                Cross-theater intelligence rollup + Alpha portfolio risk brief
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {brief && (
            <>
              <span
                className={`px-2.5 py-0.5 rounded-md border text-[11px] font-bold ${alertBadgeStyle(
                  brief.overall_posture
                )}`}
              >
                POSTURE: {brief.overall_posture}
              </span>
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
            disabled={loading}
            onClick={() => onGenerate(Boolean(brief))}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 text-xs font-semibold disabled:opacity-50 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            {loading ? "Synthesizing PDB..." : brief ? "Regenerate Global Brief" : "Generate Global Brief"}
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
          {hasGeminiKey
            ? "Synthesizes active war zones (Iran/ME, Ukraine), flashpoint surges (Korea, Taiwan Strait, Red Sea), live market proxies, and your Alpha holdings into one executive brief."
            : "Add your Gemini API key in System Settings (#/system) to generate the Global Morning Brief."}
        </div>
      ) : (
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
                      className={`px-1.5 py-0.2 rounded border text-[9px] font-bold ${alertBadgeStyle(
                        tb.status
                      )}`}
                    >
                      {tb.status}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-400 leading-snug">{tb.summary}</p>
                </div>
              ))}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-3 space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-rose-300">
                Top Escalation Risks
              </div>
              <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                {brief.top_escalation_risks.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-3 space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                Portfolio Action Notes
              </div>
              <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                {brief.portfolio_action_notes.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-3 space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">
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
      )}
    </div>
  );
};
