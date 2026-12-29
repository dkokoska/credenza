import type { MetisUiCommand } from "./types";
import type { NudgeSpeakerSurface } from "./moodAudioLock";

export interface LiveTranscriptItem {
  id: string;
  role: "user" | "assistant";
  text: string;
}

export interface UseMetisControllerOptions {
  surface: "main" | "companion";
  audioSurface?: NudgeSpeakerSurface;
  activeContext?: Record<string, unknown>;
  onNavigateMain?: (hash: string) => void;
  onDeskCommand?: (cmd: MetisUiCommand) => void;
}

export interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((ev: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>; resultIndex: number }) => void) | null;
  onerror: ((ev: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export type MetisChimeKind =
  | "wake"
  | "nudge"
  | "sleep"
  | "mood_lively"
  | "mood_calm"
  | "mood_war_room"
  | "mood_socratic"
  | "mood_radio_dj";

export interface StreamTtsQueueItem {
  bufferPromise: Promise<AudioBuffer | null>;
}

export interface StreamTtsSession {
  seq: number;
  messageId: string;
  rawBuf: string;
  pendingTexts: string[];
  queue: StreamTtsQueueItem[];
  inFlight: number;
  finishedInput: boolean;
  playing: boolean;
  anyQueued: boolean;
}
