import { request } from "./http";
import type {
  AlphaLockSettingsResponse,
  AlphaLockStatus,
  BackgroundJobRunResponse,
  BackgroundJobsStatusResponse,
  DeskLiveStreamPreset,
  DeskLiveStreamResolveRequest,
  DeskLiveStreamResolveResponse,
  DeskWeatherResponse,
  DeskWindowDockRequest,
  DeskWindowDockResponse,
  FirecrawlScrapeResponse,
  FirecrawlStatusResponse,
  HiFiRadioNowPlayingMap,
  LocalLlmProbeResponse,
  SchedulerControlResponse,
  ServerActionResponse,
  ServerHealthResponse,
  ServerLogsResponse,
  ServerStatusResponse,
  SpotifyAlbumItem,
  SpotifyAlbumTracksResponse,
  SpotifyAuthUrlResponse,
  SpotifyConfigRequest,
  SpotifyControlRequest,
  SpotifyDevice,
  SpotifyLyricsResponse,
  SpotifyMusicVideoResponse,
  SpotifyPlayerState,
  SpotifyPlaylistItem,
  SpotifyQueueResponse,
  SpotifySearchResponse,
  SpotifyStatusResponse,
  SpotifyTrackItem,
  SystemSettingsResponse,
  SystemSettingsUpdate,
  SystemVitalsResponse,
} from "./types";

export const coreApi = {
  getSystemSettings: () => request<SystemSettingsResponse>("/api/system/settings"),
  saveSystemSettings: (payload: SystemSettingsUpdate) =>
    request<SystemSettingsResponse>("/api/system/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  probeLocalLlm: (payload: { url?: string; model?: string; run_test?: boolean }) =>
    request<LocalLlmProbeResponse>("/api/system/local-llm/probe", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getSystemVitals: (includeOllama = true) =>
    request<SystemVitalsResponse>(
      `/api/system/vitals?include_ollama=${includeOllama ? "true" : "false"}`,
      { timeoutMs: 5000 }
    ),
  getSystemJobs: () => request<BackgroundJobsStatusResponse>("/api/system/jobs"),
  runSystemJob: (jobId: string) =>
    request<BackgroundJobRunResponse>(`/api/system/jobs/${encodeURIComponent(jobId)}/run`, {
      method: "POST",
      timeoutMs: 120_000,
    }),
  getDeskWeather: (opts?: {
    city?: string;
    lat?: number;
    lon?: number;
    autoLocation?: boolean;
    force?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (opts?.lat !== undefined && opts?.lon !== undefined) {
      qs.set("lat", String(opts.lat));
      qs.set("lon", String(opts.lon));
    } else if (opts?.city?.trim()) {
      qs.set("city", opts.city.trim());
    } else if (opts?.autoLocation) {
      qs.set("auto_location", "true");
    }
    if (opts?.force) qs.set("force", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<DeskWeatherResponse>(`/api/system/weather${suffix}`);
  },
  dockDeskWindow: (payload?: DeskWindowDockRequest) =>
    request<DeskWindowDockResponse>("/api/system/desk-window/dock", {
      method: "POST",
      body: JSON.stringify(payload || {}),
      timeoutMs: 12_000,
    }),
  getDeskLivePresets: () =>
    request<DeskLiveStreamPreset[]>("/api/system/desk-streams/presets"),
  resolveDeskLiveStream: (payload: DeskLiveStreamResolveRequest) =>
    request<DeskLiveStreamResolveResponse>("/api/system/desk-streams/resolve", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 15_000,
    }),
  getHiFiRadioNowPlaying: (force = false) =>
    request<HiFiRadioNowPlayingMap>(
      `/api/system/hifi-radio/now-playing${force ? "?force=true" : ""}`
    ),
  getSpotifyStatus: () =>
    request<SpotifyStatusResponse>("/api/system/spotify/status"),
  saveSpotifyConfig: (payload: SpotifyConfigRequest) =>
    request<SpotifyStatusResponse>("/api/system/spotify/config", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getSpotifyAuthUrl: (showDialog = false) =>
    request<SpotifyAuthUrlResponse>(
      `/api/system/spotify/auth-url${showDialog ? "?show_dialog=true" : ""}`
    ),
  disconnectSpotify: (clearConfig = false) =>
    request<SpotifyStatusResponse>("/api/system/spotify/disconnect", {
      method: "POST",
      body: JSON.stringify({ clear_config: clearConfig }),
    }),
  getSpotifyPlayer: (force = false) =>
    request<SpotifyPlayerState>(`/api/system/spotify/player${force ? "?force=true" : ""}`),
  getSpotifyDevices: (force = false) =>
    request<{ devices: SpotifyDevice[] }>(`/api/system/spotify/devices${force ? "?force=true" : ""}`),
  spotifyPlayerControl: (payload: SpotifyControlRequest) =>
    request<{ ok: boolean; action: string }>("/api/system/spotify/player/control", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getSpotifyPlaylists: (limit = 40) =>
    request<{ items: SpotifyPlaylistItem[] }>(`/api/system/spotify/playlists?limit=${limit}`),
  getSpotifyMadeForYou: (force = false) =>
    request<{ items: SpotifyPlaylistItem[] }>(
      `/api/system/spotify/made-for-you${force ? "?force=true" : ""}`
    ),
  pinSpotifyMix: (payload: { url_or_uri: string; label?: string }) =>
    request<SpotifyPlaylistItem>("/api/system/spotify/made-for-you/pin", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  unpinSpotifyMix: (mixId: string) =>
    request<{ ok: boolean }>(`/api/system/spotify/made-for-you/pin/${encodeURIComponent(mixId)}`, {
      method: "DELETE",
    }),
  getSpotifyPlaylistTracks: (playlistId: string, limit = 50) =>
    request<{ items: SpotifyTrackItem[] }>(
      `/api/system/spotify/playlists/${encodeURIComponent(playlistId)}/tracks?limit=${limit}`
    ),
  getSpotifyLikedTracks: (limit = 50) =>
    request<{ items: SpotifyTrackItem[] }>(`/api/system/spotify/liked?limit=${limit}`),
  checkSpotifyLiked: (uris: string[]) =>
    request<{ liked: Record<string, boolean> }>(
      `/api/system/spotify/liked/contains?uris=${encodeURIComponent(uris.join(","))}`
    ),
  setSpotifyTrackLiked: (uri: string, liked: boolean) =>
    request<{ ok: boolean; uri: string; liked: boolean }>("/api/system/spotify/liked/toggle", {
      method: "POST",
      body: JSON.stringify({ uri, liked }),
    }),
  getSpotifyRecentTracks: (limit = 30) =>
    request<{ items: SpotifyTrackItem[] }>(`/api/system/spotify/recent?limit=${limit}`),
  searchSpotify: (q: string, limit = 10) =>
    request<SpotifySearchResponse>(
      `/api/system/spotify/search?q=${encodeURIComponent(q)}&limit=${Math.min(10, Math.max(1, limit))}`
    ),
  getSpotifyQueue: () =>
    request<SpotifyQueueResponse>("/api/system/spotify/queue"),
  getSpotifySavedAlbums: (limit = 40) =>
    request<{ items: SpotifyAlbumItem[] }>(`/api/system/spotify/albums?limit=${limit}`),
  getSpotifyAlbumTracks: (albumId: string, limit = 50) =>
    request<SpotifyAlbumTracksResponse>(
      `/api/system/spotify/albums/${encodeURIComponent(albumId)}/tracks?limit=${limit}`
    ),
  getSpotifyLyrics: (params: {
    artist: string;
    track: string;
    album?: string;
    duration_sec?: number;
  }) => {
    const qs = new URLSearchParams({
      artist: params.artist,
      track: params.track,
    });
    if (params.album) qs.set("album", params.album);
    if (params.duration_sec && params.duration_sec > 0) {
      qs.set("duration_sec", String(Math.round(params.duration_sec)));
    }
    return request<SpotifyLyricsResponse>(`/api/system/spotify/lyrics?${qs.toString()}`);
  },
  getSpotifyMusicVideo: (params: { artist: string; track: string }) => {
    const qs = new URLSearchParams({
      artist: params.artist,
      track: params.track,
    });
    return request<SpotifyMusicVideoResponse>(`/api/system/spotify/music-video?${qs.toString()}`);
  },
  getHealth: () =>
    request<ServerHealthResponse>(`/api/health?_t=${Date.now()}`, {
      timeoutMs: 2500,
      cache: "no-store",
    }),
  getServerStatus: () =>
    request<ServerStatusResponse>("/api/system/server/status"),
  getServerLogs: (lines = 80) =>
    request<ServerLogsResponse>(`/api/system/server/logs?lines=${lines}`),
  triggerServerAction: (payload: { action: "restart" | "rebuild" | "stop"; force?: boolean }) =>
    request<ServerActionResponse>("/api/system/server/action", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  controlScheduler: (action: "start" | "stop") =>
    request<SchedulerControlResponse>("/api/system/server/scheduler", {
      method: "POST",
      body: JSON.stringify({ action }),
    }),
  getAlphaLockStatus: () =>
    request<AlphaLockStatus>("/api/alpha-lock/status"),
  getAlphaLockSettings: () =>
    request<AlphaLockSettingsResponse>("/api/alpha-lock/settings"),
  setAlphaLocalhostBypass: (enabled: boolean) =>
    request<AlphaLockSettingsResponse>("/api/alpha-lock/localhost-bypass", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
  addAlphaTrustedIp: (ip: string, label = "") =>
    request<{ trusted_ips: import("./types").AlphaTrustedDevice[] }>(
      "/api/alpha-lock/trusted-ips",
      {
        method: "POST",
        body: JSON.stringify({ ip, label }),
      }
    ),
  removeAlphaTrustedIp: (ip: string) =>
    request<{ trusted_ips: import("./types").AlphaTrustedDevice[] }>(
      `/api/alpha-lock/trusted-ips/${encodeURIComponent(ip)}`,
      { method: "DELETE" }
    ),
  setupAlphaPin: (pin: string, currentPin?: string) =>
    request<AlphaLockStatus>("/api/alpha-lock/setup", {
      method: "POST",
      body: JSON.stringify({ pin, ...(currentPin ? { current_pin: currentPin } : {}) }),
    }),
  unlockAlpha: (pin: string) =>
    request<AlphaLockStatus>("/api/alpha-lock/unlock", {
      method: "POST",
      body: JSON.stringify({ pin }),
    }),
  lockAlpha: () =>
    request<AlphaLockStatus>("/api/alpha-lock/lock", {
      method: "POST",
    }),
  disableAlphaPin: (currentPin: string) =>
    request<AlphaLockStatus>("/api/alpha-lock/disable", {
      method: "POST",
      body: JSON.stringify({ current_pin: currentPin }),
    }),
  getDailyBriefing: (liveSports = false, force = false) =>
    request<import("./types").DailyBriefingResponse>(
      `/api/system/daily-briefing?live_sports=${liveSports ? "true" : "false"}&force=${force ? "true" : "false"}`
    ),
  getDailyBriefingGreatReads: (force = false) =>
    request<import("./types").DailyBriefingGreatReads>(
      `/api/system/daily-briefing/great-reads?force=${force ? "true" : "false"}`
    ),
  cycleDailyBriefingGreatRead: () =>
    request<import("./types").DailyBriefingGreatReads>(
      "/api/system/daily-briefing/great-reads/cycle",
      { method: "POST" }
    ),
  toggleGreatReadBookmark: (article: import("./types").GreatReadArticle, saved?: boolean) =>
    request<import("./types").DailyBriefingGreatReads>(
      "/api/system/daily-briefing/great-reads/bookmark",
      {
        method: "POST",
        body: JSON.stringify({ article, ...(typeof saved === "boolean" ? { saved } : {}) }),
      }
    ),
  updateGreatReadState: (articleId: string, action: "read" | "unread" | "hide" | "unhide") =>
    request<import("./types").DailyBriefingGreatReads>(
      "/api/system/daily-briefing/great-reads/state",
      {
        method: "POST",
        body: JSON.stringify({ article_id: articleId, action }),
      }
    ),
  getGreatReadReader: (url: string, force = false) => {
    const qs = new URLSearchParams({
      url,
      force: force ? "true" : "false",
    });
    return request<import("./types").GreatReadReaderResponse>(
      `/api/system/daily-briefing/great-reads/reader?${qs.toString()}`,
      { timeoutMs: 25_000 }
    );
  },
  generateGreatReadTldr: (body: { url: string; title?: string; force?: boolean }) =>
    request<import("./types").GreatReadTldr>(
      "/api/system/daily-briefing/great-reads/tldr",
      {
        method: "POST",
        body: JSON.stringify(body),
        timeoutMs: 65_000,
      }
    ),
  sendDailyBriefingTelegram: (liveSports = true) =>
    request<import("./types").DailyBriefingTelegramResponse>(
      `/api/system/daily-briefing/telegram?live_sports=${liveSports ? "true" : "false"}`,
      { method: "POST" }
    ),
  generateDailyBriefingEditorsNote: (opts?: {
    force?: boolean;
    liveSports?: boolean;
    provider?: "auto" | "local" | "cloud";
  }) => {
    const qs = new URLSearchParams({
      force: opts?.force ? "true" : "false",
      live_sports: opts?.liveSports ? "true" : "false",
      provider: opts?.provider || "auto",
    });
    return request<import("./types").DailyBriefingEditorialNote>(
      `/api/system/daily-briefing/editors-note?${qs.toString()}`,
      { method: "POST", timeoutMs: 65_000 }
    );
  },
  actOnDailyBriefingPhoto: (photoId: number, action: "skip" | "reject") =>
    request<NonNullable<import("./types").DailyBriefingResponse["photos"]>>(
      "/api/system/daily-briefing/photo/action",
      {
        method: "POST",
        body: JSON.stringify({ photo_id: photoId, action }),
      }
    ),
  getDailyBriefingSpokenScript: (liveSports = false) =>
    request<import("./types").DailyBriefingSpokenScriptResponse>(
      `/api/system/daily-briefing/spoken-script?live_sports=${liveSports ? "true" : "false"}`
    ),
  fetchDailyBriefingAudio: async (opts?: {
    voice?: string;
    force?: boolean;
    liveSports?: boolean;
  }): Promise<{ blob: Blob; model: string; voice: string; cached: boolean }> => {
    if (import.meta.env.VITE_DEMO_MODE === "true") {
      throw new Error("Spoken audio narration requires a local Credenza server with Gemini TTS.");
    }
    const qs = new URLSearchParams({
      voice: opts?.voice || "Charon",
      force: opts?.force ? "true" : "false",
      live_sports: opts?.liveSports ? "true" : "false",
    });
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 65_000);
    try {
      const resp = await fetch(`/api/system/daily-briefing/audio?${qs.toString()}`, {
        method: "POST",
        credentials: "include",
        signal: controller.signal,
      });
      if (!resp.ok) {
        let detail = `TTS request failed (HTTP ${resp.status})`;
        try {
          const errJson = (await resp.json()) as { detail?: string };
          if (errJson?.detail) detail = errJson.detail;
        } catch {
          // ignore non-JSON error
        }
        throw new Error(detail);
      }
      const blob = await resp.blob();
      return {
        blob,
        model: resp.headers.get("X-Audio-Model") || "gemini-3.8-flash-tts",
        voice: resp.headers.get("X-Audio-Voice") || (opts?.voice || "Charon"),
        cached: (resp.headers.get("X-Audio-Cached") || "").toLowerCase() === "true",
      };
    } finally {
      window.clearTimeout(timer);
    }
  },
  getFirecrawlStatus: (checkLive = false) =>
    request<FirecrawlStatusResponse>(
      `/api/system/firecrawl/status?check_live=${checkLive ? "true" : "false"}`
    ),
  getFinnhubStatus: (verify = false) =>
    request<import("./types").FinnhubStatusResponse>(
      `/api/system/finnhub/status${verify ? "?verify=true" : ""}`
    ),
  testFirecrawl: (apiKey?: string) =>
    request<FirecrawlStatusResponse>("/api/system/firecrawl/test", {
      method: "POST",
      body: JSON.stringify(apiKey ? { api_key: apiKey } : {}),
    }),
  scrapeUrl: (url: string, force = false) =>
    request<FirecrawlScrapeResponse>("/api/system/firecrawl/scrape", {
      method: "POST",
      body: JSON.stringify({ url, force }),
      timeoutMs: 45_000,
    }),
  omnisearch: (q: string, limit = 24) =>
    request<import("./types").OmnisearchResponse>(
      `/api/system/search?q=${encodeURIComponent(q)}&limit=${limit}`
    ),
  runQuickAction: (action: string, payload: Record<string, unknown> = {}) =>
    request<import("./types").QuickActionResponse>("/api/system/quick-action", {
      method: "POST",
      body: JSON.stringify({ action, payload }),
      timeoutMs: 60_000,
    }),
  listClips: (opts?: { q?: string; app?: string; archived?: boolean; limit?: number }) => {
    const qs = new URLSearchParams();
    if (opts?.q) qs.set("q", opts.q);
    if (opts?.app && opts.app !== "all") qs.set("app", opts.app);
    if (opts?.archived) qs.set("archived", "true");
    if (opts?.limit) qs.set("limit", String(opts.limit));
    return request<{ clips: import("./types").ClipItem[]; count: number }>(
      `/api/system/clips${qs.toString() ? `?${qs.toString()}` : ""}`
    );
  },
  createClip: (payload: { url?: string; note?: string; title?: string; tags?: string[] }) =>
    request<import("./types").ClipItem>("/api/system/clips", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  routeClip: (clipId: number, targetApp: string, dossierId?: number) =>
    request<import("./types").ClipRouteResponse>(`/api/system/clips/${clipId}/route`, {
      method: "POST",
      body: JSON.stringify({ target_app: targetApp, ...(dossierId ? { dossier_id: dossierId } : {}) }),
    }),
  updateClip: (
    clipId: number,
    payload: { note?: string; title?: string; tags?: string[]; archived?: boolean }
  ) =>
    request<import("./types").ClipItem>(`/api/system/clips/${clipId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteClip: (clipId: number) =>
    request<{ ok: boolean; id: number }>(`/api/system/clips/${clipId}`, {
      method: "DELETE",
    }),
  getBackupStatus: () =>
    request<import("./types").BackupVaultStatusResponse>("/api/system/backups"),
  runBackup: (payload?: { include_catalogs?: boolean; run_rsync?: boolean }) =>
    request<import("./types").BackupSnapshotSummary>("/api/system/backups/run", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
      timeoutMs: 180_000,
    }),
  verifyBackup: (snapshotId: string) =>
    request<import("./types").BackupVerifyResponse>(
      `/api/system/backups/verify/${encodeURIComponent(snapshotId)}`,
      { method: "POST", timeoutMs: 180_000 }
    ),
  updateBackupConfig: (payload: Partial<import("./types").BackupVaultConfig>) =>
    request<import("./types").BackupVaultConfig>("/api/system/backups/config", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteBackup: (snapshotId: string) =>
    request<{ ok: boolean; snapshot_id: string }>(
      `/api/system/backups/${encodeURIComponent(snapshotId)}`,
      { method: "DELETE" }
    ),
  getMcpConfig: () =>
    request<import("./types").McpConfigResponse>("/api/system/mcp-config"),
  getAtlasScraperStatus: () =>
    request<import("./types").AtlasScraperHealthResponse>("/api/system/atlas-scraper/status"),
};

export function notifyAlphaLockChanged(status?: AlphaLockStatus): void {
  try {
    window.dispatchEvent(new CustomEvent("alpha:lock-changed", { detail: status ?? null }));
  } catch {
    // ignore window event failure
  }
  if (typeof BroadcastChannel !== "undefined") {
    try {
      const ch = new BroadcastChannel("credenza-companion");
      ch.postMessage({ type: "alpha_lock_changed", status: status ?? null });
      ch.close();
    } catch {
      // ignore BroadcastChannel failure
    }
  }
}

/** Poll /api/health until a new server process (distinct boot_id) comes online. */
export async function waitForServerReboot(
  previousBootId: string,
  maxWaitMs = 75_000,
  onTick?: (elapsedSec: number) => void
): Promise<ServerHealthResponse | null> {
  const startedAt = Date.now();
  while (Date.now() - startedAt < maxWaitMs) {
    await new Promise((r) => window.setTimeout(r, 900));
    onTick?.(Math.round((Date.now() - startedAt) / 1000));
    try {
      const health = await coreApi.getHealth();
      if (health.status === "ok" && health.boot_id && health.boot_id !== previousBootId) {
        return health;
      }
    } catch {
      // expected while uvicorn restarts
    }
  }
  return null;
}
