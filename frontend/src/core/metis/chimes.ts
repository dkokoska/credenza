import type { MetisChimeKind } from "./controllerTypes";

const CHIME_SPECS: Record<MetisChimeKind, { freqs: number[]; gain: number; step: number; dur: number }> = {
  wake: { freqs: [587.33, 880], gain: 0.11, step: 0.09, dur: 0.25 },
  nudge: { freqs: [659.25, 987.77], gain: 0.11, step: 0.09, dur: 0.25 },
  sleep: { freqs: [523.25, 392.0], gain: 0.1, step: 0.09, dur: 0.25 },
  mood_lively: { freqs: [698.46, 1046.5], gain: 0.065, step: 0.075, dur: 0.2 },
  mood_calm: { freqs: [440, 554.37], gain: 0.055, step: 0.1, dur: 0.26 },
  mood_war_room: { freqs: [523.25, 493.88, 659.25], gain: 0.07, step: 0.065, dur: 0.18 },
  mood_socratic: { freqs: [493.88, 739.99], gain: 0.06, step: 0.095, dur: 0.24 },
  mood_radio_dj: { freqs: [392.0, 493.88, 587.33], gain: 0.065, step: 0.075, dur: 0.22 },
};

export function playMetisChime(kind: MetisChimeKind, volume = 1): void {
  if (volume <= 0.001) return;
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const s = CHIME_SPECS[kind] || CHIME_SPECS.mood_calm;
    const scaledGain = Math.max(0.001, s.gain * Math.max(0, Math.min(1, volume)));
    s.freqs.forEach((f, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = f;
      const t0 = ctx.currentTime + idx * s.step;
      gain.gain.setValueAtTime(0.001, t0);
      gain.gain.exponentialRampToValueAtTime(scaledGain, t0 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, t0 + s.dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(t0);
      osc.stop(t0 + s.dur + 0.02);
    });
    window.setTimeout(() => void ctx.close().catch(() => undefined), 1000);
  } catch {
    // ignore WebAudio restrictions
  }
}
