import { DEMO_STORAGE_PREFIX } from "./isDemo";

export interface DemoParsedRequest {
  url: string;
  path: string;
  query: URLSearchParams;
  method: string;
  body: unknown;
}

export function peekSlice<T>(name: string): T | null {
  try {
    const raw = window.localStorage.getItem(`${DEMO_STORAGE_PREFIX}${name}`);
    if (raw) {
      return JSON.parse(raw) as T;
    }
  } catch {
    // ignore storage read/parse errors
  }
  return null;
}

export function loadSlice<T>(name: string, factory: () => T): T {
  try {
    const raw = window.localStorage.getItem(`${DEMO_STORAGE_PREFIX}${name}`);
    if (raw) {
      return JSON.parse(raw) as T;
    }
  } catch {
    // ignore storage read/parse errors
  }
  const initial = factory();
  saveSlice(name, initial);
  return initial;
}

export function saveSlice<T>(name: string, value: T): void {
  try {
    window.localStorage.setItem(`${DEMO_STORAGE_PREFIX}${name}`, JSON.stringify(value));
  } catch {
    // ignore quota / private-browsing errors
  }
}

export function parseBody<T = Record<string, unknown>>(options?: RequestInit): T {
  if (!options?.body) return {} as T;
  if (typeof options.body === "string") {
    try {
      return JSON.parse(options.body) as T;
    } catch {
      return {} as T;
    }
  }
  return {} as T;
}

export function parseDemoRequest(url: string, options?: RequestInit): DemoParsedRequest {
  const qIdx = url.indexOf("?");
  const rawPath = qIdx >= 0 ? url.slice(0, qIdx) : url;
  const path = rawPath.length > 1 ? rawPath.replace(/\/+$/, "") : rawPath;
  const query = new URLSearchParams(qIdx >= 0 ? url.slice(qIdx + 1) : "");
  const method = (options?.method || "GET").toUpperCase();
  const body = parseBody(options);
  return { url, path, query, method, body };
}

export function nextNumericId(items: Array<{ id: number }>, floor = 1): number {
  let max = floor - 1;
  for (const item of items) {
    if (typeof item.id === "number" && item.id > max) max = item.id;
  }
  return max + 1;
}

export function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export function nowIso(): string {
  return new Date().toISOString();
}
