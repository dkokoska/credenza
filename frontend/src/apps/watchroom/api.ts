import { request } from "../../core/http";
import type {
  AiringScheduleResponse,
  ComingSoonResponse,
  DiscoverResponse,
  EntertainmentNewsResponse,
  EpisodeItem,
  InTheatersResponse,
  NewsFeedItem,
  QueueItem,
  SearchResponse,
  SportsFavoriteItem,
  SportsGameCenterResponse,
  SportsLeagueInfo,
  SportsMyTeamsResponse,
  SportsScoreboardResponse,
  SportsTeamOption,
  SubscriptionItem,
  TitleBriefResponse,
  TitleDetailResponse,
  TonightResponse,
  TrailerChannelItem,
  TrailersResponse,
  TvActionResponse,
  TvDeviceItem,
} from "./types";

export const watchroomApi = {
  getSubscriptions: () => request<SubscriptionItem[]>("/api/watchroom/subscriptions"),

  toggleSubscription: (serviceId: string, enabled?: boolean, monthly_cost?: number) =>
    request<SubscriptionItem>(`/api/watchroom/subscriptions/${encodeURIComponent(serviceId)}`, {
      method: "PATCH",
      body: JSON.stringify({
        ...(typeof enabled === "boolean" ? { enabled } : {}),
        ...(typeof monthly_cost === "number" ? { monthly_cost } : {}),
      }),
    }),
  getWatchWrapped: () =>
    request<import("./types").WatchWrappedResponse>("/api/watchroom/stats/wrapped"),

  discover: (params: {
    media_type?: string;
    service?: string;
    genre?: string;
    sort_by?: string;
    page?: number;
    force?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params.media_type) qs.set("media_type", params.media_type);
    if (params.service) qs.set("service", params.service);
    if (params.genre) qs.set("genre", params.genre);
    if (params.sort_by) qs.set("sort_by", params.sort_by);
    if (params.page) qs.set("page", String(params.page));
    if (params.force) qs.set("force", "true");
    return request<DiscoverResponse>(`/api/watchroom/discover?${qs.toString()}`);
  },

  getAiring: (days = 7, service = "all", force = false) =>
    request<AiringScheduleResponse>(
      `/api/watchroom/airing?days=${days}&service=${encodeURIComponent(service)}&force=${force}`
    ),

  getComingSoon: (params: {
    days?: number;
    service?: string;
    media_type?: string;
    force?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params.days) qs.set("days", String(params.days));
    if (params.service) qs.set("service", params.service);
    if (params.media_type) qs.set("media_type", params.media_type);
    if (params.force) qs.set("force", "true");
    return request<ComingSoonResponse>(`/api/watchroom/coming-soon?${qs.toString()}`);
  },

  getInTheaters: (force = false, region = "US") =>
    request<InTheatersResponse>(
      `/api/watchroom/theaters?region=${encodeURIComponent(region)}&force=${force}`
    ),

  search: (q: string, mediaType = "all") =>
    request<SearchResponse>(
      `/api/watchroom/search?q=${encodeURIComponent(q)}&media_type=${encodeURIComponent(mediaType)}`
    ),

  getTitleDetail: (source: string, mediaType: string, itemId: string) =>
    request<TitleDetailResponse>(
      `/api/watchroom/title/${encodeURIComponent(source)}/${encodeURIComponent(mediaType)}/${encodeURIComponent(itemId)}`
    ),

  getTmdbSeason: (tvId: string, seasonNumber: number) =>
    request<EpisodeItem[]>(
      `/api/watchroom/title/tmdb/tv/${encodeURIComponent(tvId)}/season/${seasonNumber}`
    ),

  generateTitleBrief: (source: string, mediaType: string, itemId: string, force = false) =>
    request<TitleBriefResponse>(
      `/api/watchroom/title/${encodeURIComponent(source)}/${encodeURIComponent(mediaType)}/${encodeURIComponent(itemId)}/ai-brief?force=${force}`,
      { method: "POST" }
    ),

  getQueue: (status?: string) =>
    request<QueueItem[]>(
      status ? `/api/watchroom/queue?status=${encodeURIComponent(status)}` : "/api/watchroom/queue"
    ),

  upsertQueue: (payload: {
    source: string;
    media_type: string;
    external_id: string;
    title: string;
    poster_url?: string | null;
    backdrop_url?: string | null;
    overview?: string | null;
    year?: string | null;
    rating?: number | null;
    services?: string[];
    status?: string;
    total_episodes?: number;
    notes?: string;
  }) =>
    request<QueueItem>("/api/watchroom/queue", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateQueue: (
    itemId: number,
    payload: {
      status?: string;
      user_rating?: number;
      watched_episodes?: string[];
      total_episodes?: number;
      notes?: string;
    }
  ) =>
    request<QueueItem>(`/api/watchroom/queue/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteQueue: (itemId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/watchroom/queue/${itemId}`, {
      method: "DELETE",
    }),

  recommendTonight: (payload: {
    mood?: string;
    max_runtime_min?: number | null;
    media_type?: string;
    service?: string;
    include_curated_lists?: boolean;
  }) =>
    request<TonightResponse>("/api/watchroom/ai/tonight", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getTrailers: (service = "all", force = false) =>
    request<TrailersResponse>(
      `/api/watchroom/trailers?service=${encodeURIComponent(service)}&force=${force}`
    ),

  addTrailerChannel: (query: string, service = "all") =>
    request<TrailerChannelItem>("/api/watchroom/trailers/channels", {
      method: "POST",
      body: JSON.stringify({ query, service }),
    }),

  deleteTrailerChannel: (channelDbId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/watchroom/trailers/channels/${channelDbId}`, {
      method: "DELETE",
    }),

  getNews: (params: { service?: string; q?: string; queue_only?: boolean; force?: boolean }) => {
    const qs = new URLSearchParams();
    if (params.service) qs.set("service", params.service);
    if (params.q) qs.set("q", params.q);
    if (params.queue_only) qs.set("queue_only", "true");
    if (params.force) qs.set("force", "true");
    return request<EntertainmentNewsResponse>(`/api/watchroom/news?${qs.toString()}`);
  },

  addNewsFeed: (payload: { name: string; url: string; category: string }) =>
    request<NewsFeedItem>("/api/watchroom/news/feeds", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  toggleNewsFeed: (feedId: number, enabled: boolean) =>
    request<NewsFeedItem>(`/api/watchroom/news/feeds/${feedId}`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }),

  deleteNewsFeed: (feedId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/watchroom/news/feeds/${feedId}`, {
      method: "DELETE",
    }),

  getTvDevices: () => request<TvDeviceItem[]>("/api/watchroom/tv/devices"),

  addTvDevice: (payload: {
    name: string;
    host: string;
    port?: number;
    device_type?: string;
    is_default?: boolean;
  }) =>
    request<TvDeviceItem>("/api/watchroom/tv/devices", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteTvDevice: (deviceId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/watchroom/tv/devices/${deviceId}`, {
      method: "DELETE",
    }),

  testTvDevice: (deviceId: number) =>
    request<TvActionResponse>(`/api/watchroom/tv/devices/${deviceId}/test`, {
      method: "POST",
    }),

  startTvPairing: (deviceId: number) =>
    request<TvActionResponse>(`/api/watchroom/tv/devices/${deviceId}/pair/start`, {
      method: "POST",
    }),

  finishTvPairing: (deviceId: number, code: string) =>
    request<TvActionResponse>(`/api/watchroom/tv/devices/${deviceId}/pair/finish`, {
      method: "POST",
      body: JSON.stringify({ code }),
    }),

  sendTvKey: (deviceId: number, key: string) =>
    request<TvActionResponse>(`/api/watchroom/tv/devices/${deviceId}/key`, {
      method: "POST",
      body: JSON.stringify({ key }),
    }),

  launchTvApp: (deviceId: number, serviceId: string) =>
    request<TvActionResponse>(`/api/watchroom/tv/devices/${deviceId}/launch-app`, {
      method: "POST",
      body: JSON.stringify({ service_id: serviceId }),
    }),

  playTrailerOnTv: (deviceId: number, videoId: string) =>
    request<TvActionResponse>(`/api/watchroom/tv/devices/${deviceId}/play-trailer`, {
      method: "POST",
      body: JSON.stringify({ video_id: videoId }),
    }),

  sendTvText: (deviceId: number, text: string) =>
    request<TvActionResponse>(`/api/watchroom/tv/devices/${deviceId}/text`, {
      method: "POST",
      body: JSON.stringify({ text }),
    }),

  getSportsLeagues: () => request<SportsLeagueInfo[]>("/api/watchroom/sports/leagues"),

  getSportsFavorites: () => request<SportsFavoriteItem[]>("/api/watchroom/sports/favorites"),

  addSportsFavorite: (payload: {
    league: string;
    team_id: string;
    team_name: string;
    team_abbr?: string;
    logo_url?: string | null;
  }) =>
    request<SportsFavoriteItem>("/api/watchroom/sports/favorites", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteSportsFavorite: (favoriteId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/watchroom/sports/favorites/${favoriteId}`, {
      method: "DELETE",
    }),

  getSportsTeams: (league: string, q = "") =>
    request<SportsTeamOption[]>(
      `/api/watchroom/sports/teams?league=${encodeURIComponent(league)}&q=${encodeURIComponent(q)}`
    ),

  getMyTeamsSports: (days = 14, force = false) =>
    request<SportsMyTeamsResponse>(`/api/watchroom/sports/my-teams?days=${days}&force=${force}`),

  getSportsScoreboard: (params: {
    league?: string;
    date?: string;
    top25_only?: boolean;
    force?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params.league) qs.set("league", params.league);
    if (params.date) qs.set("date", params.date);
    if (params.top25_only) qs.set("top25_only", "true");
    if (params.force) qs.set("force", "true");
    return request<SportsScoreboardResponse>(`/api/watchroom/sports/scoreboard?${qs.toString()}`);
  },

  getSportsGameCenter: (league: string, eventId: string, force = false) =>
    request<SportsGameCenterResponse>(
      `/api/watchroom/sports/game/${encodeURIComponent(league)}/${encodeURIComponent(eventId)}?force=${force}`
    ),
};

export const SERVICE_WEB_URLS: Record<string, string> = {
  netflix: "https://www.netflix.com",
  disney: "https://www.disneyplus.com",
  hulu: "https://www.hulu.com",
  paramount: "https://www.paramountplus.com",
  peacock: "https://www.peacocktv.com",
  prime: "https://www.amazon.com/gp/video/storefront",
  max: "https://play.max.com",
  appletv: "https://tv.apple.com",
  espn: "https://www.espn.com/watch/",
  foxone: "https://www.fox.com",
  youtube: "https://www.youtube.com",
  discovery: "https://www.discoveryplus.com",
};

export const SERVICE_LIVE_WEB_URLS: Record<string, string> = {
  espn: "https://www.espn.com/watch/",
  foxone: "https://www.fox.com/live/",
  peacock: "https://www.peacocktv.com/watch/home",
  paramount: "https://www.paramountplus.com/live-tv/",
  max: "https://play.max.com/sports",
  prime: "https://www.amazon.com/gp/video/storefront",
  appletv: "https://tv.apple.com/",
  netflix: "https://www.netflix.com/",
  hulu: "https://www.hulu.com/",
  disney: "https://www.disneyplus.com/",
  youtube: "https://www.youtube.com/",
  discovery: "https://www.discoveryplus.com/",
};

export const SERVICE_SEARCH_URLS: Record<string, (encodedQuery: string) => string> = {
  netflix: (q) => `https://www.netflix.com/search?q=${q}`,
  disney: (q) => `https://www.disneyplus.com/search?q=${q}`,
  hulu: (q) => `https://www.hulu.com/search?q=${q}`,
  paramount: (q) => `https://www.paramountplus.com/search/?q=${q}`,
  peacock: (q) => `https://www.peacocktv.com/search?q=${q}`,
  prime: (q) => `https://www.amazon.com/s?k=${q}&i=instant-video`,
  max: (q) => `https://play.max.com/search?q=${q}`,
  appletv: (q) => `https://tv.apple.com/us/search?term=${q}`,
  espn: (q) => `https://www.espn.com/search/_/q/${q}`,
  foxone: (q) => `https://www.fox.com/search/?q=${q}`,
  youtube: (q) => `https://www.youtube.com/results?search_query=${q}`,
  discovery: (q) => `https://www.discoveryplus.com/search?q=${q}`,
};

export interface ServiceWebUrlOptions {
  title?: string;
  liveSports?: boolean;
  directUrls?: Record<string, string>;
}

export function serviceWebUrl(
  serviceId: string,
  options?: boolean | ServiceWebUrlOptions
): string {
  const key = (serviceId || "").trim().toLowerCase();
  const opts: ServiceWebUrlOptions =
    typeof options === "boolean" ? { liveSports: options } : options || {};

  const direct = opts.directUrls?.[key];
  if (direct) {
    return direct;
  }

  const cleanTitle = (opts.title || "").trim();
  if (cleanTitle && SERVICE_SEARCH_URLS[key]) {
    return SERVICE_SEARCH_URLS[key](encodeURIComponent(cleanTitle));
  }

  if (opts.liveSports && SERVICE_LIVE_WEB_URLS[key]) {
    return SERVICE_LIVE_WEB_URLS[key];
  }
  return SERVICE_WEB_URLS[key] || "https://www.google.com/search?q=watch";
}

export function openStreamWindow(url: string): void {
  if (!url) return;
  const win = window.open(
    url,
    "watchroom_stream_player",
    "width=1280,height=740,resizable=yes,scrollbars=yes"
  );
  if (win) {
    win.focus();
  } else {
    window.open(url, "_blank", "noopener,noreferrer");
  }
}

export const SERVICE_META: Record<
  string,
  { name: string; short: string; pillCls: string }
> = {
  netflix: {
    name: "Netflix",
    short: "NFLX",
    pillCls: "bg-rose-500/20 border-rose-500/45 text-rose-200",
  },
  disney: {
    name: "Disney+",
    short: "DIS+",
    pillCls: "bg-sky-500/20 border-sky-500/45 text-sky-200",
  },
  hulu: {
    name: "Hulu",
    short: "HULU",
    pillCls: "bg-emerald-500/20 border-emerald-500/45 text-emerald-200",
  },
  paramount: {
    name: "Paramount+",
    short: "PARA+",
    pillCls: "bg-blue-500/20 border-blue-500/45 text-blue-200",
  },
  peacock: {
    name: "Peacock",
    short: "PCK",
    pillCls: "bg-amber-500/20 border-amber-500/45 text-amber-200",
  },
  prime: {
    name: "Prime Video",
    short: "PRIME",
    pillCls: "bg-cyan-500/20 border-cyan-500/45 text-cyan-200",
  },
  max: {
    name: "HBO Max",
    short: "MAX",
    pillCls: "bg-purple-500/20 border-purple-500/45 text-purple-200",
  },
  appletv: {
    name: "Apple TV+",
    short: "ATV+",
    pillCls: "bg-slate-200/15 border-slate-300/40 text-slate-100",
  },
  espn: {
    name: "ESPN",
    short: "ESPN",
    pillCls: "bg-red-500/20 border-red-500/45 text-red-200",
  },
  foxone: {
    name: "FOX One",
    short: "FOX1",
    pillCls: "bg-indigo-500/20 border-indigo-500/45 text-indigo-200",
  },
  youtube: {
    name: "YouTube",
    short: "YT",
    pillCls: "bg-rose-600/20 border-rose-500/50 text-rose-200",
  },
  discovery: {
    name: "Discovery+",
    short: "DISC+",
    pillCls: "bg-blue-600/20 border-blue-400/50 text-blue-200",
  },
};

export function serviceBadgeCls(serviceId: string): string {
  return (
    SERVICE_META[serviceId]?.pillCls ||
    "bg-slate-800 border-slate-700 text-slate-300"
  );
}

export function serviceLabel(serviceId: string): string {
  return SERVICE_META[serviceId]?.name || serviceId;
}

export function formatRelativeTime(iso?: string | null): string {
  if (!iso) return "Recent";
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "Recent";
  const diffMin = Math.max(0, Math.round((Date.now() - ts) / 60000));
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const hrs = Math.round(diffMin / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.round(hrs / 24);
  return `${days}d ago`;
}
