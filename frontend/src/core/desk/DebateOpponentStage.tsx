import React, { useEffect, useRef, useState } from "react";
import { ArrowLeft, Loader2, Mic, Scale, Sparkles } from "lucide-react";
import type { DebateFoil, DebateStageState } from "../metis/types";
import type { DeskTheme } from "./deskThemes";

export interface AudioEnergySample {
  voice: number;
  mic: number;
  bass: number;
  mid: number;
  high: number;
}

interface Props {
  theme: DeskTheme;
  debateState: DebateStageState | null;
  getAudioEnergy?: () => AudioEnergySample;
  onOpenDebate?: () => void;
  onBack?: () => void;
  use24h?: boolean;
  onToggle24h?: () => void;
}

const CompactDebateClock: React.FC<{
  use24h?: boolean;
  onToggle24h?: () => void;
}> = ({ use24h = false, onToggle24h }) => {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const hours24 = now.getHours();
  const displayHour = use24h ? String(hours24).padStart(2, "0") : String(hours24 % 12 || 12);
  const mins = String(now.getMinutes()).padStart(2, "0");
  const secs = String(now.getSeconds()).padStart(2, "0");
  const suffix = use24h ? "" : hours24 >= 12 ? "PM" : "AM";
  const dateShort = now.toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });

  return (
    <div
      onClick={onToggle24h}
      title={onToggle24h ? "Click to toggle 12h / 24h clock" : undefined}
      className={`text-center select-none ${onToggle24h ? "cursor-pointer" : ""}`}
    >
      <div className="inline-flex items-baseline gap-1 tabular-nums leading-none">
        <span className="text-xl 2xl:text-2xl font-bold tracking-tight text-slate-200/90">
          {displayHour}:{mins}
        </span>
        <span className="text-xs font-medium text-slate-500">:{secs}</span>
        {suffix && <span className="text-[11px] font-semibold text-slate-400 ml-0.5">{suffix}</span>}
      </div>
      <div className="text-[10.5px] font-medium text-slate-500 mt-0.5">{dateShort}</div>
    </div>
  );
};

const STANDBY_FOILS: Array<Pick<DebateFoil, "id" | "name" | "subtitle" | "accent" | "avatar_url">> = [
  {
    id: "contrarian",
    name: "The Contrarian",
    subtitle: "Sharp Skeptic · Bear Case",
    accent: "rose",
    avatar_url: "/metis/debate-contrarian.png?v=2",
  },
  {
    id: "realist",
    name: "The Realist",
    subtitle: "Macro & Geopolitics",
    accent: "amber",
    avatar_url: "/metis/debate-realist.png?v=2",
  },
  {
    id: "futurist",
    name: "The Futurist",
    subtitle: "Bold Optimist · Long View",
    accent: "violet",
    avatar_url: "/metis/debate-futurist.png?v=2",
  },
];

function accentPalette(accent?: string) {
  switch (accent) {
    case "amber":
      return {
        rgb: "245, 158, 11",
        border: "border-amber-400/75",
        softBorder: "border-amber-500/35",
        badge: "bg-amber-500/20 text-amber-200 border-amber-400/45",
        dot: "bg-amber-400",
        ringClass: "border-amber-400/65",
        glowBg: "radial-gradient(circle, rgba(245,158,11,0.22) 0%, rgba(245,158,11,0.06) 45%, rgba(6,10,20,0) 74%)",
      };
    case "violet":
      return {
        rgb: "168, 85, 247",
        border: "border-violet-400/75",
        softBorder: "border-violet-500/35",
        badge: "bg-violet-500/20 text-violet-200 border-violet-400/45",
        dot: "bg-violet-400",
        ringClass: "border-violet-400/65",
        glowBg: "radial-gradient(circle, rgba(168,85,247,0.22) 0%, rgba(56,189,248,0.07) 45%, rgba(6,10,20,0) 74%)",
      };
    default:
      return {
        rgb: "244, 63, 94",
        border: "border-rose-400/75",
        softBorder: "border-rose-500/35",
        badge: "bg-rose-500/20 text-rose-200 border-rose-400/45",
        dot: "bg-rose-400",
        ringClass: "border-rose-400/65",
        glowBg: "radial-gradient(circle, rgba(244,63,94,0.22) 0%, rgba(212,168,83,0.06) 45%, rgba(6,10,20,0) 74%)",
      };
  }
}

export const DebateOpponentStage: React.FC<Props> = ({
  theme,
  debateState,
  getAudioEnergy,
  onOpenDebate,
  onBack,
  use24h = false,
  onToggle24h,
}) => {
  const ringRef = useRef<HTMLDivElement | null>(null);
  const pulseRef = useRef<HTMLDivElement | null>(null);
  const activeSpeaker = debateState?.activeSpeaker ?? null;
  const isSpeaking = activeSpeaker === "opponent";
  const isListening = activeSpeaker === "metis";
  const isGenerating = Boolean(debateState?.isGenerating);
  const foil = debateState?.foil ?? null;
  const palette = accentPalette(foil?.accent);

  useEffect(() => {
    if (!debateState?.active) return;
    let rafId = 0;
    let smooth = 0;

    const tick = () => {
      const target = isSpeaking && getAudioEnergy ? Math.min(1, getAudioEnergy().voice * 1.45) : 0;
      smooth += (target - smooth) * 0.25;

      const ringEl = ringRef.current;
      if (ringEl) {
        if (isSpeaking) {
          const glow = 24 + smooth * 54;
          const alpha = 0.3 + smooth * 0.52;
          ringEl.style.boxShadow = `0 0 ${glow.toFixed(1)}px rgba(${palette.rgb}, ${alpha.toFixed(3)}), inset 0 0 ${(12 + smooth * 18).toFixed(1)}px rgba(${palette.rgb}, ${(alpha * 0.6).toFixed(3)})`;
          ringEl.style.transform = `scale(${(1 + smooth * 0.045).toFixed(4)})`;
        } else if (isGenerating) {
          ringEl.style.boxShadow = `0 0 24px rgba(${palette.rgb}, 0.24)`;
          ringEl.style.transform = "scale(1)";
        } else {
          ringEl.style.boxShadow = `0 0 18px rgba(${palette.rgb}, 0.08)`;
          ringEl.style.transform = "scale(1)";
        }
      }

      const pulseEl = pulseRef.current;
      if (pulseEl) {
        if (isSpeaking) {
          pulseEl.style.opacity = (0.35 + smooth * 0.6).toFixed(3);
          pulseEl.style.transform = `scale(${(1.06 + smooth * 0.16).toFixed(4)})`;
        } else {
          pulseEl.style.opacity = isGenerating ? "0.24" : "0.1";
          pulseEl.style.transform = "scale(1.04)";
        }
      }

      rafId = window.requestAnimationFrame(tick);
    };

    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [debateState?.active, getAudioEnergy, isGenerating, isSpeaking, palette.rgb]);

  if (!debateState?.active || !foil) {
    return (
      <div className="flex-1 min-h-0 flex flex-col justify-between bg-[#060a14] p-3.5 overflow-hidden">
        <div className="flex items-center justify-between gap-2 shrink-0">
          {onBack ? (
            <button
              type="button"
              onClick={onBack}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700/70 bg-slate-900/75 hover:border-amber-400/50 hover:text-amber-100 px-2 py-1 text-[11px] font-semibold text-slate-300 transition"
              title="Back to previous right pane"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back
            </button>
          ) : (
            <span />
          )}
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700/70 bg-slate-900/60 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
            <Scale className="w-3 h-3 text-amber-400" />
            Standby
          </span>
        </div>

        <div className="flex flex-col items-center justify-center gap-4 my-auto px-1">
          <CompactDebateClock use24h={use24h} onToggle24h={onToggle24h} />
          <div className="text-center space-y-1.5">
            <div className="text-lg font-black tracking-tight text-slate-100">Debate Stage</div>
            <p className={`text-xs leading-relaxed max-w-[260px] mx-auto ${theme.textMuted}`}>
              Pick a stock, Briefcase flashpoint, or open topic. Your opponent takes this full seat opposite Metis.
            </p>
          </div>

          <div className="grid grid-cols-3 gap-2.5 w-full">
            {STANDBY_FOILS.map((item) => {
              const p = accentPalette(item.accent);
              return (
                <div
                  key={item.id}
                  className={`flex flex-col items-center gap-2 rounded-xl border ${p.softBorder} bg-[#09101d]/80 p-2.5 text-center`}
                >
                  <div className={`w-16 h-16 rounded-full overflow-hidden border ${p.border} bg-[#060a14]`}>
                    <img
                      src={item.avatar_url}
                      alt={item.name}
                      className="w-full h-full object-cover opacity-90"
                    />
                  </div>
                  <div className="text-[11px] font-bold text-slate-100 leading-tight">
                    {item.name.replace("The ", "")}
                  </div>
                  <div className="text-[9.5px] text-slate-400 leading-tight">
                    {item.subtitle.split("·")[0].trim()}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="shrink-0">
          {onOpenDebate && (
            <button
              type="button"
              onClick={onOpenDebate}
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-amber-400/50 bg-amber-500/15 hover:bg-amber-500/25 px-3 py-2.5 text-xs font-bold text-amber-200 transition"
            >
              <Sparkles className="w-3.5 h-3.5" />
              Open Debate Desk
            </button>
          )}
        </div>
      </div>
    );
  }

  const statusText = isSpeaking
    ? "Speaking"
    : isGenerating
    ? "Thinking…"
    : isListening
    ? "Listening to Metis"
    : debateState.statusLabel || "At the Floor";

  return (
    <div className="relative flex-1 min-h-0 flex flex-col justify-between bg-[#060a14] overflow-hidden p-3.5">
      {/* Subtle Ambient Accent Backdrop */}
      <div
        className="pointer-events-none absolute inset-0 transition-opacity duration-500"
        style={{
          background: palette.glowBg,
          opacity: isSpeaking ? 1 : isListening ? 0.42 : 0.65,
        }}
      />

      {/* Top Overlay Controls */}
      <div className="relative z-10 w-full flex items-center justify-between gap-2 shrink-0">
        {onBack ? (
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700/70 bg-[#060a14]/75 backdrop-blur-sm hover:border-amber-400/50 hover:text-amber-100 px-2 py-1 text-[11px] font-semibold text-slate-300 transition"
            title="Exit full-height stage back to Desk tools"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back
          </button>
        ) : (
          <span />
        )}

        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider backdrop-blur-sm ${
            isSpeaking
              ? palette.badge
              : isGenerating
              ? "border-cyan-400/40 bg-cyan-500/15 text-cyan-200"
              : "border-slate-700/80 bg-[#060a14]/75 text-slate-300"
          }`}
        >
          {isSpeaking ? (
            <Mic className="w-3 h-3 animate-pulse" />
          ) : isGenerating ? (
            <Loader2 className="w-3 h-3 animate-spin" />
          ) : (
            <span className={`w-1.5 h-1.5 rounded-full ${isListening ? "bg-cyan-400/80" : palette.dot}`} />
          )}
          {statusText}
        </span>
      </div>

      {/* Full-Height Centered Audio-Reactive Portrait */}
      <div className="relative z-10 flex-1 min-h-0 flex flex-col items-center justify-center gap-3.5 py-2">
        <CompactDebateClock use24h={use24h} onToggle24h={onToggle24h} />
        <div className="relative flex items-center justify-center">
          <div
            ref={pulseRef}
            className={`pointer-events-none absolute w-56 h-56 2xl:w-64 2xl:h-64 rounded-full border ${palette.ringClass} transition-opacity duration-200`}
            style={{ opacity: 0.12 }}
          />
          <div
            ref={ringRef}
            className={`relative w-52 h-52 2xl:w-60 2xl:h-60 rounded-full p-1.5 border-2 transition-all duration-300 bg-[#060a14] ${
              isSpeaking ? palette.border : isListening ? "border-slate-700/70" : palette.softBorder
            }`}
          >
            <div className="w-full h-full rounded-full overflow-hidden bg-[#060a14]">
              <img
                src={foil.avatar_url}
                alt={foil.name}
                className={`w-full h-full object-cover transition-all duration-300 ${
                  isSpeaking
                    ? "brightness-112 saturate-115 scale-[1.02]"
                    : isListening
                    ? "brightness-72 saturate-75"
                    : "brightness-96"
                }`}
              />
            </div>
          </div>
        </div>

        {/* Name, Subtitle & Stance */}
        <div className="text-center space-y-1.5 px-2">
          <div className="text-xl 2xl:text-2xl font-black tracking-tight text-slate-50 leading-tight">
            {foil.name}
          </div>
          <div className="text-xs text-slate-400">{foil.subtitle}</div>
          {debateState.opponentStance && (
            <div className="pt-0.5">
              <span className={`inline-block rounded-full border px-3 py-0.5 text-[11px] font-bold ${palette.badge}`}>
                {debateState.opponentStance}
              </span>
            </div>
          )}
        </div>
      </div>

      {/* Bottom Argument Caption */}
      <div className={`relative z-10 w-full rounded-xl border ${palette.softBorder} bg-[#060a14]/82 backdrop-blur-sm px-3.5 py-2.5 text-center shrink-0`}>
        <div className="text-[9.5px] uppercase tracking-wider font-bold text-slate-500 mb-0.5">
          {isSpeaking ? "Live Argument" : isListening ? "Countering Next" : "Last Claim"}
        </div>
        <p className="text-xs 2xl:text-[13px] leading-snug text-slate-100 line-clamp-3">
          {debateState.currentPoint || debateState.topic || "Waiting for opening clash…"}
        </p>
      </div>
    </div>
  );
};
