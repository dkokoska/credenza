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

function encode16kMonoWav(chunks: Float32Array[], inputRate: number): RecordedWavAudio {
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
