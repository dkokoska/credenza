import { request } from "./http";
import type {
  BackgroundJobRunResponse,
  BackgroundJobsStatusResponse,
  DeskAskRequest,
  DeskAskResponse,
  DeskLiveStreamPreset,
  DeskLiveStreamResolveRequest,
  DeskLiveStreamResolveResponse,
  DeskWeatherResponse,
  DeskWindowDockRequest,
  DeskWindowDockResponse,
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
  askDeskAi: (payload: DeskAskRequest) =>
    request<DeskAskResponse>("/api/system/desk-ask", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 65_000,
    }),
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
    request<ServerHealthResponse>("/api/health", { timeoutMs: 2500 }),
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
};

/** Poll /api/health until a new server process (distinct boot_id) comes online. */
export async function waitForServerReboot(
  previousBootId: string,
  maxWaitMs = 45_000,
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
