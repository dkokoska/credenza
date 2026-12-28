import React, { useState } from "react";
import { AlertTriangle, Check, Cloud, Copy, Cpu, Download, Printer, RefreshCw, Sparkles } from "lucide-react";
import { alertBadgeStyle, formatRelativeTime } from "../api";
import {
  buildSitRepFilename,
  downloadTextFile,
  formatSitRepMarkdown,
  printReportHtml,
} from "../exportBriefs";
import type { SitRepResponse, TheaterSummary } from "../types";

interface Props {
  theaterName: string;
  theaterSummary?: TheaterSummary | null;
  sitrep: SitRepResponse | null | undefined;
  hasGeminiKey: boolean;
  loading: boolean;
  error: string | null;
  intelUpdatedAt?: string | null;
  onGenerate: (force: boolean, localOnly: boolean) => void;
}

export const SitRepCard: React.FC<Props> = ({
  theaterName,
  theaterSummary = null,
  sitrep,
  hasGeminiKey,
  loading,
  error,
  intelUpdatedAt,
  onGenerate,
}) => {
  const [localOnly, setLocalOnly] = useState(false);
  const [copiedMd, setCopiedMd] = useState(false);
  const intelMs = intelUpdatedAt ? Date.parse(intelUpdatedAt) : NaN;
  const genMs = sitrep?.generated_at ? Date.parse(sitrep.generated_at) : NaN;
  const hasNewerIntel =
    Boolean(sitrep) && Number.isFinite(intelMs) && Number.isFinite(genMs) && intelMs - genMs > 60_000;

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Sparkles className="w-4 h-4 text-rose-400" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              AI Intelligence SitRep — {theaterName}
            </h3>
            {sitrep && (
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                <span>
                  Generated {formatRelativeTime(sitrep.generated_at)} · {sitrep.model}
                  {sitrep.cached ? " · cached" : ""}
                </span>
                {hasNewerIntel && (
                  <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-amber-300 text-[10px] font-medium">
                    Newer intel available
                  </span>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2">
          {sitrep && (
            <>
              <span
                className={`px-2.5 py-0.5 rounded-md border text-[11px] font-bold ${alertBadgeStyle(
                  sitrep.threat_level
                )}`}
              >
                {sitrep.threat_level}
              </span>
              <span className="px-2.5 py-0.5 rounded-md bg-slate-800 border border-slate-700 text-[11px] text-slate-300 font-medium">
                {sitrep.escalation_trajectory}
              </span>
              <button
                type="button"
                title="Copy SitRep as Markdown"
                onClick={() => {
                  const md = formatSitRepMarkdown(sitrep, theaterSummary);
                  navigator.clipboard?.writeText(md).then(() => {
                    setCopiedMd(true);
                    window.setTimeout(() => setCopiedMd(false), 1800);
                  }).catch(() => {});
                }}
                className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-200"
              >
                {copiedMd ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
              </button>
              <button
                type="button"
                title="Download SitRep Markdown (.md)"
                onClick={() =>
                  downloadTextFile(
                    buildSitRepFilename(sitrep.theater_name || theaterName),
                    formatSitRepMarkdown(sitrep, theaterSummary)
                  )
                }
                className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-200"
              >
                <Download className="w-3 h-3" />
                <span className="hidden sm:inline">.md</span>
              </button>
              <button
                type="button"
                title="Print / Save PDF"
                onClick={() =>
                  printReportHtml(
                    `${sitrep.theater_name || theaterName} SitRep`,
                    formatSitRepMarkdown(sitrep, theaterSummary)
                  )
                }
                className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-200"
              >
                <Printer className="w-3 h-3" />
              </button>
            </>
          )}

          <button
            type="button"
            disabled={loading}
            onClick={() => setLocalOnly((v) => !v)}
            title={
              localOnly
                ? "Using Local Gemma 4 GPU — click to switch to Gemini Cloud"
                : "Using Gemini Cloud — click to use Local Gemma 4 GPU"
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

          <button
            type="button"
            disabled={loading}
            onClick={() => onGenerate(Boolean(sitrep), localOnly)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-200 text-xs font-semibold disabled:opacity-50 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            {loading ? "Synthesizing..." : sitrep ? "Regenerate SitRep" : "Generate Daily SitRep"}
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {!sitrep ? (
        <div className="text-xs text-slate-400 bg-slate-900/60 border border-slate-800/80 rounded-lg p-4">
          {hasGeminiKey ? (
            <span>
              Click <strong>Generate Daily SitRep</strong> to synthesize latest GDELT events, OSINT
              dispatches, escalation surge metrics, and market transmission signals for {theaterName}.
            </span>
          ) : (
            <span>
              Add your Gemini API key in <strong>System Settings</strong> (
              <code className="px-1 py-0.5 rounded bg-slate-800 text-slate-200">#/system</code>) to
              enable AI Daily SitReps. Quantitative escalation timelines and live OSINT feeds
              remain active below.
            </span>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3.5 space-y-1.5">
            <div className="text-sm font-semibold text-slate-100">{sitrep.headline}</div>
            <p className="text-xs leading-relaxed text-slate-300">{sitrep.executive_summary}</p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-3 space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-cyan-300">
                Key Developments
              </div>
              <ul className="space-y-1.5 text-xs text-slate-300 list-disc pl-4">
                {sitrep.key_developments.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-3 space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">
                72h Watchouts &amp; Triggers
              </div>
              <ul className="space-y-1.5 text-xs text-slate-300 list-disc pl-4">
                {sitrep.watchouts_72h.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-3 space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                Market &amp; Supply Implications
              </div>
              <ul className="space-y-1.5 text-xs text-slate-300 list-disc pl-4">
                {sitrep.market_implications.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          </div>

          {sitrep.confidence_note && (
            <div className="text-[11px] text-slate-500 italic">{sitrep.confidence_note}</div>
          )}
        </div>
      )}
    </div>
  );
};
