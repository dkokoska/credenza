import React, { useEffect, useRef, useState } from "react";
import type { MetisAmbientMood } from "../metis/types";

export type MetisMood = "idle" | "listening" | "thinking" | "speaking" | "sleeping";

export interface MetisAudioEnergy {
  voice: number;
  mic: number;
  bass: number;
  mid: number;
  high: number;
}

const ZERO_ENERGY: MetisAudioEnergy = { voice: 0, mic: 0, bass: 0, mid: 0, high: 0 };

function moodColors(
  mood: MetisMood,
  ambientMood: MetisAmbientMood = "calm"
): { primary: string; secondary: string; glow: string } {
  switch (mood) {
    case "speaking":
      return { primary: "#d4a853", secondary: "#fde68a", glow: "rgba(212, 168, 83, 0.52)" };
    case "listening":
      return { primary: "#38bdf8", secondary: "#7dd3fc", glow: "rgba(56, 189, 248, 0.48)" };
    case "thinking":
      return { primary: "#d4a853", secondary: "#38bdf8", glow: "rgba(56, 189, 248, 0.36)" };
    case "sleeping":
      return { primary: "#475569", secondary: "#64748b", glow: "rgba(71, 85, 105, 0.25)" };
    default:
      switch (ambientMood) {
        case "lively":
          return { primary: "#38bdf8", secondary: "#d4a853", glow: "rgba(56, 189, 248, 0.32)" };
        case "war_room":
          return { primary: "#f43f5e", secondary: "#f59e0b", glow: "rgba(244, 63, 94, 0.32)" };
        case "socratic":
          return { primary: "#a855f7", secondary: "#d4a853", glow: "rgba(168, 85, 247, 0.30)" };
        case "radio_dj":
          return { primary: "#10b981", secondary: "#d4a853", glow: "rgba(16, 185, 129, 0.30)" };
        case "silent":
          return { primary: "#64748b", secondary: "#38bdf8", glow: "rgba(100, 116, 139, 0.20)" };
        default:
          return { primary: "#d4a853", secondary: "#f59e0b", glow: "rgba(212, 168, 83, 0.28)" };
      }
  }
}

interface AstrolabeOrbProps {
  mood: MetisMood;
  size?: number;
  getAudioEnergy?: () => MetisAudioEnergy;
  className?: string;
}

/** 60 FPS Observatory Astrolabe Orb — reactive to mood, cursor, and Web Audio energy. */
export const MetisAstrolabeOrb: React.FC<AstrolabeOrbProps> = ({
  mood,
  size = 34,
  getAudioEnergy,
  className = "",
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const moodRef = useRef<MetisMood>(mood);
  const energyFnRef = useRef(getAudioEnergy);
  moodRef.current = mood;
  energyFnRef.current = getAudioEnergy;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(size * dpr);
    canvas.height = Math.round(size * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    let raf = 0;
    let phase = Math.random() * Math.PI * 2;
    let smoothLevel = 0;

    const render = () => {
      const m = moodRef.current;
      const e = energyFnRef.current ? energyFnRef.current() : ZERO_ENERGY;
      const target = m === "speaking" ? Math.max(0.25, e.voice) : m === "listening" ? Math.max(0.18, e.mic) : m === "thinking" ? 0.22 : 0.04;
      smoothLevel += (target - smoothLevel) * 0.2;

      const speed =
        m === "thinking" ? 0.048 : m === "speaking" ? 0.032 + smoothLevel * 0.04 : m === "listening" ? 0.024 : m === "sleeping" ? 0.005 : 0.011;
      phase += speed;

      const colors = moodColors(m);
      const cx = size / 2;
      const cy = size / 2;
      const baseR = size * 0.36;

      ctx.clearRect(0, 0, size, size);

      // Ambient halo
      const haloR = baseR * (1.28 + smoothLevel * 0.34 + Math.sin(phase * 1.4) * 0.06);
      const halo = ctx.createRadialGradient(cx, cy, baseR * 0.15, cx, cy, haloR);
      halo.addColorStop(0, colors.glow);
      halo.addColorStop(1, "rgba(7, 11, 20, 0)");
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(cx, cy, haloR, 0, Math.PI * 2);
      ctx.fill();

      // Outer astrolabe ring
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(phase * 0.65);
      ctx.strokeStyle = colors.primary;
      ctx.globalAlpha = m === "sleeping" ? 0.45 : 0.78;
      ctx.lineWidth = Math.max(1, size * 0.04);
      ctx.setLineDash([baseR * 0.75, baseR * 0.35]);
      ctx.beginPath();
      ctx.arc(0, 0, baseR * (0.98 + smoothLevel * 0.14), 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);

      // Orbiting brass star node
      ctx.fillStyle = colors.secondary;
      ctx.beginPath();
      ctx.arc(baseR * 0.98, 0, Math.max(1.4, size * 0.065), 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      // Inner counter-rotating elliptical ring
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-phase * 0.9);
      ctx.strokeStyle = colors.secondary;
      ctx.globalAlpha = m === "sleeping" ? 0.3 : 0.6;
      ctx.lineWidth = Math.max(0.8, size * 0.032);
      ctx.beginPath();
      ctx.ellipse(0, 0, baseR * 0.72, baseR * (0.44 + smoothLevel * 0.25), 0.35, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      // Luminous core
      const coreR = baseR * (0.36 + smoothLevel * 0.28 + Math.sin(phase * 2.2) * 0.04);
      const coreGrad = ctx.createRadialGradient(cx, cy, 0, cx, cy, coreR * 1.4);
      coreGrad.addColorStop(0, "#ffffff");
      coreGrad.addColorStop(0.45, colors.secondary);
      coreGrad.addColorStop(1, "rgba(7, 11, 20, 0)");
      ctx.fillStyle = coreGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, coreR * 1.4, 0, Math.PI * 2);
      ctx.fill();

      raf = window.requestAnimationFrame(render);
    };

    raf = window.requestAnimationFrame(render);
    return () => window.cancelAnimationFrame(raf);
  }, [size]);

  return (
    <canvas
      ref={canvasRef}
      style={{ width: size, height: size }}
      className={`shrink-0 ${className}`}
      aria-hidden="true"
    />
  );
};

interface PortraitStageProps {
  mood: MetisMood;
  ambientMood?: MetisAmbientMood;
  statusLabel?: string;
  compact?: boolean;
  backdropMode?: boolean;
  getAudioEnergy?: () => MetisAudioEnergy;
  className?: string;
}

const PORTRAIT_IDLE = "/metis/metis-idle.png?v=3";
const PORTRAIT_BLINK = "/metis/metis-blink.png?v=3";
const PORTRAIT_SPEAK = "/metis/metis-speak.png?v=3";

/** Animated Mythic Observatory Scholar portrait with blinking, breathing, parallax & Web Audio lip-sync. */
export const MetisPortraitStage: React.FC<PortraitStageProps> = ({
  mood,
  ambientMood = "calm",
  statusLabel,
  compact = false,
  backdropMode = false,
  getAudioEnergy,
  className = "",
}) => {
  const haloCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const frameWrapRef = useRef<HTMLDivElement | null>(null);
  const moodRef = useRef<MetisMood>(mood);
  const ambientMoodRef = useRef<MetisAmbientMood>(ambientMood);
  ambientMoodRef.current = ambientMood;
  const energyFnRef = useRef(getAudioEnergy);
  moodRef.current = mood;
  energyFnRef.current = getAudioEnergy;

  const [isBlinking, setIsBlinking] = useState(false);
  const [isMouthOpen, setIsMouthOpen] = useState(false);
  const [tilt, setTilt] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [audioPulse, setAudioPulse] = useState(0);

  // Preload all 3 matching frames so eye blinks and mouth swaps have zero flash
  useEffect(() => {
    [PORTRAIT_IDLE, PORTRAIT_BLINK, PORTRAIT_SPEAK].forEach((src) => {
      const img = new Image();
      img.src = src;
    });
  }, []);

  // Natural randomized blinking loop (gentler cadence during Quiet Hours instead of freezing eyes shut)
  useEffect(() => {
    let blinkTimer = 0;
    let openTimer = 0;
    const schedule = () => {
      const wait = mood === "sleeping" ? 5500 + Math.random() * 3000 : 3000 + Math.random() * 2500;
      blinkTimer = window.setTimeout(() => {
        setIsBlinking(true);
        openTimer = window.setTimeout(() => {
          setIsBlinking(false);
          schedule();
        }, 135);
      }, wait);
    };
    schedule();
    return () => {
      window.clearTimeout(blinkTimer);
      window.clearTimeout(openTimer);
    };
  }, [mood]);

  // 60 FPS Astrolabe / Audio Waveform Halo + audio-driven mouth/rim-glow sync
  useEffect(() => {
    const canvas = haloCanvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dim = backdropMode ? 520 : compact ? 132 : 204;
    const dpr = Math.min(window.devicePixelRatio || 1, backdropMode ? 1.5 : 2);
    canvas.width = Math.round(dim * dpr);
    canvas.height = Math.round(dim * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    let raf = 0;
    let lastTime = performance.now();
    let angle = 0;
    let smoothVoice = 0;
    let smoothMic = 0;
    let haloActive = 0;
    let lastMouthToggle = 0;
    let curMouth = false;
    let pulseTick = 0;

    const loop = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTime) / 1000));
      lastTime = now;
      const expLerp = (rate: number) => 1 - Math.exp(-rate * dt);

      const m = moodRef.current;
      const e = energyFnRef.current ? energyFnRef.current() : ZERO_ENERGY;
      const rawVoice = m === "speaking" ? Math.max(0.08, e.voice) : e.voice;
      smoothVoice += (rawVoice - smoothVoice) * expLerp(14);
      smoothMic += ((m === "listening" ? e.mic : 0) - smoothMic) * expLerp(14);

      // Update speaking lip-sync smoothly (avoid high-frequency jitter)
      const wantOpen =
        m === "speaking"
          ? smoothVoice > 0.085 && (Math.sin(now * 0.022) > -0.25 || smoothVoice > 0.28)
          : false;
      if (wantOpen !== curMouth && now - lastMouthToggle > 75) {
        curMouth = wantOpen;
        lastMouthToggle = now;
        setIsMouthOpen(curMouth);
      }

      if (!backdropMode) {
        pulseTick++;
        if (pulseTick % 4 === 0) {
          setAudioPulse(Math.min(1, m === "listening" ? Math.max(smoothMic, 0.15) : smoothVoice));
        }
      }

      const speed =
        (m === "thinking" ? 1.32 : m === "speaking" ? 0.84 + smoothVoice * 1.2 : m === "sleeping" ? 0.18 : 0.3) * dt;
      angle += speed;

      const colors = moodColors(m, ambientMoodRef.current);
      const cx = dim / 2;
      const cy = dim / 2;
      ctx.clearRect(0, 0, dim, dim);

      if (backdropMode) {
        const desired = m === "speaking" || m === "listening" || smoothVoice > 0.025 || smoothMic > 0.025 ? 1 : 0;
        haloActive += (desired - haloActive) * expLerp(desired > haloActive ? 7 : 3.5);
        if (haloActive > 0.01) {
          const isListen = m === "listening" || (m !== "speaking" && smoothMic > smoothVoice);
          const energy = isListen
            ? Math.max(smoothMic, 0.16 + 0.06 * Math.sin(now * 0.004))
            : Math.max(smoothVoice, e.bass * 0.6);
          const strokeCol = isListen ? "#38bdf8" : "#d4a853";
          const secondaryCol = isListen ? "#7dd3fc" : "#fde68a";
          const baseR = dim * 0.34 + energy * dim * 0.025;

          ctx.save();
          ctx.translate(cx, cy);
          ctx.globalAlpha = haloActive * (0.42 + energy * 0.45);
          ctx.strokeStyle = strokeCol;
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          const steps = 96;
          for (let i = 0; i <= steps; i++) {
            const a = (i / steps) * Math.PI * 2;
            const wave =
              Math.sin(a * 3 + now * 0.002) * energy * 10 +
              Math.sin(a * 7 - now * 0.003) * energy * 6;
            const rr = baseR + wave;
            const x = Math.cos(a) * rr;
            const y = Math.sin(a) * rr;
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          }
          ctx.closePath();
          ctx.stroke();

          ctx.globalAlpha = haloActive * (0.28 + energy * 0.35);
          ctx.strokeStyle = secondaryCol;
          ctx.lineWidth = 1.1;
          ctx.beginPath();
          ctx.arc(0, 0, baseR + 18 + energy * 8, 0, Math.PI * 2);
          ctx.stroke();
          ctx.restore();
        }
        raf = window.requestAnimationFrame(loop);
        return;
      }

      const rOuter = dim * 0.46;
      const rInner = dim * 0.41;

      // Soft reactive radial aura behind head
      const aura = ctx.createRadialGradient(cx, cy, dim * 0.12, cx, cy, rOuter * (1.02 + smoothVoice * 0.12));
      aura.addColorStop(0, colors.glow);
      aura.addColorStop(1, "rgba(7, 11, 20, 0)");
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(cx, cy, rOuter * 1.08, 0, Math.PI * 2);
      ctx.fill();

      // Rotating brass astrolabe arc ticks
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(angle);
      ctx.strokeStyle = colors.primary;
      ctx.globalAlpha = m === "sleeping" ? 0.25 : 0.5 + smoothVoice * 0.35;
      ctx.lineWidth = 1.25;
      ctx.setLineDash([10, 14, 4, 14]);
      ctx.beginPath();
      ctx.arc(0, 0, rOuter, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);

      for (let i = 0; i < 4; i++) {
        const a = (i * Math.PI) / 2;
        ctx.fillStyle = i % 2 === 0 ? colors.primary : colors.secondary;
        ctx.beginPath();
        ctx.arc(Math.cos(a) * rOuter, Math.sin(a) * rOuter, i % 2 === 0 ? 2.4 : 1.7, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();

      // Counter-rotating inner celestial ring
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-angle * 1.35);
      ctx.strokeStyle = colors.secondary;
      ctx.globalAlpha = m === "sleeping" ? 0.16 : 0.32 + smoothVoice * 0.3;
      ctx.lineWidth = 1;
      ctx.setLineDash([22, 18]);
      ctx.beginPath();
      ctx.arc(0, 0, rInner + (m === "listening" ? smoothMic * 4 : smoothVoice * 5), 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      raf = window.requestAnimationFrame(loop);
    };

    raf = window.requestAnimationFrame(loop);
    return () => window.cancelAnimationFrame(raf);
  }, [compact, backdropMode]);

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const el = frameWrapRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const nx = ((e.clientX - rect.left) / Math.max(1, rect.width) - 0.5) * 2;
    const ny = ((e.clientY - rect.top) / Math.max(1, rect.height) - 0.5) * 2;
    setTilt({ x: nx * 3.5, y: ny * 2.5 });
  };

  const colors = moodColors(mood, ambientMood);
  const portraitSrc = isMouthOpen ? PORTRAIT_SPEAK : isBlinking ? PORTRAIT_BLINK : PORTRAIT_IDLE;
  const imgSize = compact ? 104 : 156;
  const haloSize = compact ? 132 : 204;

  const badgeText =
    statusLabel ||
    (mood === "speaking"
      ? "Speaking"
      : mood === "listening"
      ? "Listening"
      : mood === "thinking"
      ? "Thinking…"
      : mood === "sleeping"
      ? "Quiet Hours"
      : "Standby");

  if (backdropMode) {
    return (
      <div className={`relative flex h-full w-full items-center justify-center overflow-hidden ${className}`}>
        <canvas
          ref={haloCanvasRef}
          className="pointer-events-none absolute h-[92%] max-h-[680px] aspect-square"
          aria-hidden="true"
        />
        <img
          src={portraitSrc}
          alt="Metis"
          draggable={false}
          className={`relative h-[88%] max-h-[640px] aspect-square select-none object-contain transition-[filter] duration-300 ${
            mood === "sleeping" ? "brightness-90 saturate-90" : ""
          }`}
          style={{
            animation: "metisBreathe 8.5s ease-in-out infinite",
            maskImage: "radial-gradient(circle at 50% 48%, black 42%, transparent 74%)",
            WebkitMaskImage: "radial-gradient(circle at 50% 48%, black 42%, transparent 74%)",
          }}
        />
        <style>{`
          @keyframes metisBreathe {
            0%, 100% { transform: scale(1) translateY(0px); }
            50% { transform: scale(1.018) translateY(-1.5px); }
          }
        `}</style>
      </div>
    );
  }

  return (
    <div
      ref={frameWrapRef}
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setTilt({ x: 0, y: 0 })}
      className={`relative flex flex-col items-center justify-center overflow-hidden rounded-xl border border-slate-800/80 bg-[#070b14] ${
        compact ? "py-2 px-3" : "py-4 px-5"
      } ${className}`}
    >
      <div
        className="relative flex items-center justify-center"
        style={{ width: haloSize, height: haloSize }}
      >
        <canvas
          ref={haloCanvasRef}
          style={{ width: haloSize, height: haloSize }}
          className="pointer-events-none absolute inset-0"
          aria-hidden="true"
        />
        <div
          className="relative overflow-hidden rounded-full border transition-transform duration-200 ease-out"
          style={{
            width: imgSize,
            height: imgSize,
            borderColor: mood === "speaking" ? "rgba(212, 168, 83, 0.35)" : mood === "listening" ? "rgba(56, 189, 248, 0.32)" : "rgba(148, 163, 184, 0.12)",
            boxShadow: `0 0 ${16 + audioPulse * 28}px ${colors.glow}`,
            transform: `translate(${tilt.x}px, ${tilt.y}px) scale(${1 + audioPulse * 0.025})`,
          }}
        >
          <img
            src={portraitSrc}
            alt="Metis"
            draggable={false}
            className={`h-full w-full select-none object-cover transition-[filter] duration-300 ${
              mood === "sleeping" ? "brightness-75 saturate-75" : ""
            }`}
            style={{
              animation: "metisBreathe 8.5s ease-in-out infinite",
            }}
          />
          <div
            className="pointer-events-none absolute inset-0"
            style={{
              background:
                "radial-gradient(circle at 50% 44%, transparent 42%, rgba(6, 10, 20, 0.88) 100%)",
            }}
          />
        </div>
      </div>

      <div className="mt-1 flex items-center gap-1.5 text-[10.5px] font-medium tracking-wide">
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            mood === "speaking"
              ? "bg-[#d4a853] animate-pulse"
              : mood === "listening"
              ? "bg-[#38bdf8] animate-pulse"
              : mood === "thinking"
              ? "bg-amber-300 animate-ping"
              : mood === "sleeping"
              ? "bg-slate-600"
              : "bg-emerald-400/80"
          }`}
        />
        <span className="text-slate-300">{badgeText}</span>
      </div>

      <style>{`
        @keyframes metisBreathe {
          0%, 100% { transform: scale(1) translateY(0px); }
          50% { transform: scale(1.018) translateY(-1.5px); }
        }
      `}</style>
    </div>
  );
};
