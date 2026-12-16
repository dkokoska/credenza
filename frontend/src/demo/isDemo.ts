export const IS_DEMO_MODE = import.meta.env.VITE_DEMO_MODE === "true";

export const DEMO_STORAGE_PREFIX = "credenza_demo_v1:";

export function resetDemoState(): void {
  try {
    const keysToRemove: string[] = [];
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const k = window.localStorage.key(i);
      if (k && k.startsWith(DEMO_STORAGE_PREFIX)) {
        keysToRemove.push(k);
      }
    }
    for (const k of keysToRemove) {
      window.localStorage.removeItem(k);
    }
  } catch {
    // ignore storage failures
  }
  window.location.reload();
}

export function demoLiveOnlyError(feature: string): Error {
  return new Error(
    `${feature} requires a local Credenza server (this browser demo uses local sample data).`
  );
}
