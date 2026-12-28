/**
 * Lightweight offline 16 kHz mono RIFF/WAVE audio recorder for local Gemma 4 E4B input.
 * Captures browser mic audio locally in memory and emits a 16-bit PCM WAV base64 payload.
 */

export interface RecordedWavAudio {
  wavBase64: string;
  durationSec: number;
}

export interface LocalAudioRecorderSession {
  stop: () => Promise<RecordedWavAudio>;
  cancel: () => void;
}

function arrayBufferToBase64(buf: ArrayBuffer): string {
  const bytes = new Uint8Array(buf);
  let bin = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(bin);
}

export function encode16kMonoWav(chunks: Float32Array[], inputRate: number): RecordedWavAudio {
  let totalInputSamples = 0;
  for (const c of chunks) totalInputSamples += c.length;

  const targetRate = 16000;
  const durationSec = inputRate > 0 ? totalInputSamples / inputRate : 0;
  const ratio = inputRate > targetRate ? inputRate / targetRate : 1;
  const outSamples = Math.max(0, Math.floor(totalInputSamples / ratio));

  // Merge input chunks once for simple contiguous indexing
  const merged = new Float32Array(totalInputSamples);
  let offset = 0;
  for (const c of chunks) {
    merged.set(c, offset);
    offset += c.length;
  }

  const dataBytes = outSamples * 2;
  const wavBuf = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(wavBuf);

  const writeStr = (pos: number, txt: string) => {
    for (let i = 0; i < txt.length; i++) {
      view.setUint8(pos + i, txt.charCodeAt(i));
    }
  };

  // Standard 44-byte RIFF/WAVE PCM16 mono header
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + dataBytes, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true); // PCM subchunk size
  view.setUint16(20, 1, true); // PCM format = 1
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, targetRate, true);
  view.setUint32(28, targetRate * 2, true); // byte rate
  view.setUint16(32, 2, true); // block align
  view.setUint16(34, 16, true); // bits per sample
  writeStr(36, "data");
  view.setUint32(40, dataBytes, true);

  for (let i = 0; i < outSamples; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(totalInputSamples, Math.max(start + 1, Math.floor((i + 1) * ratio)));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += merged[j];
      count++;
    }
    const sample = Math.max(-1, Math.min(1, count > 0 ? sum / count : 0));
    view.setInt16(44 + i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
  }

  return {
    wavBase64: arrayBufferToBase64(wavBuf),
    durationSec,
  };
}

export async function startLocalWavRecorder(): Promise<LocalAudioRecorderSession> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error("Microphone recording is unavailable in this browser.");
  }

  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const AudioCtx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtx) {
    stream.getTracks().forEach((t) => t.stop());
    throw new Error("Web Audio API is unavailable in this browser.");
  }

  const ctx = new AudioCtx();
  const source = ctx.createMediaStreamSource(stream);
  const processor = ctx.createScriptProcessor(4096, 1, 1);
  const muteGain = ctx.createGain();
  muteGain.gain.value = 0;

  const chunks: Float32Array[] = [];
  let closed = false;

  processor.onaudioprocess = (ev) => {
    if (closed) return;
    const ch = ev.inputBuffer.getChannelData(0);
    if (ch && ch.length > 0) {
      chunks.push(new Float32Array(ch));
    }
  };

  source.connect(processor);
  processor.connect(muteGain);
  muteGain.connect(ctx.destination);

  const cleanup = async () => {
    if (closed) return;
    closed = true;
    try {
      processor.disconnect();
      source.disconnect();
      muteGain.disconnect();
    } catch {
      // ignore
    }
    stream.getTracks().forEach((t) => t.stop());
    await ctx.close().catch(() => undefined);
  };

  return {
    stop: async () => {
      const rate = ctx.sampleRate || 48000;
      await cleanup();
      return encode16kMonoWav(chunks, rate);
    },
    cancel: () => {
      void cleanup();
    },
  };
}

export interface TabAudioChunkSession {
  sourceLabel: string;
  stop: () => Promise<void>;
}

/**
 * Capture live Chrome tab/desktop audio via getDisplayMedia and emit rolling
 * 16 kHz mono WAV chunks (skipping pure silence) for local faster-whisper.
 */
export async function startTabAudioChunkRecorder(opts: {
  chunkMs?: number;
  silenceRmsThreshold?: number;
  onChunk: (wav: RecordedWavAudio) => void;
  onEnded?: () => void;
  onAnalyserReady?: (analyser: AnalyserNode, bins: Uint8Array<ArrayBuffer>) => void;
}): Promise<TabAudioChunkSession> {
  if (!navigator.mediaDevices?.getDisplayMedia) {
    throw new Error("Tab audio sharing is unavailable in this browser.");
  }

  const stream = await navigator.mediaDevices.getDisplayMedia({
    video: { frameRate: 1 },
    audio: true,
  });

  const audioTracks = stream.getAudioTracks();
  if (audioTracks.length === 0) {
    stream.getTracks().forEach((t) => t.stop());
    throw new Error(
      "No audio shared — pick a Chrome tab (or screen) and check 'Share tab audio'."
    );
  }

  const AudioCtx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtx) {
    stream.getTracks().forEach((t) => t.stop());
    throw new Error("Web Audio API is unavailable in this browser.");
  }

  const audioOnlyStream = new MediaStream(audioTracks);
  const ctx = new AudioCtx();
  if (ctx.state === "suspended") {
    await ctx.resume().catch(() => undefined);
  }
  const source = ctx.createMediaStreamSource(audioOnlyStream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 256;
  analyser.smoothingTimeConstant = 0.72;
  const bins = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
  source.connect(analyser);
  opts.onAnalyserReady?.(analyser, bins);

  const processor = ctx.createScriptProcessor(4096, 1, 1);
  const muteGain = ctx.createGain();
  muteGain.gain.value = 0;

  const chunkMs = Math.max(2500, opts.chunkMs ?? 6000);
  const silenceRms = opts.silenceRmsThreshold ?? 0.004;
  const sampleRate = ctx.sampleRate || 48000;
  let pending: Float32Array[] = [];
  let pendingSamples = 0;
  const samplesPerChunk = Math.floor((sampleRate * chunkMs) / 1000);
  let closed = false;

  const flushChunk = () => {
    if (pending.length === 0 || pendingSamples === 0) return;
    const toSend = pending;
    const count = pendingSamples;
    pending = [];
    pendingSamples = 0;

    let sumSq = 0;
    for (const arr of toSend) {
      for (let i = 0; i < arr.length; i++) {
        sumSq += arr[i] * arr[i];
      }
    }
    const rms = Math.sqrt(sumSq / Math.max(1, count));
    if (rms < silenceRms) return;
    opts.onChunk(encode16kMonoWav(toSend, sampleRate));
  };

  processor.onaudioprocess = (ev) => {
    if (closed) return;
    const ch = ev.inputBuffer.getChannelData(0);
    if (!ch || ch.length === 0) return;
    pending.push(new Float32Array(ch));
    pendingSamples += ch.length;
    if (pendingSamples >= samplesPerChunk) {
      flushChunk();
    }
  };

  source.connect(processor);
  processor.connect(muteGain);
  muteGain.connect(ctx.destination);

  const sourceLabel =
    audioTracks[0]?.label?.trim() ||
    stream.getVideoTracks()[0]?.label?.trim() ||
    "Tab Audio";

  const cleanup = async (flush: boolean) => {
    if (closed) return;
    if (flush && pendingSamples > Math.floor(sampleRate * 1.2)) {
      flushChunk();
    }
    closed = true;
    try {
      processor.disconnect();
      source.disconnect();
      analyser.disconnect();
      muteGain.disconnect();
    } catch {
      // ignore
    }
    stream.getTracks().forEach((t) => t.stop());
    await ctx.close().catch(() => undefined);
  };

  const handleTrackEnd = () => {
    if (!closed) {
      void cleanup(true).finally(() => opts.onEnded?.());
    }
  };
  for (const t of stream.getTracks()) {
    t.onended = handleTrackEnd;
  }

  return {
    sourceLabel,
    stop: async () => {
      await cleanup(true);
    },
  };
}
