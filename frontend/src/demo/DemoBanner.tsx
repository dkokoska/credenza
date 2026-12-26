import React from "react";
import { ExternalLink, Monitor, RotateCcw, Sparkles } from "lucide-react";
import { resetDemoState } from "./isDemo";

interface Props {
  compact?: boolean;
  onNavigateHash: (hash: string) => void;
}

export const DemoBanner: React.FC<Props> = ({ compact = false, onNavigateHash }) => {
  const isStandaloneAlpha = import.meta.env.VITE_ALPHA_STANDALONE === "true";
  const isStandaloneBriefcase = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
  const isStandalone = isStandaloneAlpha || isStandaloneBriefcase;
  return (
    <div className="shrink-0 border-b border-cyan-500/20 bg-gradient-to-r from-[#091426] via-[#0e1b33] to-[#091426] px-4 py-1.5 text-xs text-slate-200 flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2 min-w-0">
        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/35 text-cyan-300 font-bold tracking-wide text-[10px] shrink-0">
          <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse" />
          {isStandaloneAlpha ? "ALPHA DEMO" : isStandaloneBriefcase ? "BRIEFCASE DEMO" : "LIVE BROWSER DEMO"}
        </span>
        {!compact && (
          <span className="text-slate-300 truncate">
            {isStandaloneAlpha ? (
              <>
                Alpha runs locally in your browser (state saved to{" "}
                <code className="text-cyan-300 font-mono text-[11px]">localStorage</code>). Self-host{" "}
                <a
                  href="https://github.com/dkokoska/alpha-two"
                  target="_blank"
                  rel="noreferrer"
                  className="text-cyan-300 hover:text-cyan-200 underline underline-offset-2 font-semibold inline-flex items-center gap-0.5"
                >
                  dkokoska/alpha-two
                  <ExternalLink className="w-3 h-3" />
                </a>{" "}
                for SQLite persistence, Ollama/Gemini AI, and live market &amp; SEC feeds.
              </>
            ) : isStandaloneBriefcase ? (
              <>
                Briefcase runs locally in your browser (state saved to{" "}
                <code className="text-cyan-300 font-mono text-[11px]">localStorage</code>). Self-host{" "}
                <a
                  href="https://github.com/dkokoska/briefcase"
                  target="_blank"
                  rel="noreferrer"
                  className="text-cyan-300 hover:text-cyan-200 underline underline-offset-2 font-semibold inline-flex items-center gap-0.5"
                >
                  dkokoska/briefcase
                  <ExternalLink className="w-3 h-3" />
                </a>{" "}
                for SQLite persistence, Ollama/Gemini AI, and live OSINT &amp; telemetry feeds.
              </>
            ) : (
              <>
                All 9 apps run locally in your browser (progress saved to{" "}
                <code className="text-cyan-300 font-mono text-[11px]">localStorage</code>). Self-host{" "}
                <a
                  href="https://github.com/dkokoska/credenza"
                  target="_blank"
                  rel="noreferrer"
                  className="text-cyan-300 hover:text-cyan-200 underline underline-offset-2 font-semibold inline-flex items-center gap-0.5"
                >
                  dkokoska/credenza
                  <ExternalLink className="w-3 h-3" />
                </a>{" "}
                for SQLite persistence, Ollama/Gemini AI, live market/OSINT feeds &amp; local media/hardware control.
              </>
            )}
          </span>
        )}
      </div>

      <div className="flex items-center gap-1.5 flex-wrap">
        <button
          type="button"
          onClick={() => window.dispatchEvent(new CustomEvent("metis:toggle-drawer"))}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/35 text-violet-200 transition"
        >
          <Sparkles className="w-3 h-3" />
          Ask Metis
        </button>
        {!compact && !isStandalone && (
          <button
            type="button"
            onClick={() => onNavigateHash("#/companion")}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-800/80 hover:bg-slate-700 border border-slate-700 text-slate-200 transition"
          >
            <Monitor className="w-3 h-3" />
            Companion Deck
          </button>
        )}
        <button
          type="button"
          onClick={resetDemoState}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-800/80 hover:bg-slate-700 border border-slate-700 text-amber-200 transition"
          title="Restore all synthetic demo data back to defaults"
        >
          <RotateCcw className="w-3 h-3" />
          Reset Demo
        </button>
      </div>
    </div>
  );
};
