import { useSyncExternalStore } from "react";
import type { ReelQueueItem, ReelSponsorSegment, ReelVideoItem } from "./types";

interface DocumentPictureInPictureApi {
  requestWindow: (options?: { width?: number; height?: number }) => Promise<Window>;
  window?: Window | null;
}

export function supportsDocumentPiP(): boolean {
  return typeof window !== "undefined" && "documentPictureInPicture" in window;
}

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
  page?: number;
  pageSize?: number;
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
  startAudioFromGesture?: (videoId: string, startSeconds: number) => void;
}

export interface ReelPlayerState {
  videoId: string | null;
  title: string;
  channelId: string;
  channelTitle: string;
  thumbnailUrl: string;
  startSeconds: number;
  playbackMode: "video" | "audio";
  isPlaying: boolean;
  currentTime: number;
  duration: number;
  playbackRate: number;
  audioLoading: boolean;
  audioError: string | null;
  miniPlayerVisible: boolean;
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

export const VOLUME_SLIDER_MAX = 45;

/**
 * Piecewise-tapered slider mapping so 0–20% volume spans 44% of the track in 1% steps.
 * - 0..20  -> 0..20%   (1% step)
 * - 21..30 -> 22..40%  (2% step)
 * - 31..45 -> 44..100% (4% step)
 */
export function volumeSliderToPct(pos: number): number {
  const p = Math.max(0, Math.min(VOLUME_SLIDER_MAX, Math.round(pos)));
  if (p <= 20) return p;
  if (p <= 30) return 20 + (p - 20) * 2;
  return 40 + (p - 30) * 4;
}

export function volumePctToSlider(vol: number): number {
  const v = Math.max(0, Math.min(100, Math.round(vol)));
  if (v <= 20) return v;
  if (v <= 40) return Math.round(20 + (v - 20) / 2);
  return Math.round(30 + (v - 40) / 4);
}

const BRIGHTNESS_KEY = "reel_brightness";
const VOLUME_KEY = "reel_volume";
const POPOUT_SIZE_KEY = "reel_popout_size";
const PLAYBACK_MODE_KEY = "reel_playback_mode";

function readPlaybackMode(): "video" | "audio" {
  try {
    return window.localStorage.getItem(PLAYBACK_MODE_KEY) === "audio" ? "audio" : "video";
  } catch {
    return "video";
  }
}

function savePlaybackMode(mode: "video" | "audio"): void {
  try {
    window.localStorage.setItem(PLAYBACK_MODE_KEY, mode);
  } catch {
    // ignore
  }
}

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
  thumbnailUrl: "",
  startSeconds: 0,
  playbackMode: typeof window !== "undefined" ? readPlaybackMode() : "video",
  isPlaying: false,
  currentTime: 0,
  duration: 0,
  playbackRate: 1,
  audioLoading: false,
  audioError: null,
  miniPlayerVisible: false,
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
      thumbnailUrl?: string;
      startSeconds?: number;
      playbackMode?: "video" | "audio";
      returnHash?: string;
      returnLabel?: string;
      contextList?: ReelContextVideo[];
      inlineOverride?: boolean;
    }
  ): void => {
    const nextMode = opts?.playbackMode ?? state.playbackMode;
    const isSameVideo = state.videoId === videoId;
    const nextStart =
      opts?.startSeconds !== undefined
        ? opts.startSeconds
        : isSameVideo
        ? state.currentTime || state.startSeconds
        : 0;
    state = {
      ...state,
      videoId,
      title: opts?.title !== undefined ? opts.title : (isSameVideo ? state.title : ""),
      channelId: opts?.channelId !== undefined ? opts.channelId : (isSameVideo ? state.channelId : ""),
      channelTitle: opts?.channelTitle !== undefined ? opts.channelTitle : (isSameVideo ? state.channelTitle : ""),
      thumbnailUrl:
        opts?.thumbnailUrl !== undefined
          ? opts.thumbnailUrl
          : isSameVideo && state.thumbnailUrl
          ? state.thumbnailUrl
          : `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`,
      startSeconds: nextStart,
      currentTime: nextStart,
      playbackMode: nextMode,
      audioError: null,
      miniPlayerVisible: true,
      returnHash: opts?.returnHash ?? state.returnHash,
      returnLabel: opts?.returnLabel ?? state.returnLabel,
      contextList: opts?.contextList ?? state.contextList,
      inlineOverride: opts?.inlineOverride !== undefined ? opts.inlineOverride : true,
    };
    if (opts?.playbackMode) {
      savePlaybackMode(opts.playbackMode);
    }
    if (nextMode === "audio") {
      try {
        imperativeHandle?.startAudioFromGesture?.(videoId, nextStart);
      } catch {
        // ignore
      }
    }
    emit();
  },

  setPlaybackMode: (mode: "video" | "audio", opts?: { preserveTime?: boolean }): void => {
    if (state.playbackMode === mode) return;
    savePlaybackMode(mode);
    const preserve = opts?.preserveTime !== false;
    const cur = preserve ? Math.max(0, imperativeHandle?.getCurrentTime() || state.currentTime || state.startSeconds || 0) : state.startSeconds;
    const vid = state.videoId;
    try {
      imperativeHandle?.pause();
    } catch {
      // ignore
    }
    state = {
      ...state,
      playbackMode: mode,
      startSeconds: cur,
      currentTime: cur,
      inlineOverride: true,
      audioError: null,
    };
    if (mode === "audio" && vid) {
      try {
        imperativeHandle?.startAudioFromGesture?.(vid, cur);
      } catch {
        // ignore
      }
    }
    emit();
  },

  setPlaybackProgress: (currentTime: number, duration: number, isPlaying: boolean): void => {
    const ct = Number.isFinite(currentTime) && currentTime >= 0 ? currentTime : state.currentTime;
    const dur = Number.isFinite(duration) && duration >= 0 ? duration : state.duration;
    if (
      Math.abs(ct - state.currentTime) < 0.2 &&
      Math.abs(dur - state.duration) < 0.5 &&
      isPlaying === state.isPlaying
    ) {
      return;
    }
    state = { ...state, currentTime: ct, duration: dur, isPlaying };
    emit();
  },

  setPlaybackRate: (rate: number): void => {
    const clamped = Math.max(0.5, Math.min(3, Math.round(rate * 100) / 100));
    state = { ...state, playbackRate: clamped };
    emit();
  },

  setAudioStatus: (loading: boolean, error: string | null): void => {
    if (state.audioLoading === loading && state.audioError === error) return;
    state = { ...state, audioLoading: loading, audioError: error };
    emit();
  },

  updateActiveMeta: (meta: { title?: string; channelId?: string; channelTitle?: string; thumbnailUrl?: string }): void => {
    state = {
      ...state,
      title: meta.title ?? state.title,
      channelId: meta.channelId ?? state.channelId,
      channelTitle: meta.channelTitle ?? state.channelTitle,
      thumbnailUrl: meta.thumbnailUrl ?? state.thumbnailUrl,
    };
    emit();
  },

  closePlayer: (): void => {
    try {
      imperativeHandle?.pause();
    } catch {
      // ignore
    }
    state = {
      ...state,
      videoId: null,
      title: "",
      channelId: "",
      channelTitle: "",
      thumbnailUrl: "",
      startSeconds: 0,
      currentTime: 0,
      duration: 0,
      isPlaying: false,
      audioLoading: false,
      audioError: null,
      miniPlayerVisible: false,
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

  nudgeVolume: (delta: number): void => {
    reelPlayerStore.setVolume((state.muted ? 0 : state.volume) + delta);
  },

  toggleMute: (): void => {
    const next = !state.muted;
    const nextVol = !next && state.volume === 0 ? 5 : state.volume;
    if (!next && state.volume === 0) {
      try {
        window.localStorage.setItem(VOLUME_KEY, String(nextVol));
      } catch {
        // ignore
      }
      imperativeHandle?.setVolume?.(nextVol);
    }
    state = { ...state, muted: next, volume: nextVol };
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

  openDocumentPiP: async (): Promise<boolean> => {
    if (!state.videoId || !supportsDocumentPiP()) return false;
    const dpip = (window as unknown as { documentPictureInPicture?: DocumentPictureInPictureApi })
      .documentPictureInPicture;
    if (!dpip) return false;

    const cur = Math.max(0, Math.floor(imperativeHandle?.getCurrentTime() ?? state.startSeconds ?? 0));
    const { width, height } = readPopoutSize();
    const vid = state.videoId;
    const videoTitle = state.title;

    if (popoutWinRef && !popoutWinRef.closed) {
      try {
        popoutWinRef.close();
      } catch {
        // ignore
      }
      popoutWinRef = null;
    }
    imperativeHandle?.pause();

    try {
      const pipWin = await dpip.requestWindow({ width, height });
      pipWin.document.title = videoTitle ? `${videoTitle} — Reel` : "Reel Player";
      pipWin.document.documentElement.style.cssText =
        "margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:#020617;";
      pipWin.document.body.style.cssText =
        "margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:#020617;";

      const iframe = pipWin.document.createElement("iframe");
      iframe.src = `${window.location.origin}${window.location.pathname}#/reel/watch/${encodeURIComponent(vid)}?popout=1&pip=1&t=${cur}`;
      iframe.allow = "autoplay; fullscreen; picture-in-picture; encrypted-media";
      iframe.allowFullscreen = true;
      iframe.style.cssText =
        "width:100vw;height:100vh;border:0;display:block;background:#020617;";
      pipWin.document.body.appendChild(iframe);

      pipWin.addEventListener("pagehide", () => {
        try {
          if (pipWin.outerWidth > 200 && pipWin.outerHeight > 120) {
            window.localStorage.setItem(
              POPOUT_SIZE_KEY,
              JSON.stringify({ width: pipWin.outerWidth, height: pipWin.outerHeight })
            );
          }
        } catch {
          // ignore
        }
        if (popoutWinRef === pipWin) {
          popoutWinRef = null;
          state = { ...state, popoutAlive: false, popoutVideoId: null };
          emit();
        }
      });

      popoutWinRef = pipWin;
      state = { ...state, popoutAlive: true, popoutVideoId: vid, inlineOverride: false };
      emit();
      return true;
    } catch {
      return false;
    }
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
