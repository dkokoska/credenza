import { useSyncExternalStore } from "react";
import type { ReelQueueItem, ReelSponsorSegment, ReelVideoItem } from "./types";

export interface ReelContextVideo {
  video_id: string;
  title: string;
  channel_id?: string;
  channel_title: string;
  position_sec?: number;
}

export interface ReelInboxSnapshot {
  folderFilter: string;
  unwatchedOnly: boolean;
  hideShorts: boolean;
  includeCredenza: boolean;
  searchText: string;
  durationBucket: string;
  recencyDays: number | null;
  sortBy: string;
  viewMode: "grid" | "hubs";
  items: ReelVideoItem[];
  total: number;
  scrollY: number;
}

export const REEL_POPOUT_CHANNEL = "credenza-reel-popout";

export type ReelPopoutMessage =
  | {
      type: "play_video";
      videoId: string;
      startSeconds?: number;
      title?: string;
      channelId?: string;
      channelTitle?: string;
    }
  | { type: "seek_to"; videoId?: string; seconds: number }
  | { type: "pause" }
  | { type: "queue_updated" }
  | { type: "ping" }
  | { type: "popout_state"; alive: boolean; videoId: string | null; title?: string }
  | { type: "open_details"; videoId: string };

export interface ReelPlayerImperativeHandle {
  seekTo: (seconds: number) => void;
  getCurrentTime: () => number;
  getDuration: () => number;
  togglePlayPause: () => void;
  pause: () => void;
  setVolume?: (v: number) => void;
  setMuted?: (m: boolean) => void;
}

export interface ReelPlayerState {
  videoId: string | null;
  title: string;
  channelId: string;
  channelTitle: string;
  startSeconds: number;
  sponsorBlockEnabled: boolean;
  sponsorSegments: ReelSponsorSegment[];
  queue: ReelQueueItem[];
  contextList: ReelContextVideo[];
  returnHash: string;
  returnLabel: string;
  brightness: number; // 30..150
  volume: number; // 0..100
  muted: boolean;
  popoutAlive: boolean;
  popoutVideoId: string | null;
  inlineOverride: boolean;
  theaterSlotEl: HTMLDivElement | null;
}

const BRIGHTNESS_KEY = "reel_brightness";
const VOLUME_KEY = "reel_volume";
const POPOUT_SIZE_KEY = "reel_popout_size";

function readVolume(): number {
  try {
    const raw = window.localStorage.getItem(VOLUME_KEY);
    if (raw === null || raw === "") return 100;
    const n = Number(raw);
    return Number.isFinite(n) ? Math.max(0, Math.min(100, Math.round(n))) : 100;
  } catch {
    return 100;
  }
}

function readBrightness(): number {
  try {
    const raw = window.localStorage.getItem(BRIGHTNESS_KEY);
    if (!raw) return 100;
    const n = Number(raw);
    return Number.isFinite(n) ? Math.max(30, Math.min(150, Math.round(n))) : 100;
  } catch {
    return 100;
  }
}

function readPopoutSize(): { width: number; height: number } {
  const fallback = { width: 760, height: 470 };
  try {
    const raw = window.localStorage.getItem(POPOUT_SIZE_KEY);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw) as { width?: number; height?: number };
    const w = Number(parsed?.width);
    const h = Number(parsed?.height);
    return {
      width: Number.isFinite(w) ? Math.max(480, Math.min(1920, Math.round(w))) : fallback.width,
      height: Number.isFinite(h) ? Math.max(320, Math.min(1200, Math.round(h))) : fallback.height,
    };
  } catch {
    return fallback;
  }
}

function savePopoutSize(width: number, height: number): void {
  try {
    const clamped = {
      width: Math.max(480, Math.min(1920, Math.round(width))),
      height: Math.max(320, Math.min(1200, Math.round(height))),
    };
    window.localStorage.setItem(POPOUT_SIZE_KEY, JSON.stringify(clamped));
  } catch {
    // ignore
  }
}

let popoutBc: BroadcastChannel | null = null;
function postPopoutMessage(msg: ReelPopoutMessage): void {
  if (typeof BroadcastChannel === "undefined") return;
  try {
    if (!popoutBc) {
      popoutBc = new BroadcastChannel(REEL_POPOUT_CHANNEL);
    }
    popoutBc.postMessage(msg);
  } catch {
    // ignore BroadcastChannel errors
  }
}

let popoutWinRef: Window | null = null;

let state: ReelPlayerState = {
  videoId: null,
  title: "",
  channelId: "",
  channelTitle: "",
  startSeconds: 0,
  sponsorBlockEnabled: true,
  sponsorSegments: [],
  queue: [],
  contextList: [],
  returnHash: "#/reel/inbox",
  returnLabel: "Inbox",
  brightness: typeof window !== "undefined" ? readBrightness() : 100,
  volume: typeof window !== "undefined" ? readVolume() : 100,
  muted: false,
  popoutAlive: false,
  popoutVideoId: null,
  inlineOverride: false,
  theaterSlotEl: null,
};

let imperativeHandle: ReelPlayerImperativeHandle | null = null;
let inboxSnapshot: ReelInboxSnapshot | null = null;
const listeners = new Set<() => void>();

function emit(): void {
  for (const l of listeners) l();
}

export const reelPlayerStore = {
  getState: (): ReelPlayerState => state,

  subscribe: (listener: () => void): (() => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },

  registerHandle: (handle: ReelPlayerImperativeHandle | null): void => {
    imperativeHandle = handle;
  },

  seekTo: (seconds: number): void => {
    if (
      state.popoutAlive &&
      !state.inlineOverride &&
      state.popoutVideoId &&
      (!state.videoId || state.popoutVideoId === state.videoId)
    ) {
      postPopoutMessage({ type: "seek_to", videoId: state.popoutVideoId, seconds });
      return;
    }
    imperativeHandle?.seekTo(seconds);
  },

  getCurrentTime: (): number => imperativeHandle?.getCurrentTime() ?? 0,

  togglePlayPause: (): void => {
    imperativeHandle?.togglePlayPause();
  },

  pause: (): void => {
    imperativeHandle?.pause();
  },

  setTheaterSlot: (el: HTMLDivElement | null): void => {
    if (state.theaterSlotEl === el) return;
    state = { ...state, theaterSlotEl: el };
    emit();
  },

  setPopoutState: (alive: boolean, videoId: string | null, title?: string): void => {
    if (!alive) {
      popoutWinRef = null;
      state = {
        ...state,
        popoutAlive: false,
        popoutVideoId: null,
        inlineOverride: false,
      };
      emit();
      return;
    }
    const nextTitle =
      alive && videoId && state.videoId === videoId && title ? title : state.title;
    state = {
      ...state,
      popoutAlive: true,
      popoutVideoId: videoId,
      title: nextTitle,
    };
    emit();
  },

  setInlineOverride: (inline: boolean): void => {
    if (inline && state.popoutAlive) {
      postPopoutMessage({ type: "pause" });
    }
    state = { ...state, inlineOverride: inline };
    emit();
  },

  openVideo: (
    videoId: string,
    opts?: {
      title?: string;
      channelId?: string;
      channelTitle?: string;
      startSeconds?: number;
      returnHash?: string;
      returnLabel?: string;
      contextList?: ReelContextVideo[];
      inlineOverride?: boolean;
    }
  ): void => {
    state = {
      ...state,
      videoId,
      title: opts?.title !== undefined ? opts.title : (state.videoId === videoId ? state.title : ""),
      channelId: opts?.channelId !== undefined ? opts.channelId : (state.videoId === videoId ? state.channelId : ""),
      channelTitle: opts?.channelTitle !== undefined ? opts.channelTitle : (state.videoId === videoId ? state.channelTitle : ""),
      startSeconds: opts?.startSeconds ?? 0,
      returnHash: opts?.returnHash ?? state.returnHash,
      returnLabel: opts?.returnLabel ?? state.returnLabel,
      contextList: opts?.contextList ?? state.contextList,
      inlineOverride: opts?.inlineOverride !== undefined ? opts.inlineOverride : state.inlineOverride,
    };
    emit();
  },

  updateActiveMeta: (meta: { title?: string; channelId?: string; channelTitle?: string }): void => {
    state = {
      ...state,
      title: meta.title ?? state.title,
      channelId: meta.channelId ?? state.channelId,
      channelTitle: meta.channelTitle ?? state.channelTitle,
    };
    emit();
  },

  closePlayer: (): void => {
    state = {
      ...state,
      videoId: null,
      title: "",
      channelId: "",
      channelTitle: "",
      startSeconds: 0,
      sponsorSegments: [],
    };
    emit();
  },

  setSponsorBlock: (enabled: boolean, segments: ReelSponsorSegment[]): void => {
    state = { ...state, sponsorBlockEnabled: enabled, sponsorSegments: segments };
    emit();
  },

  setQueue: (queue: ReelQueueItem[], broadcast = true): void => {
    state = { ...state, queue };
    if (broadcast) {
      postPopoutMessage({ type: "queue_updated" });
    }
    emit();
  },

  setBrightness: (value: number): void => {
    const clamped = Math.max(30, Math.min(150, Math.round(value)));
    try {
      window.localStorage.setItem(BRIGHTNESS_KEY, String(clamped));
    } catch {
      // ignore
    }
    state = { ...state, brightness: clamped };
    emit();
  },

  setVolume: (value: number): void => {
    const clamped = Math.max(0, Math.min(100, Math.round(value)));
    try {
      window.localStorage.setItem(VOLUME_KEY, String(clamped));
    } catch {
      // ignore
    }
    const nextMuted = clamped > 0 ? false : state.muted;
    state = { ...state, volume: clamped, muted: nextMuted };
    imperativeHandle?.setVolume?.(clamped);
    if (clamped > 0) imperativeHandle?.setMuted?.(false);
    emit();
  },

  toggleMute: (): void => {
    const next = !state.muted;
    state = { ...state, muted: next };
    imperativeHandle?.setMuted?.(next);
    emit();
  },

  getAdjacentVideos: (): { prev: ReelContextVideo | null; next: ReelContextVideo | null } => {
    const list: ReelContextVideo[] =
      state.contextList.length > 0
        ? state.contextList
        : state.queue.map((q) => ({
            video_id: q.video_id,
            title: q.title,
            channel_id: q.channel_id || "",
            channel_title: q.channel_title,
            position_sec: q.position_sec,
          }));
    if (!state.videoId || list.length === 0) {
      return { prev: null, next: null };
    }
    const idx = list.findIndex((it) => it.video_id === state.videoId);
    if (idx < 0) {
      return { prev: null, next: list[0] ?? null };
    }
    return {
      prev: idx > 0 ? list[idx - 1] : null,
      next: idx + 1 < list.length ? list[idx + 1] : null,
    };
  },

  playInPopout: (
    videoId: string,
    opts?: {
      title?: string;
      channelId?: string;
      channelTitle?: string;
      startSeconds?: number;
      returnHash?: string;
      returnLabel?: string;
      contextList?: ReelContextVideo[];
    }
  ): boolean => {
    if (typeof window === "undefined" || window.innerWidth < 768) {
      return false;
    }
    imperativeHandle?.pause();
    state = {
      ...state,
      videoId,
      title: opts?.title !== undefined ? opts.title : (state.videoId === videoId ? state.title : ""),
      channelId: opts?.channelId !== undefined ? opts.channelId : (state.videoId === videoId ? state.channelId : ""),
      channelTitle: opts?.channelTitle !== undefined ? opts.channelTitle : (state.videoId === videoId ? state.channelTitle : ""),
      startSeconds: opts?.startSeconds ?? 0,
      returnHash: opts?.returnHash ?? state.returnHash,
      returnLabel: opts?.returnLabel ?? state.returnLabel,
      contextList: opts?.contextList ?? state.contextList,
      inlineOverride: false,
    };

    const alreadyOpen = state.popoutAlive || Boolean(popoutWinRef && !popoutWinRef.closed);
    if (alreadyOpen) {
      postPopoutMessage({
        type: "play_video",
        videoId,
        startSeconds: opts?.startSeconds ?? 0,
        title: opts?.title,
        channelId: opts?.channelId,
        channelTitle: opts?.channelTitle,
      });
      state = { ...state, popoutAlive: true, popoutVideoId: videoId };
      emit();
      return true;
    }

    const { width, height } = readPopoutSize();
    const cur = Math.max(0, Math.floor(opts?.startSeconds ?? 0));
    const url = `${window.location.pathname}#/reel/watch/${encodeURIComponent(videoId)}?popout=1&t=${cur}`;
    const win = window.open(
      url,
      "credenza-reel-popout",
      `width=${width},height=${height},menubar=no,toolbar=no,location=no,status=no`
    );
    if (!win) {
      emit();
      return false;
    }
    popoutWinRef = win;
    state = { ...state, popoutAlive: true, popoutVideoId: videoId };
    emit();
    return true;
  },

  openPopoutWindow: (): void => {
    if (!state.videoId) return;
    const cur = Math.max(0, Math.floor(imperativeHandle?.getCurrentTime() ?? state.startSeconds ?? 0));
    reelPlayerStore.playInPopout(state.videoId, {
      title: state.title,
      channelId: state.channelId,
      channelTitle: state.channelTitle,
      startSeconds: cur,
    });
  },

  focusPopout: (): void => {
    try {
      if (popoutWinRef && !popoutWinRef.closed) {
        popoutWinRef.focus();
      } else {
        window.open("", "credenza-reel-popout")?.focus();
      }
    } catch {
      // ignore
    }
  },

  savePopoutSize,

  pingPopout: (): void => {
    postPopoutMessage({ type: "ping" });
  },

  getInboxSnapshot: (): ReelInboxSnapshot | null => inboxSnapshot,
  setInboxSnapshot: (snap: ReelInboxSnapshot | null): void => {
    inboxSnapshot = snap;
  },
};

export function useReelPlayerState(): ReelPlayerState {
  return useSyncExternalStore(reelPlayerStore.subscribe, reelPlayerStore.getState);
}
