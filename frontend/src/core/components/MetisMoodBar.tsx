import React, { useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  Brain,
  Check,
  ChevronDown,
  CloudRain,
  Feather,
  Flame,
  Loader2,
  Radio,
  Scale,
  ShieldAlert,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Volume2,
  VolumeX,
  Waves,
  Zap,
} from "lucide-react";
import type { DeskTheme } from "../desk/deskThemes";
import type { CalmSoundscapeMode } from "../metis/calmSoundscape";
import type { MetisAmbientMood, MetisMoodDrop, MetisNudge } from "../metis/types";
import type { MetisMoodEngine } from "../metis/useMetisMoodEngine";

interface Props {
  engine: MetisMoodEngine;
  theme?: DeskTheme;
  onNavigateHash?: (hash: string) => void;
  onOpenDebateHash?: (hash: string) => void;
  compact?: boolean;
  comfortable?: boolean;
  dropdownMood?: boolean;
  hideMoodSelector?: boolean;
  latestSpark?: MetisNudge | null;
  onRateSpark?: (nudgeId: number, rating: 1 | -1) => void;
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
    label: "War Room",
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
    id: "radio_dj",
    label: "Radio DJ",
    title: "Radio DJ — Spotify FM host · ducks music every 3 songs",
    icon: Radio,
    activeCls: "bg-emerald-500/20 text-emerald-200 border-emerald-400/55",
    borderCls: "border-emerald-500/35",
    whisperCls: "text-emerald-100/90",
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

const SOUNDSCAPE_ITEMS: Array<{
  id: CalmSoundscapeMode;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "off", label: "Off", icon: VolumeX },
  { id: "rain", label: "Rain", icon: CloudRain },
  { id: "hearth", label: "Hearth", icon: Flame },
  { id: "hum", label: "Hum", icon: Waves },
];

const DEFAULT_WHISPER: Record<MetisAmbientMood, string> = {
  lively: "Watching YouTube feeds, active movers & live signals…",
  calm: "Observatory calm. Quotes & quiet reflections standing by.",
  war_room: "War Room armed — silent until a critical threshold hits.",
  socratic: "Ready to stress-test a thesis with one sharp question.",
  radio_dj: "Observatory FM on standby — drops in every 3 Spotify tracks.",
  silent: "Silent Oracle — whispers appear here without voice.",
};

export const MetisMoodDropdown: React.FC<{
  engine: MetisMoodEngine;
  theme?: DeskTheme;
  align?: "left" | "right";
  size?: "default" | "studio";
}> = ({ engine, theme, align = "right", size = "default" }) => {
  const isStudio = size === "studio";
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const { mood, soundscapeMode, soundscapeVolume, selectMood, setSoundscapeMode, setSoundscapeVolume } = engine;
  const activeMeta = MOOD_ITEMS.find((m) => m.id === mood) || MOOD_ITEMS[1];
  const ActiveIcon = activeMeta.icon;

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div ref={rootRef} className="relative inline-flex shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        title={activeMeta.title}
        aria-expanded={open}
        className={`inline-flex items-center gap-1 rounded-full border font-semibold whitespace-nowrap backdrop-blur-sm transition ${
          isStudio ? "px-2.5 py-0.5 text-xs" : "px-2 py-0.5 text-[10.5px]"
        } ${activeMeta.activeCls}`}
      >
        <ActiveIcon className={`${isStudio ? "w-3.5 h-3.5" : "w-3 h-3"} shrink-0`} />
        <span>{activeMeta.label}</span>
        <ChevronDown className={`${isStudio ? "w-3 h-3" : "w-2.5 h-2.5"} opacity-80 transition ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <div
          className={`absolute top-full mt-1.5 z-40 w-60 rounded-xl border ${
            theme?.borderCls ?? "border-slate-700/90"
          } ${
            theme?.cardBg ?? "bg-slate-950/98"
          } backdrop-blur-md shadow-2xl p-1.5 space-y-0.5 ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          {MOOD_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = mood === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  void selectMood(item.id);
                  if (item.id !== "calm") setOpen(false);
                }}
                className={`w-full text-left px-2 py-1.5 rounded-lg flex items-center justify-between gap-2 transition ${
                  active
                    ? theme?.accentSoft ?? "bg-slate-800/90 text-slate-100"
                    : `${theme?.textSecondary ?? "text-slate-300"} hover:bg-slate-900 hover:text-white`
                }`}
              >
                <div className="flex items-start gap-2 min-w-0">
                  <Icon className="w-3.5 h-3.5 mt-0.5 shrink-0 text-amber-300" />
                  <div className="min-w-0">
                    <div className={`${isStudio ? "text-xs" : "text-[11px]"} font-bold leading-tight`}>{item.label}</div>
                    <div className={`${isStudio ? "text-[11px]" : "text-[9.5px]"} text-slate-400 leading-tight truncate`}>
                      {item.title.split("—")[1]?.trim() || item.title}
                    </div>
                  </div>
                </div>
                {active && <Check className="w-3.5 h-3.5 text-amber-300 shrink-0" />}
              </button>
            );
          })}

          {mood === "calm" && (
            <div className="mt-1 pt-1.5 border-t border-slate-800/80 space-y-1.5 px-1">
              <div className="text-[9.5px] font-bold uppercase tracking-wider text-amber-200/80">
                Calm Soundscape
              </div>
              <div className="grid grid-cols-4 gap-1">
                {SOUNDSCAPE_ITEMS.map((s) => {
                  const Icon = s.icon;
                  const active = soundscapeMode === s.id;
                  return (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => setSoundscapeMode(s.id)}
                      title={`Calm soundscape: ${s.label}`}
                      className={`inline-flex items-center justify-center gap-0.5 rounded px-1 py-1 text-[9.5px] font-semibold border transition ${
                        active
                          ? "bg-amber-500/20 border-amber-400/50 text-amber-200"
                          : "border-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/70"
                      }`}
                    >
                      <Icon className="w-2.5 h-2.5 shrink-0" />
                      <span>{s.label}</span>
                    </button>
                  );
                })}
              </div>
              {soundscapeMode !== "off" && (
                <div className="flex items-center gap-2 pt-0.5">
                  <span className="text-[9.5px] text-slate-400 font-mono tabular-nums w-8">
                    {Math.round(soundscapeVolume * 200)}%
                  </span>
                  <input
                    type="range"
                    min={0.05}
                    max={0.5}
                    step={0.01}
                    value={soundscapeVolume}
                    onChange={(e) => setSoundscapeVolume(parseFloat(e.target.value))}
                    aria-label="Calm soundscape volume"
                    className="flex-1 accent-amber-400 h-1 cursor-pointer"
                  />
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export const MetisMoodBar: React.FC<Props> = ({
  engine,
  theme,
  onNavigateHash,
  onOpenDebateHash,
  compact = false,
  comfortable = false,
  dropdownMood = false,
  hideMoodSelector = false,
  latestSpark = null,
  onRateSpark,
}) => {
  const [expanded, setExpanded] = useState(false);
  const [moodMenuOpen, setMoodMenuOpen] = useState(false);
  const moodMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!moodMenuOpen) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (moodMenuRef.current && !moodMenuRef.current.contains(ev.target as Node)) {
        setMoodMenuOpen(false);
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setMoodMenuOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [moodMenuOpen]);
  const {
    mood,
    latestDrop,
    busyTrigger,
    soundscapeMode,
    soundscapeVolume,
    selectMood,
    triggerNow,
    speakDrop,
    setSoundscapeMode,
    setSoundscapeVolume,
  } = engine;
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
      className={`shrink-0 border-t ${theme?.dividerCls ?? "border-slate-800/80"} ${
        theme?.cardBg ?? "bg-[#070d1a]/95"
      } ${
        comfortable
          ? "px-3 py-2.5 space-y-2"
          : compact
          ? "px-2 py-1.5 space-y-1.5"
          : "px-2.5 py-2 space-y-1.5"
      }`}
    >
      {/* Inner Monologue Ribbon */}
      {latestSpark && (
        <div className="flex items-center justify-between gap-2 rounded-lg border border-violet-500/35 bg-violet-950/30 px-2 py-1 text-[10.5px]">
          <button
            type="button"
            onClick={() => latestSpark.action_hash && onNavigateHash?.(latestSpark.action_hash)}
            className="flex items-center gap-1.5 min-w-0 text-left text-violet-100 hover:text-white transition"
            title={latestSpark.body}
          >
            <Sparkles className="w-3 h-3 text-violet-300 shrink-0" />
            <span className="truncate font-semibold">{latestSpark.title}</span>
          </button>
          {onRateSpark && (
            <div className="flex items-center gap-1 shrink-0">
              <button
                type="button"
                onClick={() => onRateSpark(latestSpark.id, 1)}
                title="More Sparks like this"
                className={`p-0.5 rounded transition ${
                  latestSpark.user_rating === 1
                    ? "text-emerald-300 bg-emerald-500/20"
                    : "text-slate-400 hover:text-emerald-300"
                }`}
              >
                <ThumbsUp className="w-2.5 h-2.5" />
              </button>
              <button
                type="button"
                onClick={() => onRateSpark(latestSpark.id, -1)}
                title="Fewer Sparks like this"
                className={`p-0.5 rounded transition ${
                  latestSpark.user_rating === -1
                    ? "text-rose-300 bg-rose-500/20"
                    : "text-slate-400 hover:text-rose-300"
                }`}
              >
                <ThumbsDown className="w-2.5 h-2.5" />
              </button>
            </div>
          )}
        </div>
      )}

      <div
        className={`rounded-lg border ${activeMeta.borderCls} ${
          theme?.subCardBg ?? "bg-[#060a14]/90"
        } ${
          comfortable
            ? "px-3 py-2.5 flex items-start justify-between gap-2.5"
            : "px-2 py-1.5 flex items-start justify-between gap-1.5"
        }`}
      >
        {drop?.thumbnail_url && (
          <button
            type="button"
            onClick={() => onNavigateHash?.(drop.action_hash || "#/photos/timeline")}
            title="Open photo memory in Darkroom"
            className="w-9 h-9 rounded-md overflow-hidden border border-amber-400/35 shrink-0 bg-slate-900 hover:border-amber-300/70 transition"
          >
            <img
              src={drop.thumbnail_url}
              alt=""
              className="w-full h-full object-cover"
              onError={(e) => {
                const parent = e.currentTarget.parentElement;
                if (parent) parent.style.display = "none";
              }}
            />
          </button>
        )}
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="min-w-0 flex-1 text-left"
          title={drop?.headline || DEFAULT_WHISPER[mood]}
        >
          <p
            className={`${
              comfortable
                ? "text-sm leading-snug font-medium"
                : "text-[10.5px] leading-snug italic"
            } ${activeMeta.whisperCls} ${expanded ? "" : "line-clamp-2"}`}
          >
            {drop?.headline || DEFAULT_WHISPER[mood]}
          </p>
        </button>

        <div className={`flex items-center shrink-0 pt-0.5 ${comfortable ? "gap-1" : "gap-0.5"}`}>
          {drop && (
            <button
              type="button"
              onClick={() => void speakDrop(drop, { forceSpeak: true })}
              title="Read this thought aloud"
              className={`${comfortable ? "p-1.5 rounded-md" : "p-1 rounded"} text-slate-400 hover:text-amber-200 hover:bg-slate-800/80 transition`}
            >
              <Volume2 className={comfortable ? "w-4 h-4" : "w-3 h-3"} />
            </button>
          )}
          {drop?.debate_hash && (
            <button
              type="button"
              onClick={handleDebateClick}
              title="Debate This in Debate Desk"
              className={`${comfortable ? "p-1.5 rounded-md" : "p-1 rounded"} text-rose-300/90 hover:text-rose-200 hover:bg-rose-500/15 transition`}
            >
              <Scale className={comfortable ? "w-4 h-4" : "w-3 h-3"} />
            </button>
          )}
          {drop?.action_hash && onNavigateHash && (
            <button
              type="button"
              onClick={() => onNavigateHash(drop.action_hash)}
              title="Open related view"
              className={`${comfortable ? "p-1.5 rounded-md" : "p-1 rounded"} text-cyan-300/85 hover:text-cyan-200 hover:bg-cyan-500/15 transition`}
            >
              <ArrowUpRight className={comfortable ? "w-4 h-4" : "w-3 h-3"} />
            </button>
          )}
          <button
            type="button"
            disabled={busyTrigger}
            onClick={() => void triggerNow()}
            title={`Drop a fresh ${activeMeta.label} thought now`}
            className={`${comfortable ? "p-1.5 rounded-md" : "p-1 rounded"} text-amber-300/85 hover:text-amber-200 hover:bg-amber-500/15 disabled:opacity-45 transition`}
          >
            {busyTrigger ? (
              <Loader2 className={`${comfortable ? "w-4 h-4" : "w-3 h-3"} animate-spin`} />
            ) : (
              <Sparkles className={comfortable ? "w-4 h-4" : "w-3 h-3"} />
            )}
          </button>
        </div>
      </div>

      {/* Mood Selector: hidden when placed in header dropdown */}
      {!hideMoodSelector &&
        (dropdownMood ? (
        <div className="relative flex items-center justify-between gap-2" ref={moodMenuRef}>
          <button
            type="button"
            onClick={() => setMoodMenuOpen((v) => !v)}
            title={activeMeta.title}
            aria-expanded={moodMenuOpen}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[10.5px] font-bold transition ${activeMeta.activeCls}`}
          >
            <activeMeta.icon className="w-3 h-3 shrink-0" />
            <span>{activeMeta.label}</span>
            <ChevronDown className={`w-3 h-3 opacity-80 transition ${moodMenuOpen ? "rotate-180" : ""}`} />
          </button>
          <span className="text-[10px] text-slate-500 truncate">
            {mood === "calm" ? `Sound: ${soundscapeMode}` : mood === "lively" ? "~15m drops" : mood === "war_room" ? "High-signal only" : mood === "socratic" ? "Thesis checks" : mood === "radio_dj" ? "Spotify FM" : "Quiet ribbon"}
          </span>
          {moodMenuOpen && (
            <div
              className={`absolute left-0 bottom-full mb-1.5 w-64 rounded-xl border ${
                theme?.borderCls ?? "border-slate-700/90"
              } ${
                theme?.cardBg ?? "bg-slate-950/98"
              } backdrop-blur-md shadow-2xl p-1 z-30 space-y-0.5`}
            >
              {MOOD_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = mood === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      setMoodMenuOpen(false);
                      void selectMood(item.id);
                    }}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg flex items-center justify-between gap-2 transition ${
                      active
                        ? theme?.accentSoft ?? "bg-slate-800/90 text-slate-100"
                        : `${theme?.textSecondary ?? "text-slate-300"} hover:bg-slate-900 hover:text-white`
                    }`}
                  >
                    <div className="flex items-start gap-2 min-w-0">
                      <Icon className="w-3.5 h-3.5 mt-0.5 shrink-0 text-amber-300" />
                      <div className="min-w-0">
                        <div className="text-[11px] font-bold leading-tight">{item.label}</div>
                        <div className="text-[9.5px] text-slate-400 leading-tight truncate">
                          {item.title.split("—")[1]?.trim() || item.title}
                        </div>
                      </div>
                    </div>
                    {active && <Check className="w-3.5 h-3.5 text-amber-300 shrink-0" />}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-3 gap-1">
          {MOOD_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = mood === item.id;
            return (
              <button
                key={item.id}
                type="button"
                title={item.title}
                onClick={() => void selectMood(item.id)}
                className={`inline-flex items-center justify-center gap-1 rounded-md border py-1 px-1 text-[9.5px] font-bold transition ${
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
        ))}

      {/* Calm Ambient Soundscape Strip (only visible under Calm mood when selector is inline) */}
      {!hideMoodSelector && mood === "calm" && (
        <div
          className={`flex items-center justify-between gap-1.5 rounded-md border border-amber-500/20 ${
            theme?.subCardBg ?? "bg-[#060a14]/75"
          } px-1.5 py-1`}
        >
          <div className="flex items-center gap-1 shrink-0">
            {SOUNDSCAPE_ITEMS.map((s) => {
              const Icon = s.icon;
              const active = soundscapeMode === s.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setSoundscapeMode(s.id)}
                  title={`Calm soundscape: ${s.label}`}
                  className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[9.5px] font-semibold border transition ${
                    active
                      ? "bg-amber-500/20 border-amber-400/50 text-amber-200"
                      : "border-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/70"
                  }`}
                >
                  <Icon className="w-2.5 h-2.5" />
                  <span>{s.label}</span>
                </button>
              );
            })}
          </div>
          {soundscapeMode !== "off" && (
            <input
              type="range"
              min={0.05}
              max={0.5}
              step={0.01}
              value={soundscapeVolume}
              onChange={(e) => setSoundscapeVolume(parseFloat(e.target.value))}
              aria-label="Calm soundscape volume"
              className="w-16 accent-amber-400 h-1 cursor-pointer"
            />
          )}
        </div>
      )}
    </div>
  );
};
