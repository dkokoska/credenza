export function arrayBufferToBase64(buf: ArrayBuffer): string {
  const bytes = new Uint8Array(buf);
  let bin = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(bin);
}

export function base64ToUint8Array(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    out[i] = bin.charCodeAt(i);
  }
  return out;
}

export function downsampleTo16kPcm16(input: Float32Array, inputRate: number): ArrayBuffer {
  if (inputRate <= 16000) {
    const buf = new ArrayBuffer(input.length * 2);
    const view = new DataView(buf);
    for (let i = 0; i < input.length; i++) {
      const s = Math.max(-1, Math.min(1, input[i]));
      view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return buf;
  }
  const ratio = inputRate / 16000;
  const outLen = Math.max(1, Math.floor(input.length / ratio));
  const buf = new ArrayBuffer(outLen * 2);
  const view = new DataView(buf);
  for (let i = 0; i < outLen; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += input[j];
      count++;
    }
    const avg = count > 0 ? sum / count : input[start] ?? 0;
    const s = Math.max(-1, Math.min(1, avg));
    view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return buf;
}

export function cleanTextForTts(raw: string): string {
  return (raw || "")
    .replace(/\[\[\s*REPLIES\s*:[\s\S]*?\]\]/gi, "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)]+)\)/g, "$1")
    .replace(/[*_`#>~]+/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function splitLongTtsChunk(text: string, maxLen = 260): string[] {
  const out: string[] = [];
  let rem = text.trim();
  while (rem.length > maxLen) {
    let cut = rem.lastIndexOf(" ", maxLen);
    if (cut < 60) cut = maxLen;
    out.push(rem.slice(0, cut).trim());
    rem = rem.slice(cut).trim();
  }
  if (rem) out.push(rem);
  return out;
}

export function extractReadyTtsSentences(buf: string, flush: boolean): { sentences: string[]; rest: string } {
  const sentences: string[] = [];
  let rest = buf;
  while (rest) {
    const m = /[.!?](?:\s+|\n+)|\n{2,}/.exec(rest);
    if (m && m.index !== undefined) {
      const end = m.index + m[0].length;
      const cand = rest.slice(0, end);
      const cleaned = cleanTextForTts(cand);
      if (cleaned.length >= 28 || flush) {
        if (cleaned) sentences.push(...splitLongTtsChunk(cleaned));
        rest = rest.slice(end);
        continue;
      }
      // Very short sentence (e.g. "Hi." or "Sure.") — wait for next sentence unless flushing
      const nextM = /[.!?](?:\s+|\n+)|\n{2,}/.exec(rest.slice(end));
      if (nextM && nextM.index !== undefined) {
        const end2 = end + nextM.index + nextM[0].length;
        const cleaned2 = cleanTextForTts(rest.slice(0, end2));
        if (cleaned2) sentences.push(...splitLongTtsChunk(cleaned2));
        rest = rest.slice(end2);
        continue;
      }
      break;
    }
    if (!flush && rest.length > 240) {
      let cut = rest.lastIndexOf(" ", 220);
      if (cut < 80) cut = 220;
      const cleaned = cleanTextForTts(rest.slice(0, cut));
      if (cleaned) sentences.push(...splitLongTtsChunk(cleaned));
      rest = rest.slice(cut).trimStart();
      continue;
    }
    break;
  }
  if (flush && rest.trim()) {
    const cleaned = cleanTextForTts(rest);
    if (cleaned) sentences.push(...splitLongTtsChunk(cleaned));
    rest = "";
  }
  return { sentences, rest };
}
