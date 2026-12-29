export interface DeskRequestedVideo {
  url: string;
  title: string;
  channel_name?: string;
  source?: string;
  thumbnail_url?: string | null;
  nonce: number;
}

export const DESK_PENDING_VIDEO_STORAGE_KEY = "credenza_desk_pending_video";

let presenceChannel: BroadcastChannel | null = null;
let lastCompanionSeenAt = 0;

function ensurePresenceChannel(): BroadcastChannel | null {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") {
    return null;
  }
  if (presenceChannel) return presenceChannel;
  try {
    const ch = new BroadcastChannel("credenza-companion");
    ch.onmessage = (ev: MessageEvent) => {
      const data = ev.data as Record<string, unknown> | null;
      if (!data) return;
      if (data.type === "companion_presence") {
        lastCompanionSeenAt = data.open === true ? Date.now() : 0;
      } else if (data.type === "close_companion") {
        lastCompanionSeenAt = 0;
      }
    };
    presenceChannel = ch;
    ch.postMessage({ type: "companion_ping" });
    return ch;
  } catch {
    return null;
  }
}

export function pingCompanionDock(): void {
  const ch = ensurePresenceChannel();
  if (!ch) return;
  try {
    ch.postMessage({ type: "companion_ping" });
  } catch {
    // ignore
  }
}

export function isCompanionDockOpen(): boolean {
  ensurePresenceChannel();
  return lastCompanionSeenAt > 0 && Date.now() - lastCompanionSeenAt < 12_000;
}

export function sendVideoToCompanionDock(
  input: Omit<DeskRequestedVideo, "nonce">
): "sent" | "opened" | "blocked" {
  const req: DeskRequestedVideo = {
    url: input.url,
    title: input.title,
    channel_name: input.channel_name,
    source: input.source,
    thumbnail_url: input.thumbnail_url ?? null,
    nonce: Date.now(),
  };

  const ch = ensurePresenceChannel();
  if (ch) {
    try {
      ch.postMessage({ type: "play_video", video: req });
    } catch {
      // ignore
    }
  }

  if (isCompanionDockOpen()) {
    return "sent";
  }

  try {
    localStorage.setItem(DESK_PENDING_VIDEO_STORAGE_KEY, JSON.stringify(req));
  } catch {
    // ignore storage errors
  }

  const url = `${window.location.origin}${window.location.pathname}#/companion?popout=1&app=watchroom&automove=1`;
  const popupWidth = Math.min(2560, Math.max(1280, window.screen.availWidth - 40));
  const pop = window.open(
    url,
    "credenza-desk-companion",
    `popup=yes,width=${popupWidth},height=680,menubar=no,toolbar=no,location=no,status=no,resizable=yes`
  );
  if (pop) {
    pop.focus();
    return "opened";
  }
  return "blocked";
}

export function consumePendingDeskVideo(): DeskRequestedVideo | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(DESK_PENDING_VIDEO_STORAGE_KEY);
    if (!raw) return null;
    localStorage.removeItem(DESK_PENDING_VIDEO_STORAGE_KEY);
    const parsed = JSON.parse(raw) as Partial<DeskRequestedVideo> | null;
    if (!parsed || typeof parsed.url !== "string" || !parsed.url.trim()) return null;
    if (typeof parsed.nonce !== "number" || Date.now() - parsed.nonce > 60_000) return null;
    return {
      url: parsed.url.trim(),
      title: typeof parsed.title === "string" && parsed.title.trim() ? parsed.title : "Video",
      channel_name: typeof parsed.channel_name === "string" ? parsed.channel_name : undefined,
      source: typeof parsed.source === "string" ? parsed.source : undefined,
      thumbnail_url: parsed.thumbnail_url ?? null,
      nonce: parsed.nonce,
    };
  } catch {
    return null;
  }
}
