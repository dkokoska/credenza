/** Centralized BroadcastChannel helper for Credenza Studio <-> Desk Companion <-> Totem sync. */

export const COMPANION_CHANNEL_NAME = "credenza-companion";

export function postCompanionMessage(payload: Record<string, unknown>): void {
  if (typeof BroadcastChannel === "undefined") return;
  try {
    const ch = new BroadcastChannel(COMPANION_CHANNEL_NAME);
    ch.postMessage(payload);
    ch.close();
  } catch {
    // ignore BroadcastChannel failures in restricted contexts
  }
}

export function subscribeCompanionChannel(
  onMessage: (data: Record<string, unknown>) => void
): () => void {
  if (typeof BroadcastChannel === "undefined") {
    return () => {};
  }
  let ch: BroadcastChannel | null = null;
  try {
    ch = new BroadcastChannel(COMPANION_CHANNEL_NAME);
    ch.onmessage = (ev: MessageEvent) => {
      const data = ev.data;
      if (data && typeof data === "object") {
        onMessage(data as Record<string, unknown>);
      }
    };
    return () => {
      try {
        ch?.close();
      } catch {
        // ignore
      }
    };
  } catch {
    return () => {};
  }
}
