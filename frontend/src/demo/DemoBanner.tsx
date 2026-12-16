import React from "react";
import { ExternalLink, Monitor, RotateCcw, Sparkles } from "lucide-react";
import { resetDemoState } from "./isDemo";

interface Props {
  compact?: boolean;
  onNavigateHash: (hash: string) => void;
}

export const DemoBanner: React.FC<Props> = ({ compact = false, onNavigateHash }) => {
  return (
    <div className="shrink-0 border-b border-cyan-500/20 bg-gradient-to-r from-[#091426] via-[#0e1b33] to-[#091426] px-4 py-1.5 text-xs text-slate-200 flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2 min-w-0">
        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/35 text-cyan-300 font-bold tracking-wide text-[10px] shrink-0">
          <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse" />
          INTERACTIVE DEMO
        </span>
        {!compact && (
          <span className="text-slate-400 truncate">
            Synthetic sample data · Edits persist locally in your browser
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
        {!compact && (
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
        <a
          href="https://github.com/dkokoska/credenza"
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-800/80 hover:bg-slate-700 border border-slate-700 text-cyan-200 transition"
        >
          GitHub
          <ExternalLink className="w-3 h-3" />
        </a>
      </div>
    </div>
  );
};
