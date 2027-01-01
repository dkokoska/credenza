import React, { useEffect, useState } from "react";
import { ArrowRight, Brain, ShieldAlert, Sun, Volume2, X } from "lucide-react";
import { metisApi } from "../metis/api";
import type { MorningHuddleResponse } from "../metis/types";
import type { MetisController } from "../metis/useMetisController";

const DISMISS_KEY = "metis_huddle_dismissed_date_v1";

function toneDotCls(tone: string): string {
  if (tone === "rose") return "bg-rose-400";
  if (tone === "violet") return "bg-violet-400";
  if (tone === "emerald") return "bg-emerald-400";
  if (tone === "amber") return "bg-[#d4a853]";
  return "bg-[#38bdf8]";
}

interface Props {
  controller: MetisController;
  onNavigateMain?: (hash: string) => void;
  onOpenMnemosyne: () => void;
  onPrefillChat: (text: string) => void;
}

export const MetisMorningHuddleCard: React.FC<Props> = ({
  controller,
  onNavigateMain,
  onOpenMnemosyne,
  onPrefillChat,
}) => {
  const [huddle, setHuddle] = useState<MorningHuddleResponse | null>(null);
  const [dismissedDate, setDismissedDate] = useState<string>(() => {
    try {
      return localStorage.getItem(DISMISS_KEY) || "";
    } catch {
      return "";
    }
  });

  useEffect(() => {
    let active = true;
    metisApi
      .getMnemosyneHuddle()
      .then((res) => {
        if (active) setHuddle(res);
      })
      .catch(() => {
        // Non-fatal welcome card
      });
    return () => {
      active = false;
    };
  }, []);

  if (!huddle || !Array.isArray(huddle.bullets) || huddle.bullets.length === 0) return null;

  const isDismissed = dismissedDate === huddle.date_et;

  if (isDismissed) {
    return (
      <div className="flex justify-center">
        <button
          type="button"
          onClick={() => {
            setDismissedDate("");
            try {
              localStorage.removeItem(DISMISS_KEY);
            } catch {
              // ignore storage errors
            }
          }}
          className="inline-flex items-center gap-1.5 rounded-full border border-[#d4a853]/30 bg-[#d4a853]/10 px-3 py-1 text-xs font-semibold text-[#fde68a] hover:border-[#d4a853]/55 transition"
        >
          <Sun className="w-3.5 h-3.5" />
          Show Morning Huddle ({huddle.bullets.length})
        </button>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-[#d4a853]/30 bg-[#091122]/90 p-4 space-y-3 shadow-lg">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Sun className="w-4 h-4 text-[#d4a853] shrink-0" />
          <span className="text-xs font-bold uppercase tracking-[0.12em] text-[#fde68a]">
            60s Morning Huddle
          </span>
          <span className="text-[11px] text-slate-400 tabular-nums">{huddle.date_et}</span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => {
              try {
                controller.speakText?.(huddle.spoken_script);
              } catch {
                // ignore tts errors
              }
            }}
            title="Play 60-second spoken huddle"
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-700/90 bg-slate-900/90 hover:border-[#d4a853]/50 px-2.5 py-1 text-xs font-semibold text-amber-200 transition"
          >
            <Volume2 className="w-3.5 h-3.5" />
            Speak
          </button>
          <button
            type="button"
            onClick={() => {
              setDismissedDate(huddle.date_et);
              try {
                localStorage.setItem(DISMISS_KEY, huddle.date_et);
              } catch {
                // ignore storage errors
              }
            }}
            title="Hide huddle for today"
            aria-label="Hide huddle for today"
            className="rounded-md p-1 text-slate-500 hover:bg-slate-800 hover:text-slate-200 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      <div className="divide-y divide-slate-800/70">
        {huddle.bullets.map((b) => (
          <button
            key={b.id}
            type="button"
            onClick={() => b.action_hash && onNavigateMain?.(b.action_hash)}
            className="w-full py-2.5 flex items-center justify-between gap-2.5 text-left hover:bg-slate-800/40 rounded px-1.5 -mx-1.5 transition group"
          >
            <div className="flex items-center gap-2.5 min-w-0 text-sm">
              <span className={`w-2 h-2 rounded-full shrink-0 ${toneDotCls(b.tone)}`} />
              <span className="font-semibold text-slate-100 shrink-0">{b.label}:</span>
              <span className="text-slate-300 truncate">{b.detail}</span>
            </div>
            <ArrowRight className="w-3.5 h-3.5 text-slate-500 group-hover:text-cyan-300 shrink-0 transition" />
          </button>
        ))}
      </div>

      <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-xs">
        <button
          type="button"
          onClick={() => onPrefillChat("/challenge ")}
          className="inline-flex items-center gap-1.5 font-semibold text-rose-200/90 hover:text-rose-100 transition"
        >
          <ShieldAlert className="w-3.5 h-3.5" />
          Challenge a Thesis
        </button>
        <button
          type="button"
          onClick={onOpenMnemosyne}
          className="inline-flex items-center gap-1.5 font-semibold text-[#38bdf8]/90 hover:text-cyan-200 transition"
        >
          <Brain className="w-3.5 h-3.5" />
          Open Mnemosyne
        </button>
      </div>
    </div>
  );
};
