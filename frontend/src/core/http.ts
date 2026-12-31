import { OPTIONAL_APP_PLUGINS } from "./plugins";

const DEFAULT_TIMEOUT_MS = 90_000;
const DEFAULT_GET_CACHE_TTL_MS = 15_000;
const MAX_CACHE_ENTRIES = 300;

interface CacheEntry {
  ts: number;
  data: unknown;
}

const GET_CACHE = new Map<string, CacheEntry>();
const IN_FLIGHT_GETS = new Map<string, Promise<unknown>>();
let lastAlphaLockDispatchMs = 0;

const LIVE_EXACT_PATHS = new Set<string>([
  "/api/health",
  "/api/metis/state",
  "/api/system/spotify/player",
  "/api/alpha-lock/status",
  "/api/system/jobs",
]);

const READ_ONLY_POST_PREFIXES = [
  "/api/system/local-llm/probe",
  "/api/chef/tonight",
  "/api/chef/discover/roulette",
  ...OPTIONAL_APP_PLUGINS.flatMap((plugin) => plugin.readOnlyPostPrefixes ?? []),
];

function extractPathAndQuery(url: string): { path: string; query: string } {
  const qIdx = url.indexOf("?");
  if (qIdx < 0) {
    return { path: url, query: "" };
  }
  return { path: url.slice(0, qIdx), query: url.slice(qIdx + 1) };
}

function shouldCacheGet(
  url: string,
  options?: RequestInit & { timeoutMs?: number; cacheTtlMs?: number; noCache?: boolean }
): number {
  const method = (options?.method || "GET").toUpperCase();
  if (method !== "GET") return 0;
  if (options?.noCache === true || options?.cacheTtlMs === 0 || options?.signal) return 0;

  const { path, query } = extractPathAndQuery(url);
  if (
    query.includes("force_refresh=true") ||
    query.includes("live_sync=true") ||
    query.includes("after_cmd_seq=")
  ) {
    return 0;
  }
  if (LIVE_EXACT_PATHS.has(path)) return 0;
  if (path.endsWith("/status") || path.endsWith("/progress") || path.endsWith("/stream")) {
    return 0;
  }

  return options?.cacheTtlMs ?? DEFAULT_GET_CACHE_TTL_MS;
}

function deriveMutationInvalidationPrefixes(path: string): string[] {
  if (READ_ONLY_POST_PREFIXES.some((p) => path.startsWith(p))) {
    return [];
  }
  const parts = path.split("/").filter(Boolean); // e.g. ["api", "chef", "items", "5"]
  if (parts.length >= 2 && parts[0] === "api") {
    const appSeg = parts[1];
    if (appSeg === "alpha-lock" || appSeg === "system") {
      return ["/api/system/", "/api/alpha-lock/", "/api/"];
    }
    const knownApps = new Set([
      "chef",
      "sitroom",
      "watchroom",
      "reel",
      "trips",
      "games",
      "sidequest",
      "photos",
      "baseball",
      "stocks",
      ...OPTIONAL_APP_PLUGINS.map((plugin) => plugin.apiSegment || plugin.id),
    ]);
    if (knownApps.has(appSeg)) {
      return [`/api/${appSeg}/`];
    }
    return ["/api/"];
  }
  return [path];
}

export function invalidateHttpCache(prefix?: string): void {
  if (!prefix) {
    GET_CACHE.clear();
    return;
  }
  for (const key of Array.from(GET_CACHE.keys())) {
    if (key.startsWith(prefix)) {
      GET_CACHE.delete(key);
    }
  }
}

function setCacheEntry(url: string, data: unknown): void {
  if (GET_CACHE.has(url)) {
    GET_CACHE.delete(url);
  } else if (GET_CACHE.size >= MAX_CACHE_ENTRIES) {
    const oldestKey = GET_CACHE.keys().next().value;
    if (oldestKey !== undefined) {
      GET_CACHE.delete(oldestKey);
    }
  }
  GET_CACHE.set(url, { ts: Date.now(), data });
}

export async function request<T>(
  url: string,
  options?: RequestInit & { timeoutMs?: number; cacheTtlMs?: number; noCache?: boolean }
): Promise<T> {
  if (import.meta.env.VITE_DEMO_MODE === "true") {
    const { handleDemoRequest } = await import("../demo/demoRouter");
    return handleDemoRequest<T>(url, options);
  }
  const { timeoutMs, cacheTtlMs: _ttlOpt, noCache: _noCacheOpt, ...fetchOptions } = options || {};
  const method = (fetchOptions.method || "GET").toUpperCase();
  const cacheTtl = shouldCacheGet(url, options);

  if (cacheTtl > 0) {
    const cached = GET_CACHE.get(url);
    if (cached && Date.now() - cached.ts < cacheTtl) {
      return cached.data as T;
    }
    const inFlight = IN_FLIGHT_GETS.get(url);
    if (inFlight) {
      return inFlight as Promise<T>;
    }
  }

  const runFetch = async (): Promise<T> => {
    const controller = fetchOptions.signal ? null : new AbortController();
    const timer = controller
      ? setTimeout(() => controller.abort(), timeoutMs ?? DEFAULT_TIMEOUT_MS)
      : null;

    const isFormData = fetchOptions.body instanceof FormData;
    const mergedHeaders = isFormData
      ? fetchOptions.headers
      : { "Content-Type": "application/json", ...(fetchOptions.headers || {}) };

    try {
      const res = await fetch(url, {
        credentials: "include",
        ...fetchOptions,
        headers: mergedHeaders,
        signal: fetchOptions.signal ?? controller?.signal,
      });
      if (!res.ok) {
        if (res.status === 423) {
          invalidateHttpCache("/api/");
          const now = Date.now();
          if (typeof window !== "undefined" && now - lastAlphaLockDispatchMs > 1000) {
            lastAlphaLockDispatchMs = now;
            window.dispatchEvent(
              new CustomEvent("alpha:lock-changed", {
                detail: { enabled: true, unlocked: false },
              })
            );
          }
        }
        let detail = `HTTP ${res.status}`;
        try {
          const data = await res.json();
          if (Array.isArray(data.detail)) {
            detail = data.detail
              .map((d: { msg?: string }) => d?.msg || JSON.stringify(d))
              .join("; ");
          } else if (typeof data.detail === "string" && data.detail) {
            detail = data.detail;
          }
        } catch {
          // ignore
        }
        throw new Error(detail);
      }
      const parsed = (await res.json()) as T;
      if (cacheTtl > 0) {
        setCacheEntry(url, parsed);
      } else if (method !== "GET" && method !== "HEAD") {
        const { path } = extractPathAndQuery(url);
        for (const pfx of deriveMutationInvalidationPrefixes(path)) {
          invalidateHttpCache(pfx);
        }
      }
      return parsed;
    } catch (err) {
      if (controller && err instanceof DOMException && err.name === "AbortError") {
        throw new Error("Request timed out");
      }
      throw err;
    } finally {
      if (timer !== null) clearTimeout(timer);
    }
  };

  if (cacheTtl > 0) {
    const promise = runFetch().finally(() => {
      IN_FLIGHT_GETS.delete(url);
    });
    IN_FLIGHT_GETS.set(url, promise);
    return promise;
  }

  return runFetch();
}
