import React, { useState } from "react";
import {
  ArrowUpRight,
  Brain,
  Feather,
  Loader2,
  Scale,
  ShieldAlert,
  Sparkles,
  Volume2,
  VolumeX,
  Zap,
} from "lucide-react";
import type { MetisAmbientMood, MetisMoodDrop } from "../metis/types";
import type { MetisMoodEngine } from "../metis/useMetisMoodEngine";

interface Props {
  engine: MetisMoodEngine;
  onNavigateHash?: (hash: string) => void;
  onOpenDebateHash?: (hash: string) => void;
  compact?: boolean;
}

const MOOD_ITEMS: Array<{
  id: MetisAmbientMood;
  label: string;
  title: string;
  icon: React.ComponentType<{ className?: string }>;
  activeCls: string;
  borderCls: string;
  whisperCls: string;
}> = [
  {
    id: "lively",
    label: "Lively",
    title: "Lively — YouTube drops, stock moves & live alerts (~15m)",
    icon: Zap,
    activeCls: "bg-cyan-500/20 text-cyan-200 border-cyan-400/55",
    borderCls: "border-cyan-500/30",
    whisperCls: "text-cyan-100/90",
  },
  {
    id: "calm",
    label: "Calm",
    title: "Calm — Context-aware Stoic quotes & memory callbacks (~35m)",
    icon: Feather,
    activeCls: "bg-amber-500/20 text-amber-200 border-amber-400/55",
    borderCls: "border-amber-500/30",
    whisperCls: "text-amber-100/90",
  },
  {
    id: "war_room",
    label: "War",
    title: "War Room — Strict high-signal alerts only (~5m)",
    icon: ShieldAlert,
    activeCls: "bg-rose-500/20 text-rose-200 border-rose-400/55",
    borderCls: "border-rose-500/35",
    whisperCls: "text-rose-100/90",
  },
  {
    id: "socratic",
    label: "Socratic",
    title: "Socratic — Devil's-advocate thesis questions (~35m)",
    icon: Brain,
    activeCls: "bg-violet-500/20 text-violet-200 border-violet-400/55",
    borderCls: "border-violet-500/35",
    whisperCls: "text-violet-100/90",
  },
  {
    id: "silent",
    label: "Silent",
    title: "Silent — Zero unprompted voice, quiet thought ribbon only",
    icon: VolumeX,
    activeCls: "bg-slate-600/30 text-slate-100 border-slate-400/45",
    borderCls: "border-slate-700/70",
    whisperCls: "text-slate-300",
  },
];

const DEFAULT_WHISPER: Record<MetisAmbientMood, string> = {
  lively: "Watching YouTube feeds, active movers & live signals…",
  calm: "Observatory calm. Quotes & quiet reflections standing by.",
  war_room: "War Room armed — silent until a critical threshold hits.",
  socratic: "Ready to stress-test a thesis with one sharp question.",
  silent: "Silent Oracle — whispers appear here without voice.",
};

export const MetisMoodBar: React.FC<Props> = ({
  engine,
  onNavigateHash,
  onOpenDebateHash,
  compact = false,
}) => {
  const [expanded, setExpanded] = useState(false);
  const { mood, latestDrop, busyTrigger, selectMood, triggerNow, speakDrop } = engine;
  const activeMeta = MOOD_ITEMS.find((m) => m.id === mood) || MOOD_ITEMS[1];
  const drop: MetisMoodDrop | null = latestDrop;

  const handleDebateClick = () => {
    if (!drop?.debate_hash) return;
    let targetHash = drop.debate_hash;
    if (!/[?&]topic=/.test(targetHash) && drop.headline) {
      const sep = targetHash.includes("?") ? "&" : "?";
      targetHash = `${targetHash}${sep}topic=${encodeURIComponent(drop.headline)}`;
    }
    if (onOpenDebateHash) onOpenDebateHash(targetHash);
    else if (onNavigateHash) onNavigateHash(targetHash);
  };

  return (
    <div
      className={`shrink-0 border-t border-slate-800/80 bg-[#070d1a]/95 ${
        compact ? "px-2 py-1.5 space-y-1" : "px-2.5 py-2 space-y-1.5"
      }`}
    >
      {/* Inner Monologue Ribbon */}
      <div
        className={`rounded-lg border ${activeMeta.borderCls} bg-[#060a14]/90 px-2 py-1.5 flex items-start justify-between gap-1.5`}
      >
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="min-w-0 flex-1 text-left"
          title={drop?.headline || DEFAULT_WHISPER[mood]}
        >
          <p
            className={`text-[10.5px] leading-snug italic ${activeMeta.whisperCls} ${
              expanded ? "" : "line-clamp-2"
            }`}
          >
            {drop?.headline || DEFAULT_WHISPER[mood]}
          </p>
        </button>

        <div className="flex items-center gap-0.5 shrink-0 pt-0.5">
          {drop && (
            <button
              type="button"
              onClick={() => void speakDrop(drop, { forceSpeak: true })}
              title="Read this thought aloud"
              className="p-1 rounded text-slate-400 hover:text-amber-200 hover:bg-slate-800/80 transition"
            >
              <Volume2 className="w-3 h-3" />
            </button>
          )}
          {drop?.debate_hash && (
            <button
              type="button"
              onClick={handleDebateClick}
              title="Debate This in Debate Desk"
              className="p-1 rounded text-rose-300/90 hover:text-rose-200 hover:bg-rose-500/15 transition"
            >
              <Scale className="w-3 h-3" />
            </button>
          )}
          {drop?.action_hash && onNavigateHash && (
            <button
              type="button"
              onClick={() => onNavigateHash(drop.action_hash)}
              title="Open related view"
              className="p-1 rounded text-cyan-300/85 hover:text-cyan-200 hover:bg-cyan-500/15 transition"
            >
              <ArrowUpRight className="w-3 h-3" />
            </button>
          )}
          <button
            type="button"
            disabled={busyTrigger}
            onClick={() => void triggerNow()}
            title={`Drop a fresh ${activeMeta.label} thought now`}
            className="p-1 rounded text-amber-300/85 hover:text-amber-200 hover:bg-amber-500/15 disabled:opacity-45 transition"
          >
            {busyTrigger ? (
              <Loader2 className="w-3 h-3 animate-spin" />
            ) : (
              <Sparkles className="w-3 h-3" />
            )}
          </button>
        </div>
      </div>

      {/* 5-Mood Dial */}
      <div className="grid grid-cols-5 gap-1">
        {MOOD_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = mood === item.id;
          return (
            <button
              key={item.id}
              type="button"
              title={item.title}
              onClick={() => void selectMood(item.id)}
              className={`inline-flex items-center justify-center gap-0.5 rounded-md border py-1 px-0.5 text-[9.5px] font-bold transition ${
                active
                  ? item.activeCls
                  : "border-transparent bg-slate-900/50 text-slate-400 hover:bg-slate-800/70 hover:text-slate-200"
              }`}
            >
              <Icon className="w-2.5 h-2.5 shrink-0" />
              <span className="truncate">{item.label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};
