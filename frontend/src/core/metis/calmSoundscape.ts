export type CalmSoundscapeMode = "off" | "rain" | "hearth" | "hum";

const STORAGE_KEY = "credenza_calm_soundscape_v1";
const MIN_VOL = 0.05;
const MAX_VOL = 0.5;
const DEFAULT_VOL = 0.2;

interface StoredPrefs {
  volume?: number;
  lastSound?: Exclude<CalmSoundscapeMode, "off">;
}

function readPrefs(): StoredPrefs {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as StoredPrefs;
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function writePrefs(prefs: StoredPrefs): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
  } catch {
    // ignore storage errors
  }
}

function clampVolume(vol: number): number {
  if (!Number.isFinite(vol)) return DEFAULT_VOL;
  return Math.max(MIN_VOL, Math.min(MAX_VOL, vol));
}

function createNoiseBuffer(ctx: AudioContext, durationSec: number, kind: "pink" | "hearth"): AudioBuffer {
  const len = Math.floor(ctx.sampleRate * durationSec);
  const buf = ctx.createBuffer(1, len, ctx.sampleRate);
  const data = buf.getChannelData(0);

  if (kind === "pink") {
    let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
    for (let i = 0; i < len; i++) {
      const white = Math.random() * 2 - 1;
      b0 = 0.99886 * b0 + white * 0.0555179;
      b1 = 0.99332 * b1 + white * 0.0750759;
      b2 = 0.96900 * b2 + white * 0.1538520;
      b3 = 0.86650 * b3 + white * 0.3104856;
      b4 = 0.55000 * b4 + white * 0.5329522;
      b5 = -0.7616 * b5 - white * 0.0168980;
      data[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.08;
      b6 = white * 0.115926;
    }
  } else {
    // Warm brown rumble + sparse gentle crackles
    let lastOut = 0;
    for (let i = 0; i < len; i++) {
      const white = Math.random() * 2 - 1;
      lastOut = (lastOut + 0.02 * white) / 1.02;
      let sample = lastOut * 2.2;
      if (Math.random() < 0.00045) {
        sample += (Math.random() * 2 - 1) * 0.32;
      }
      data[i] = Math.max(-0.9, Math.min(0.9, sample));
    }
  }

  // Smooth loop seam (80ms crossfade at edges)
  const fade = Math.min(Math.floor(ctx.sampleRate * 0.08), Math.floor(len / 8));
  for (let i = 0; i < fade; i++) {
    const t = i / fade;
    const endIdx = len - fade + i;
    const blended = data[endIdx] * (1 - t) + data[i] * t;
    data[i] = blended;
    data[endIdx] = data[endIdx] * (1 - t) + data[0] * t;
  }
  return buf;
}

class CalmSoundscapeEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private activeNodes: AudioNode[] = [];
  private stopFns: Array<() => void> = [];
  private mode: CalmSoundscapeMode = "off";
  private volume: number;
  private ducked = false;

  constructor() {
    const prefs = readPrefs();
    this.volume = clampVolume(prefs.volume ?? DEFAULT_VOL);
  }

  private ensureContext(): AudioContext | null {
    if (typeof window === "undefined") return null;
    if (!this.ctx) {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) return null;
      this.ctx = new AudioCtx();
    }
    if (this.ctx.state === "suspended") {
      void this.ctx.resume().catch(() => undefined);
    }
    return this.ctx;
  }

  private teardownNodes(): void {
    for (const fn of this.stopFns) {
      try {
        fn();
      } catch {
        // ignore
      }
    }
    this.stopFns = [];
    for (const n of this.activeNodes) {
      try {
        n.disconnect();
      } catch {
        // ignore
      }
    }
    this.activeNodes = [];
    if (this.masterGain) {
      try {
        this.masterGain.disconnect();
      } catch {
        // ignore
      }
      this.masterGain = null;
    }
  }

  private applyTargetGain(): void {
    if (!this.ctx || !this.masterGain) return;
    const target = this.mode === "off" ? 0 : this.ducked ? this.volume * 0.18 : this.volume;
    const now = this.ctx.currentTime;
    this.masterGain.gain.cancelScheduledValues(now);
    this.masterGain.gain.setTargetAtTime(target, now, this.ducked ? 0.12 : 0.35);
  }

  public setMode(nextMode: CalmSoundscapeMode): void {
    if (nextMode === this.mode) return;
    this.mode = nextMode;
    if (nextMode !== "off") {
      writePrefs({ ...readPrefs(), lastSound: nextMode, volume: this.volume });
    }
    this.teardownNodes();
    if (nextMode === "off") return;

    const ctx = this.ensureContext();
    if (!ctx) return;

    const master = ctx.createGain();
    master.gain.setValueAtTime(0.0001, ctx.currentTime);
    master.connect(ctx.destination);
    this.masterGain = master;

    if (nextMode === "rain") {
      const src = ctx.createBufferSource();
      src.buffer = createNoiseBuffer(ctx, 4.0, "pink");
      src.loop = true;

      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.value = 900;
      bp.Q.value = 0.6;

      const lp = ctx.createBiquadFilter();
      lp.type = "lowpass";
      lp.frequency.value = 2600;

      const lfo = ctx.createOscillator();
      lfo.type = "sine";
      lfo.frequency.value = 0.08;
      const lfoGain = ctx.createGain();
      lfoGain.gain.value = 260;

      lfo.connect(lfoGain);
      lfoGain.connect(bp.frequency);
      src.connect(bp);
      bp.connect(lp);
      lp.connect(master);

      src.start();
      lfo.start();
      this.activeNodes.push(src, bp, lp, lfo, lfoGain);
      this.stopFns.push(() => src.stop(), () => lfo.stop());
    } else if (nextMode === "hearth") {
      const src = ctx.createBufferSource();
      src.buffer = createNoiseBuffer(ctx, 4.0, "hearth");
      src.loop = true;

      const lp = ctx.createBiquadFilter();
      lp.type = "lowpass";
      lp.frequency.value = 220;

      const warmGain = ctx.createGain();
      warmGain.gain.value = 1.45;

      src.connect(lp);
      lp.connect(warmGain);
      warmGain.connect(master);

      src.start();
      this.activeNodes.push(src, lp, warmGain);
      this.stopFns.push(() => src.stop());
    } else if (nextMode === "hum") {
      // Serene Observatory triad (A2 + E3 + A3)
      const freqs = [110, 164.81, 220];
      const lp = ctx.createBiquadFilter();
      lp.type = "lowpass";
      lp.frequency.value = 300;
      lp.connect(master);

      const lfo = ctx.createOscillator();
      lfo.type = "sine";
      lfo.frequency.value = 0.1; // 10s cycle
      const lfoGain = ctx.createGain();
      lfoGain.gain.value = 55;
      lfo.connect(lfoGain);
      lfoGain.connect(lp.frequency);
      lfo.start();
      this.activeNodes.push(lp, lfo, lfoGain);
      this.stopFns.push(() => lfo.stop());

      freqs.forEach((f, idx) => {
        const osc = ctx.createOscillator();
        osc.type = idx === 1 ? "triangle" : "sine";
        osc.frequency.value = f;
        const g = ctx.createGain();
        g.gain.value = idx === 0 ? 0.24 : idx === 1 ? 0.1 : 0.08;
        osc.connect(g);
        g.connect(lp);
        osc.start();
        this.activeNodes.push(osc, g);
        this.stopFns.push(() => osc.stop());
      });
    }

    this.applyTargetGain();
  }

  public setVolume(nextVol: number): void {
    this.volume = clampVolume(nextVol);
    writePrefs({ ...readPrefs(), volume: this.volume });
    this.applyTargetGain();
  }

  public setDucked(ducked: boolean): void {
    if (this.ducked === ducked) return;
    this.ducked = ducked;
    this.applyTargetGain();
  }

  public stop(): void {
    this.mode = "off";
    this.teardownNodes();
  }

  public getState(): { mode: CalmSoundscapeMode; volume: number; ducked: boolean } {
    return { mode: this.mode, volume: this.volume, ducked: this.ducked };
  }
}

export const calmSoundscape = new CalmSoundscapeEngine();
