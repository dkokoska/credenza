import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Hls from "hls.js";
import {
  ExternalLink,
  Film,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  Play,
  Plus,
  Radio,
  RefreshCw,
  Search,
  Square,
  Star,
  Trash2,
  Tv,
} from "lucide-react";
import { baseballApi } from "../../apps/baseball/api";
import { chefApi } from "../../apps/chef/api";
import { sidequestApi } from "../../apps/sidequest/api";
import { sitroomApi } from "../../apps/sitroom/api";
import { api as stocksApi } from "../../apps/stocks/api";
import { coreApi } from "../api";
import type { DeskSurfaceTheme } from "../desk/deskThemes";
import type { DeskRequestedVideo } from "../desk/deskVideoBridge";
import type { DeskLiveStreamPreset } from "../types";

export type DeskVideoTheme = DeskSurfaceTheme;

interface DeskVideoViewProps {
  theme: DeskSurfaceTheme;
  refreshToken?: number;
  stopSignal?: number;
  onPlaybackStart?: (info: { title: string; subtitle?: string }) => void;
  onPlaybackStop?: () => void;
  requestedPreset?: { presetId: string; nonce: number } | null;
  requestedVideo?: DeskRequestedVideo | null;
}

type FeedSourceFilter = "Live247" | "All" | "Alpha" | "Gaming" | "SitRoom" | "Baseball" | "Kitchen" | "Pins";
type LiveCategoryFilter = "All" | "Markets" | "News" | "Cams" | "Music";

interface CuratedVideoItem {
  id: string;
  video_id: string;
  source: Exclude<FeedSourceFilter, "Live247" | "All" | "Pins">;
  title: string;
  channel_name: string;
  thumbnail_url?: string | null;
  video_url: string;
  published_at?: string | null;
  category?: string | null;
}

interface PinnedVideoItem {
  id: string;
  title: string;
  url: string;
  preset_id?: string;
  source?: string;
  channel_name?: string;
  thumbnail_url?: string | null;
}

interface ActivePlaybackItem {
  title: string;
  url: string;
  source: string;
  preset_id?: string;
  channel_name?: string;
  thumbnail_url?: string | null;
  resolvedEmbedUrl?: string;
  externalWatchUrl?: string;
  autoplay: boolean;
}

interface ParsedVideoMedia {
  kind: "iframe" | "video" | "hls";
  embedUrl: string;
  externalUrl: string;
  thumbnailUrl?: string | null;
  providerLabel: string;
}

function isTwitchIframeSupported(): boolean {
  if (typeof window === "undefined") return true;
  const host = window.location.hostname || "127.0.0.1";
  return (
    window.location.protocol === "https:" ||
    host === "localhost" ||
    host === "127.0.0.1"
  );
}

const VIDEO_PINS_STORAGE_KEY = "credenza_desk_video_pins";
const VIDEO_LAST_STORAGE_KEY = "credenza_desk_video_last";

const FALLBACK_LIVE_PRESETS: DeskLiveStreamPreset[] = [
  { id: "bloomberg", title: "Bloomberg Live", channel_name: "Bloomberg Television", category: "Markets", handle: "@Bloomberg", url: "https://www.youtube.com/channel/UCIALMKvObZNtJ6AmdCLP7Lg", fallback_channel_id: "UCIALMKvObZNtJ6AmdCLP7Lg" },
  { id: "yahoo_finance", title: "Yahoo Finance Live", channel_name: "Yahoo Finance", category: "Markets", handle: "@YahooFinance", url: "https://www.youtube.com/@YahooFinance/live" },
  { id: "cnbc", title: "CNBC Television", channel_name: "CNBC", category: "Markets", handle: "@CNBCtelevision", url: "https://www.youtube.com/channel/UCrp_UI8XtuYfpiqluWLD7Lw", fallback_channel_id: "UCrp_UI8XtuYfpiqluWLD7Lw" },
  { id: "schwab", title: "Schwab Network", channel_name: "Schwab Network", category: "Markets", handle: "@SchwabNetwork", url: "https://www.youtube.com/channel/UCqoSrYgusd8ZddtMoWhjHYA", fallback_channel_id: "UCqoSrYgusd8ZddtMoWhjHYA" },
  { id: "al_jazeera", title: "Al Jazeera English", channel_name: "Al Jazeera English", category: "News", handle: "@aljazeeraenglish", url: "https://www.youtube.com/channel/UCNye-wNBqNL5ZzHSJj3l8Bg", fallback_channel_id: "UCNye-wNBqNL5ZzHSJj3l8Bg" },
  { id: "dw_news", title: "DW News", channel_name: "DW News", category: "News", handle: "@dwnews", url: "https://www.youtube.com/channel/UCknLrEdhRCp1aegoMqRaCZg", fallback_channel_id: "UCknLrEdhRCp1aegoMqRaCZg" },
  { id: "abc_news", title: "ABC News Live", channel_name: "ABC News", category: "News", handle: "@ABCNews", url: "https://www.youtube.com/channel/UCBi2mrWuNuyYy4gbM6fU18Q", fallback_channel_id: "UCBi2mrWuNuyYy4gbM6fU18Q" },
  { id: "sky_news", title: "Sky News Live", channel_name: "Sky News", category: "News", handle: "@SkyNews", url: "https://www.youtube.com/channel/UCoMdktPbSTixAyNGwb-UYkQ", fallback_channel_id: "UCoMdktPbSTixAyNGwb-UYkQ" },
  { id: "aquarium", title: "Monterey Bay Aquarium", channel_name: "Monterey Bay Aquarium", category: "Cams", handle: "@montereybayaquarium", url: "https://www.youtube.com/@montereybayaquarium/streams" },
  { id: "shibuya", title: "Shibuya Crossing Live", channel_name: "Tokyo Shibuya 24/7 Cam", category: "Cams", handle: "@ANNnewsCH", url: "https://www.youtube.com/@ANNnewsCH/streams" },
  { id: "times_square", title: "Times Square NYC 4K", channel_name: "EarthCam Live", category: "Cams", handle: "@earthcam", url: "https://www.youtube.com/@earthcam/streams" },
  { id: "jazz_cafe", title: "Jazz & Coffee Shop BGM", channel_name: "Cafe Music BGM", category: "Music", handle: "@cafemusicbgmchannel", url: "https://www.youtube.com/@cafemusicbgmchannel/streams" },
  { id: "lofi_girl", title: "Lofi Girl Radio", channel_name: "Lofi Girl", category: "Music", handle: "@LofiGirl", url: "https://www.youtube.com/channel/UCSJ4gkVC6NrvII8umztf0Ow", fallback_channel_id: "UCSJ4gkVC6NrvII8umztf0Ow" },
];

const DEFAULT_PINNED_STREAMS: PinnedVideoItem[] = [
  {
    id: "pin-bloomberg",
    preset_id: "bloomberg",
    title: "Bloomberg Live",
    url: "https://www.youtube.com/channel/UCIALMKvObZNtJ6AmdCLP7Lg",
    source: "Markets",
    channel_name: "Bloomberg Television",
  },
  {
    id: "pin-skynews",
    preset_id: "sky_news",
    title: "Sky News Live",
    url: "https://www.youtube.com/channel/UCoMdktPbSTixAyNGwb-UYkQ",
    source: "News",
    channel_name: "Sky News",
  },
  {
    id: "pin-lofi",
    preset_id: "lofi_girl",
    title: "Lofi Girl Radio",
    url: "https://www.youtube.com/channel/UCSJ4gkVC6NrvII8umztf0Ow",
    source: "Music",
    channel_name: "Lofi Girl",
  },
];

function isYouTubeChannelOrHandleUrl(raw: string): boolean {
  const t = raw.trim();
  if (!t) return false;
  if (/^@[a-zA-Z0-9._-]+$/i.test(t)) return true;
  return /(?:youtube\.com\/(?:@[a-zA-Z0-9._-]+|channel\/UC[a-zA-Z0-9_-]+|c\/[^/]+|user\/[^/]+))/i.test(t) && !/[?&]v=/.test(t);
}

function extractYouTubeId(urlObj: URL): string | null {
  const host = urlObj.hostname.replace(/^www\./i, "").toLowerCase();
  if (host === "youtu.be") {
    const seg = urlObj.pathname.replace(/^\/+/, "").split("/")[0];
    return seg && /^[a-zA-Z0-9_-]{11}$/.test(seg) ? seg : null;
  }
  if (host === "youtube.com" || host === "m.youtube.com" || host === "music.youtube.com" || host === "youtube-nocookie.com") {
    const vParam = urlObj.searchParams.get("v");
    if (vParam && /^[a-zA-Z0-9_-]{11}$/.test(vParam)) return vParam;
    const parts = urlObj.pathname.split("/").filter(Boolean);
    if (parts.length >= 2 && ["embed", "live", "shorts", "v"].includes(parts[0].toLowerCase())) {
      const candidate = parts[1];
      if (/^[a-zA-Z0-9_-]{11}$/.test(candidate)) return candidate;
    }
  }
  return null;
}

function parseVideoInput(raw: string, autoplay: boolean): ParsedVideoMedia | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;

  // Bare 11-char YouTube video ID
  if (/^[a-zA-Z0-9_-]{11}$/.test(trimmed)) {
    return {
      kind: "iframe",
      embedUrl: `https://www.youtube.com/embed/${trimmed}?autoplay=${autoplay ? 1 : 0}&rel=0&modestbranding=1`,
      externalUrl: `https://www.youtube.com/watch?v=${trimmed}`,
      thumbnailUrl: `https://i.ytimg.com/vi/${trimmed}/hqdefault.jpg`,
      providerLabel: "YouTube",
    };
  }

  let normalized = trimmed;
  if (!/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(normalized)) {
    if (/^(www\.)?(youtube\.com|youtu\.be|twitch\.tv|vimeo\.com|kick\.com)\b/i.test(normalized)) {
      normalized = `https://${normalized}`;
    } else {
      return null;
    }
  }

  let parsed: URL;
  try {
    parsed = new URL(normalized);
  } catch {
    return null;
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;

  const host = parsed.hostname.replace(/^www\./i, "").toLowerCase();
  const pathname = parsed.pathname;

  // Direct video files & HLS manifests
  if (/\.(mp4|webm|ogg|m3u8)(\?|$)/i.test(pathname) || /\.(mp4|webm|ogg|m3u8)$/i.test(parsed.pathname)) {
    return {
      kind: "video",
      embedUrl: parsed.toString(),
      externalUrl: parsed.toString(),
      providerLabel: "Direct Stream",
    };
  }

  // YouTube video / live / shorts / playlist / UC channel live
  const ytId = extractYouTubeId(parsed);
  if (ytId) {
    return {
      kind: "iframe",
      embedUrl: `https://www.youtube.com/embed/${ytId}?autoplay=${autoplay ? 1 : 0}&rel=0&modestbranding=1`,
      externalUrl: `https://www.youtube.com/watch?v=${ytId}`,
      thumbnailUrl: `https://i.ytimg.com/vi/${ytId}/hqdefault.jpg`,
      providerLabel: "YouTube",
    };
  }

  if (host.includes("youtube.com") || host.includes("youtu.be") || host.includes("youtube-nocookie.com")) {
    const listId = parsed.searchParams.get("list");
    if (listId) {
      return {
        kind: "iframe",
        embedUrl: `https://www.youtube.com/embed/videoseries?list=${encodeURIComponent(listId)}&autoplay=${autoplay ? 1 : 0}&rel=0`,
        externalUrl: parsed.toString(),
        providerLabel: "YouTube Playlist",
      };
    }
    const chMatch = pathname.match(/^\/channel\/(UC[a-zA-Z0-9_-]+)/);
    if (chMatch) {
      return {
        kind: "iframe",
        embedUrl: `https://www.youtube.com/embed/live_stream?channel=${encodeURIComponent(chMatch[1])}&autoplay=${autoplay ? 1 : 0}`,
        externalUrl: parsed.toString(),
        providerLabel: "YouTube Live",
      };
    }
  }

  const parentHost = (typeof window !== "undefined" && window.location.hostname) || "localhost";
  const useRelayForTwitch =
    import.meta.env.VITE_DEMO_MODE !== "true" && !isTwitchIframeSupported();

  // Twitch channel, clip, or VOD
  if (host === "clips.twitch.tv") {
    const clipMatch = pathname.match(/^\/([a-zA-Z0-9_-]+)/i);
    if (clipMatch) {
      return {
        kind: useRelayForTwitch ? "video" : "iframe",
        embedUrl: useRelayForTwitch
          ? `/api/media/twitch/clip/${encodeURIComponent(clipMatch[1])}.mp4`
          : `https://clips.twitch.tv/embed?clip=${encodeURIComponent(clipMatch[1])}&parent=${encodeURIComponent(parentHost)}&autoplay=${autoplay}`,
        externalUrl: parsed.toString(),
        providerLabel: useRelayForTwitch ? "Twitch Clip (Relay)" : "Twitch Clip",
      };
    }
  }
  if (host === "twitch.tv" || host === "m.twitch.tv" || host === "player.twitch.tv") {
    const clipMatch = pathname.match(/^\/[^/]+\/clip\/([a-zA-Z0-9_-]+)/i);
    if (clipMatch) {
      return {
        kind: useRelayForTwitch ? "video" : "iframe",
        embedUrl: useRelayForTwitch
          ? `/api/media/twitch/clip/${encodeURIComponent(clipMatch[1])}.mp4`
          : `https://clips.twitch.tv/embed?clip=${encodeURIComponent(clipMatch[1])}&parent=${encodeURIComponent(parentHost)}&autoplay=${autoplay}`,
        externalUrl: parsed.toString(),
        providerLabel: useRelayForTwitch ? "Twitch Clip (Relay)" : "Twitch Clip",
      };
    }
    const vodMatch = pathname.match(/^\/videos\/(\d+)/i);
    if (vodMatch) {
      return {
        kind: useRelayForTwitch ? "hls" : "iframe",
        embedUrl: useRelayForTwitch
          ? `/api/media/twitch/vod/${encodeURIComponent(vodMatch[1])}.m3u8`
          : `https://player.twitch.tv/?video=${encodeURIComponent(vodMatch[1])}&parent=${encodeURIComponent(parentHost)}&autoplay=${autoplay}`,
        externalUrl: parsed.toString(),
        providerLabel: useRelayForTwitch ? "Twitch VOD (HLS Relay)" : "Twitch VOD",
      };
    }
    const chMatch = pathname.match(/^\/([a-zA-Z0-9_]+)\/?$/);
    if (chMatch && !["directory", "videos", "downloads", "jobs"].includes(chMatch[1].toLowerCase())) {
      return {
        kind: useRelayForTwitch ? "hls" : "iframe",
        embedUrl: useRelayForTwitch
          ? `/api/media/twitch/live/${encodeURIComponent(chMatch[1].toLowerCase())}.m3u8`
          : `https://player.twitch.tv/?channel=${encodeURIComponent(chMatch[1])}&parent=${encodeURIComponent(parentHost)}&autoplay=${autoplay}`,
        externalUrl: parsed.toString(),
        providerLabel: useRelayForTwitch ? "Twitch Live (HLS Relay)" : "Twitch",
      };
    }
  }

  // Vimeo
  if (host === "vimeo.com" || host === "player.vimeo.com") {
    const vimeoMatch = pathname.match(/\/(?:video\/)?(\d+)/);
    if (vimeoMatch) {
      return {
        kind: "iframe",
        embedUrl: `https://player.vimeo.com/video/${vimeoMatch[1]}?autoplay=${autoplay ? 1 : 0}`,
        externalUrl: parsed.toString(),
        providerLabel: "Vimeo",
      };
    }
  }

  // Kick
  if (host === "kick.com" || host === "player.kick.com") {
    const kickMatch = pathname.match(/^\/([a-zA-Z0-9_-]+)/);
    if (kickMatch) {
      return {
        kind: "iframe",
        embedUrl: `https://player.kick.com/${encodeURIComponent(kickMatch[1])}`,
        externalUrl: parsed.toString(),
        providerLabel: "Kick",
      };
    }
  }

  // Fallback HTTPS embed
  if (parsed.protocol === "https:") {
    return {
      kind: "iframe",
      embedUrl: parsed.toString(),
      externalUrl: parsed.toString(),
      providerLabel: parsed.hostname,
    };
  }

  return null;
}

function formatRelativeTime(iso?: string | null): string {
  if (!iso) return "";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  const diffMin = Math.max(0, Math.round((Date.now() - ts) / 60_000));
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.round(diffHr / 24);
  if (diffDay < 14) return `${diffDay}d ago`;
  return new Date(ts).toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export const DeskVideoView: React.FC<DeskVideoViewProps> = ({
  theme,
  refreshToken = 0,
  stopSignal = 0,
  onPlaybackStart,
  onPlaybackStop,
  requestedPreset = null,
  requestedVideo = null,
}) => {
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [leftTab, setLeftTab] = useState<"live247" | "pins">("live247");
  const [liveCategory, setLiveCategory] = useState<LiveCategoryFilter>("All");
  const [livePresets, setLivePresets] = useState<DeskLiveStreamPreset[]>(FALLBACK_LIVE_PRESETS);
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [hlsError, setHlsError] = useState<string | null>(null);
  const [isActivelyPlaying, setIsActivelyPlaying] = useState(false);
  const videoElRef = useRef<HTMLVideoElement | null>(null);
  const prevStopSignalRef = useRef(stopSignal);

  const [sourceFilter, setSourceFilter] = useState<FeedSourceFilter>("All");
  const [searchQuery, setSearchQuery] = useState("");
  const [urlInput, setUrlInput] = useState("");
  const [urlError, setUrlError] = useState<string | null>(null);

  const [pins, setPins] = useState<PinnedVideoItem[]>(() => {
    try {
      const raw = localStorage.getItem(VIDEO_PINS_STORAGE_KEY);
      if (raw === null) return DEFAULT_PINNED_STREAMS;
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? (parsed as PinnedVideoItem[]) : DEFAULT_PINNED_STREAMS;
    } catch {
      return DEFAULT_PINNED_STREAMS;
    }
  });

  const [activeItem, setActiveItem] = useState<ActivePlaybackItem | null>(() => {
    try {
      const raw = localStorage.getItem(VIDEO_LAST_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw) as Partial<ActivePlaybackItem> | null;
      if (parsed && typeof parsed.url === "string" && parsed.url.trim()) {
        return {
          title: parsed.title || parsed.url,
          url: parsed.url,
          source: parsed.source || "Saved",
          preset_id: parsed.preset_id,
          channel_name: parsed.channel_name,
          thumbnail_url: parsed.thumbnail_url,
          autoplay: false,
        };
      }
      return null;
    } catch {
      return null;
    }
  });

  const [feedsLoading, setFeedsLoading] = useState(false);
  const [feedItems, setFeedItems] = useState<CuratedVideoItem[]>([]);

  useEffect(() => {
    try {
      localStorage.setItem(VIDEO_PINS_STORAGE_KEY, JSON.stringify(pins));
    } catch {
      // Ignore storage failures
    }
  }, [pins]);

  useEffect(() => {
    if (!activeItem) return;
    try {
      localStorage.setItem(
        VIDEO_LAST_STORAGE_KEY,
        JSON.stringify({
          title: activeItem.title,
          url: activeItem.url,
          source: activeItem.source,
          preset_id: activeItem.preset_id,
          channel_name: activeItem.channel_name,
          thumbnail_url: activeItem.thumbnail_url,
        })
      );
    } catch {
      // Ignore storage failures
    }
  }, [activeItem]);

  const loadFeeds = useCallback(async (force = false) => {
    setFeedsLoading(true);
    const [alphaRes, gamingRes, sitRes, baseballRes, kitchenRes] = await Promise.allSettled([
      stocksApi.getYouTubeFeed(force),
      sidequestApi.getVideoFeed({ tab: "all", force }),
      sitroomApi.getYouTubeFeed("all", force),
      baseballApi.getYouTubeFeed({ refresh: force }),
      chefApi.getSchoolVideos({ force_refresh: force }),
    ]);

    const merged: CuratedVideoItem[] = [];
    const seenVideoIds = new Set<string>();

    const pushItem = (item: CuratedVideoItem) => {
      if (!item.video_id || seenVideoIds.has(item.video_id)) return;
      seenVideoIds.add(item.video_id);
      merged.push(item);
    };

    if (alphaRes.status === "fulfilled") {
      for (const v of alphaRes.value.videos || []) {
        pushItem({
          id: `alpha-${v.video_id}`,
          video_id: v.video_id,
          source: "Alpha",
          title: v.title,
          channel_name: v.channel_name,
          thumbnail_url: v.thumbnail_url,
          video_url: v.video_url || `https://www.youtube.com/watch?v=${v.video_id}`,
          published_at: v.published_at,
          category: v.category,
        });
      }
    }

    if (gamingRes.status === "fulfilled") {
      for (const v of gamingRes.value.items || []) {
        const playableUrl =
          v.embed_kind === "youtube"
            ? v.watch_url || `https://www.youtube.com/watch?v=${v.embed_target}`
            : v.embed_kind === "twitch_stream"
            ? v.watch_url || `https://www.twitch.tv/${v.embed_target}`
            : v.embed_kind === "twitch_clip"
            ? v.watch_url || `https://clips.twitch.tv/${v.embed_target}`
            : v.fallback_mp4_url || v.embed_target || v.watch_url;
        if (!playableUrl) continue;
        pushItem({
          id: `gaming-${v.video_key}`,
          video_id: v.video_key || v.embed_target || playableUrl,
          source: "Gaming",
          title: v.title,
          channel_name: v.channel_name || v.matched_game_title || "Sidequest",
          thumbnail_url: v.thumbnail_url || null,
          video_url: playableUrl,
          published_at: v.published_at || null,
          category: v.matched_game_title || v.category || v.source,
        });
      }
    }

    if (sitRes.status === "fulfilled") {
      for (const v of sitRes.value.videos || []) {
        pushItem({
          id: `sitroom-${v.video_id}`,
          video_id: v.video_id,
          source: "SitRoom",
          title: v.title,
          channel_name: v.channel_name,
          thumbnail_url: v.thumbnail_url,
          video_url: v.video_url || `https://www.youtube.com/watch?v=${v.video_id}`,
          published_at: v.published_at,
          category: v.theater,
        });
      }
    }

    if (baseballRes.status === "fulfilled") {
      for (const v of baseballRes.value.videos || []) {
        pushItem({
          id: `baseball-${v.video_id}`,
          video_id: v.video_id,
          source: "Baseball",
          title: v.title,
          channel_name: v.channel_name,
          thumbnail_url: v.thumbnail_url,
          video_url: v.video_url || `https://www.youtube.com/watch?v=${v.video_id}`,
          published_at: v.published_at,
          category: v.category,
        });
      }
    }

    if (kitchenRes.status === "fulfilled") {
      for (const v of kitchenRes.value.videos || []) {
        pushItem({
          id: `kitchen-${v.video_id}`,
          video_id: v.video_id,
          source: "Kitchen",
          title: v.title,
          channel_name: v.channel_name,
          thumbnail_url: v.thumbnail_url,
          video_url: v.video_url || `https://www.youtube.com/watch?v=${v.video_id}`,
          published_at: v.published_at,
          category: v.style,
        });
      }
    }

    merged.sort((a, b) => {
      const ta = a.published_at ? Date.parse(a.published_at) : 0;
      const tb = b.published_at ? Date.parse(b.published_at) : 0;
      return (Number.isFinite(tb) ? tb : 0) - (Number.isFinite(ta) ? ta : 0);
    });

    setFeedItems(merged);
    setFeedsLoading(false);
  }, []);

  useEffect(() => {
    void loadFeeds(false);
    void coreApi
      .getDeskLivePresets()
      .then((res) => {
        if (Array.isArray(res) && res.length > 0) setLivePresets(res);
      })
      .catch(() => {
        // Keep local fallback presets
      });
  }, [loadFeeds]);

  useEffect(() => {
    if (refreshToken > 0) {
      void loadFeeds(true);
    }
  }, [refreshToken, loadFeeds]);

  const parsedActive = useMemo(() => {
    if (!activeItem) return null;
    if (activeItem.resolvedEmbedUrl) {
      return {
        kind: "iframe" as const,
        embedUrl: activeItem.autoplay
          ? activeItem.resolvedEmbedUrl
          : activeItem.resolvedEmbedUrl.replace(/([?&])autoplay=1\b/, "$1autoplay=0"),
        externalUrl: activeItem.externalWatchUrl || activeItem.url,
        thumbnailUrl: activeItem.thumbnail_url,
        providerLabel: activeItem.source || "YouTube Live",
      };
    }
    return parseVideoInput(activeItem.url, activeItem.autoplay);
  }, [activeItem]);

  useEffect(() => {
    setHlsError(null);
    if (!isActivelyPlaying || parsedActive?.kind !== "hls" || !parsedActive.embedUrl) {
      return;
    }
    const el = videoElRef.current;
    if (!el) return;

    let hls: Hls | null = null;
    if (Hls.isSupported()) {
      hls = new Hls({
        enableWorker: true,
        lowLatencyMode: true,
        liveSyncDurationCount: 3,
      });
      hls.loadSource(parsedActive.embedUrl);
      hls.attachMedia(el);
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        setHlsError(null);
        el.play().catch(() => undefined);
      });
      hls.on(Hls.Events.ERROR, (_ev, data) => {
        if (data.fatal) {
          setHlsError("Twitch stream is offline or HLS relay could not load this stream.");
        }
      });
    } else if (el.canPlayType("application/vnd.apple.mpegurl")) {
      el.src = parsedActive.embedUrl;
      const onErr = () =>
        setHlsError("Twitch stream is offline or HLS relay could not load this stream.");
      el.addEventListener("error", onErr, { once: true });
      return () => el.removeEventListener("error", onErr);
    } else {
      setHlsError("HLS playback is not supported in this browser.");
    }

    return () => {
      if (hls) {
        hls.destroy();
      }
    };
  }, [isActivelyPlaying, parsedActive?.kind, parsedActive?.embedUrl]);

  const isUrlPinned = useCallback(
    (url: string, presetId?: string) =>
      pins.some(
        (p) =>
          (presetId && p.preset_id && p.preset_id === presetId) ||
          p.url.trim().toLowerCase() === url.trim().toLowerCase()
      ),
    [pins]
  );

  const togglePinForItem = (item: {
    title: string;
    url: string;
    preset_id?: string;
    source?: string;
    channel_name?: string;
    thumbnail_url?: string | null;
  }) => {
    const targetUrl = item.url.trim();
    if (!targetUrl) return;
    if (isUrlPinned(targetUrl, item.preset_id)) {
      setPins((prev) =>
        prev.filter(
          (p) =>
            !(
              (item.preset_id && p.preset_id === item.preset_id) ||
              p.url.trim().toLowerCase() === targetUrl.toLowerCase()
            )
        )
      );
    } else {
      setPins((prev) => [
        {
          id: `pin-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
          title: item.title || targetUrl,
          url: targetUrl,
          preset_id: item.preset_id,
          source: item.source || "Pinned",
          channel_name: item.channel_name,
          thumbnail_url: item.thumbnail_url,
        },
        ...prev,
      ]);
    }
  };

  const startPlayback = useCallback(
    (nextItem: ActivePlaybackItem) => {
      const playingItem: ActivePlaybackItem = { ...nextItem, autoplay: true };
      setActiveItem(playingItem);
      setIsActivelyPlaying(true);
      onPlaybackStart?.({
        title: playingItem.title,
        subtitle: playingItem.channel_name || playingItem.source,
      });
    },
    [onPlaybackStart]
  );

  const stopPlayback = useCallback(() => {
    if (videoElRef.current) {
      try {
        videoElRef.current.pause();
      } catch {
        // Ignore media element errors
      }
    }
    setIsActivelyPlaying(false);
    setActiveItem((prev) => (prev ? { ...prev, autoplay: false } : null));
    onPlaybackStop?.();
  }, [onPlaybackStop]);

  useEffect(() => {
    if (stopSignal === prevStopSignalRef.current) return;
    prevStopSignalRef.current = stopSignal;
    stopPlayback();
  }, [stopSignal, stopPlayback]);

  const playLivePreset = async (preset: DeskLiveStreamPreset, forceRefresh = false) => {
    setStreamError(null);
    setResolvingId(preset.id);
    try {
      const res = await coreApi.resolveDeskLiveStream({ preset_id: preset.id, force: forceRefresh });
      startPlayback({
        title: res.title || preset.title,
        url: preset.url,
        preset_id: preset.id,
        source: preset.category,
        channel_name: res.channel_name || preset.channel_name,
        resolvedEmbedUrl: res.embed_url,
        externalWatchUrl: res.watch_url,
        autoplay: true,
      });
    } catch (err) {
      setStreamError(err instanceof Error ? err.message : `Could not tune ${preset.title}`);
    } finally {
      setResolvingId(null);
    }
  };

  const prevRequestedPresetNonceRef = useRef<number>(-1);
  useEffect(() => {
    if (!requestedPreset || !requestedPreset.presetId) return;
    if (requestedPreset.nonce === prevRequestedPresetNonceRef.current) return;
    prevRequestedPresetNonceRef.current = requestedPreset.nonce;
    const found = livePresets.find((p) => p.id === requestedPreset.presetId);
    if (found) {
      void playLivePreset(found, false);
    }
  }, [requestedPreset, livePresets]);

  const prevRequestedVideoNonceRef = useRef<number>(-1);
  useEffect(() => {
    if (!requestedVideo || !requestedVideo.url) return;
    if (requestedVideo.nonce === prevRequestedVideoNonceRef.current) return;
    prevRequestedVideoNonceRef.current = requestedVideo.nonce;
    setStreamError(null);
    setHlsError(null);
    startPlayback({
      title: requestedVideo.title,
      url: requestedVideo.url,
      source: requestedVideo.source || "Sidequest",
      channel_name: requestedVideo.channel_name,
      thumbnail_url: requestedVideo.thumbnail_url ?? null,
      autoplay: true,
    });
  }, [requestedVideo, startPlayback]);

  const playPinnedItem = async (pin: PinnedVideoItem) => {
    setStreamError(null);
    if (pin.preset_id) {
      const matchingPreset = livePresets.find((p) => p.id === pin.preset_id);
      if (matchingPreset) {
        await playLivePreset(matchingPreset, false);
        return;
      }
    }
    if (isYouTubeChannelOrHandleUrl(pin.url)) {
      setResolvingId(pin.id);
      try {
        const res = await coreApi.resolveDeskLiveStream({ url: pin.url });
        startPlayback({
          title: pin.title || res.title,
          url: pin.url,
          source: pin.source || res.source,
          channel_name: pin.channel_name || res.channel_name,
          thumbnail_url: pin.thumbnail_url,
          resolvedEmbedUrl: res.embed_url,
          externalWatchUrl: res.watch_url,
          autoplay: true,
        });
        return;
      } catch (err) {
        setStreamError(err instanceof Error ? err.message : `Could not load ${pin.title}`);
        return;
      } finally {
        setResolvingId(null);
      }
    }
    startPlayback({
      title: pin.title,
      url: pin.url,
      source: pin.source || "Pinned",
      channel_name: pin.channel_name,
      thumbnail_url: pin.thumbnail_url,
      autoplay: true,
    });
  };

  const handlePlayPastedUrl = async (pinToo = false) => {
    const trimmed = urlInput.trim();
    if (!trimmed) return;
    setStreamError(null);
    setUrlError(null);

    if (isYouTubeChannelOrHandleUrl(trimmed)) {
      setResolvingId("url-input");
      try {
        const normalizedUrl = trimmed.startsWith("@") ? `https://www.youtube.com/${trimmed}` : trimmed;
        const res = await coreApi.resolveDeskLiveStream({ url: normalizedUrl });
        const nextItem: ActivePlaybackItem = {
          title: res.title,
          url: normalizedUrl,
          source: "YouTube Live",
          channel_name: res.channel_name,
          resolvedEmbedUrl: res.embed_url,
          externalWatchUrl: res.watch_url,
          autoplay: true,
        };
        startPlayback(nextItem);
        if (pinToo && !isUrlPinned(nextItem.url)) {
          togglePinForItem(nextItem);
        }
        setUrlInput("");
        return;
      } catch (err) {
        setUrlError(err instanceof Error ? err.message : "Could not resolve live YouTube stream");
        return;
      } finally {
        setResolvingId(null);
      }
    }

    const parsed = parseVideoInput(trimmed, true);
    if (!parsed) {
      setUrlError("Enter a valid YouTube (video or @handle), Twitch, Vimeo, Kick, or direct video/HLS URL");
      return;
    }
    const label = parsed.providerLabel === "YouTube" ? `YouTube (${trimmed.slice(0, 32)})` : `${parsed.providerLabel} Stream`;
    const nextItem: ActivePlaybackItem = {
      title: label,
      url: trimmed,
      source: parsed.providerLabel,
      thumbnail_url: parsed.thumbnailUrl,
      autoplay: true,
    };
    startPlayback(nextItem);
    if (pinToo && !isUrlPinned(nextItem.url)) {
      togglePinForItem(nextItem);
    }
    setUrlInput("");
  };

  const filteredLivePresets = useMemo(() => {
    if (liveCategory === "All") return livePresets;
    return livePresets.filter((p) => p.category === liveCategory);
  }, [livePresets, liveCategory]);

  const filteredFeeds = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return feedItems.filter((item) => {
      if (sourceFilter !== "All" && sourceFilter !== "Pins" && sourceFilter !== "Live247" && item.source !== sourceFilter) {
        return false;
      }
      if (!q) return true;
      return (
        item.title.toLowerCase().includes(q) ||
        item.channel_name.toLowerCase().includes(q) ||
        item.source.toLowerCase().includes(q) ||
        (item.category || "").toLowerCase().includes(q)
      );
    });
  }, [feedItems, sourceFilter, searchQuery]);

  const filteredPins = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return pins;
    return pins.filter(
      (p) =>
        p.title.toLowerCase().includes(q) ||
        (p.channel_name || "").toLowerCase().includes(q) ||
        p.url.toLowerCase().includes(q)
    );
  }, [pins, searchQuery]);

  const activePinned = activeItem ? isUrlPinned(activeItem.url, activeItem.preset_id) : false;
  const sourceTabs: FeedSourceFilter[] = ["Live247", "All", "Alpha", "Gaming", "SitRoom", "Baseball", "Kitchen", "Pins"];
  const liveCategoryTabs: LiveCategoryFilter[] = ["All", "Markets", "News", "Cams", "Music"];

  const renderPasteUrlBar = () => (
    <div className="space-y-2">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void handlePlayPastedUrl(false);
        }}
        className="flex items-center gap-2"
      >
        <input
          type="text"
          value={urlInput}
          onChange={(e) => {
            setUrlInput(e.target.value);
            if (urlError) setUrlError(null);
          }}
          placeholder="Paste YouTube URL/@handle, Twitch, Vimeo, Kick..."
          className={`flex-1 min-w-0 px-3 py-2 rounded-lg border text-base focus:outline-none select-text ${theme.inputBg}`}
        />
        <button
          type="submit"
          disabled={resolvingId === "url-input"}
          className={`px-3.5 py-2 rounded-lg text-sm font-bold inline-flex items-center gap-1.5 shrink-0 ${theme.accentBtn}`}
          title="Play stream"
        >
          {resolvingId === "url-input" ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
          Play
        </button>
        <button
          type="button"
          onClick={() => void handlePlayPastedUrl(true)}
          disabled={resolvingId === "url-input"}
          className={`px-3 py-2 rounded-lg border text-sm font-semibold inline-flex items-center gap-1 shrink-0 hover:brightness-125 ${theme.badgeCls}`}
          title="Play and save to Quick Pins"
        >
          <Plus className="w-4 h-4" /> Pin
        </button>
      </form>
      {urlError && <div className="text-sm text-rose-400">{urlError}</div>}
    </div>
  );

  const renderLivePresetCards = (list: DeskLiveStreamPreset[]) =>
    list.map((preset) => {
      const isCurrent =
        activeItem?.preset_id === preset.id ||
        activeItem?.url.trim().toLowerCase() === preset.url.trim().toLowerCase();
      const pinned = isUrlPinned(preset.url, preset.id);
      const isBusy = resolvingId === preset.id;
      return (
        <div
          key={preset.id}
          className={`flex items-center justify-between gap-3 p-3 rounded-xl border transition ${
            isCurrent ? theme.accentSoft : `${theme.subCardBg} ${theme.borderCls} hover:brightness-110`
          }`}
        >
          <button
            type="button"
            onClick={() => void playLivePreset(preset, false)}
            disabled={isBusy}
            className="flex-1 min-w-0 flex items-center gap-3 text-left"
          >
            <span
              className={`p-2 rounded-lg border shrink-0 ${
                isCurrent ? theme.accentSoft : "bg-rose-500/15 border-rose-500/35 text-rose-300"
              }`}
            >
              {isBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Radio className="w-4 h-4" />}
            </span>
            <div className="min-w-0 flex-1">
              <div className={`text-base font-bold truncate ${theme.textPrimary}`}>{preset.title}</div>
              <div className="flex items-center gap-2 text-sm">
                <span className={`px-1.5 py-0.5 rounded text-xs font-bold uppercase ${theme.tagCls}`}>
                  {preset.category}
                </span>
                <span className={`truncate ${theme.textMuted}`}>{preset.channel_name}</span>
              </div>
            </div>
          </button>
          <button
            type="button"
            onClick={() =>
              togglePinForItem({
                title: preset.title,
                url: preset.url,
                preset_id: preset.id,
                source: preset.category,
                channel_name: preset.channel_name,
              })
            }
            className={`p-2 rounded-lg border shrink-0 transition ${
              pinned ? theme.accentSoft : `${theme.badgeCls} opacity-75 hover:opacity-100`
            }`}
            title={pinned ? "Remove from Saved Pins" : "Pin stream"}
          >
            <Star className={`w-4 h-4 ${pinned ? "fill-amber-400 text-amber-400" : ""}`} />
          </button>
        </div>
      );
    });

  const renderPinCards = (list: PinnedVideoItem[]) =>
    list.length === 0 ? (
      <div className={`text-base text-center py-8 ${theme.textMuted}`}>
        No saved pins yet. Star any 24/7 stream or Credenza video to pin it here.
      </div>
    ) : (
      list.map((pin) => {
        const isCurrent =
          (pin.preset_id && activeItem?.preset_id === pin.preset_id) ||
          activeItem?.url.trim().toLowerCase() === pin.url.trim().toLowerCase();
        const isBusy = resolvingId === pin.id || (Boolean(pin.preset_id) && resolvingId === pin.preset_id);
        return (
          <div
            key={pin.id}
            className={`flex items-center justify-between gap-3 p-3 rounded-xl border transition ${
              isCurrent ? theme.accentSoft : `${theme.subCardBg} ${theme.borderCls} hover:brightness-110`
            }`}
          >
            <button
              type="button"
              onClick={() => void playPinnedItem(pin)}
              disabled={isBusy}
              className="flex-1 min-w-0 flex items-center gap-3 text-left"
            >
              <span className="p-2 rounded-lg bg-amber-500/15 border border-amber-500/30 shrink-0">
                {isBusy ? <Loader2 className="w-4 h-4 animate-spin text-amber-400" /> : <Star className="w-4 h-4 text-amber-400 fill-amber-400" />}
              </span>
              <div className="min-w-0 flex-1">
                <div className={`text-base font-bold truncate ${theme.textPrimary}`}>{pin.title}</div>
                <div className={`text-sm truncate ${theme.textMuted}`}>{pin.channel_name || pin.url}</div>
              </div>
            </button>
            <button
              type="button"
              onClick={() => setPins((prev) => prev.filter((p) => p.id !== pin.id))}
              className={`p-2 rounded-lg border shrink-0 ${theme.badgeCls} hover:text-rose-400`}
              title="Delete pin"
            >
              <Trash2 className="w-4 h-4" />
            </button>
          </div>
        );
      })
    );

  return (
    <div className="flex-1 min-h-0 flex overflow-hidden">
      {/* LEFT RAIL (Desktop / Ultrawide): NOW PLAYING + PASTE URL + 24/7 LIVE DIRECTORY & SAVED PINS */}
      {sidebarOpen && (
        <aside
          className={`hidden xl:flex w-[440px] 2xl:w-[540px] shrink-0 border-r ${theme.borderCls} ${theme.cardBg} flex-col min-h-0`}
        >
          {/* NOW PLAYING SUMMARY CARD */}
          <div className={`p-3.5 border-b ${theme.dividerCls} space-y-2.5`}>
            <div className="flex items-center justify-between gap-2">
              <div className={`inline-flex items-center gap-2 text-sm font-bold uppercase tracking-wider ${theme.accentText}`}>
                <Tv className="w-4 h-4" /> Now Playing
              </div>
              {activeItem && (
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => togglePinForItem(activeItem)}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-sm font-semibold transition ${
                      activePinned ? theme.accentSoft : theme.badgeCls
                    }`}
                  >
                    <Star className={`w-4 h-4 ${activePinned ? "fill-amber-400 text-amber-400" : ""}`} />
                    {activePinned ? "Pinned" : "Pin"}
                  </button>
                  {parsedActive && (
                    <a
                      href={parsedActive.externalUrl}
                      target="_blank"
                      rel="noreferrer"
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-sm font-semibold hover:brightness-125 ${theme.badgeCls}`}
                      title="Open in new browser tab"
                    >
                      <ExternalLink className="w-4 h-4" /> Open
                    </a>
                  )}
                </div>
              )}
            </div>

            {activeItem ? (
              <div className="space-y-1">
                <div className={`text-lg font-bold line-clamp-2 leading-snug ${theme.textPrimary}`}>
                  {activeItem.title}
                </div>
                <div className="flex items-center gap-2 text-sm">
                  <span className={`px-2 py-0.5 rounded text-xs font-bold uppercase ${theme.tagCls}`}>
                    {parsedActive?.providerLabel || activeItem.source}
                  </span>
                  {activeItem.channel_name && (
                    <span className={`truncate ${theme.textMuted}`}>{activeItem.channel_name}</span>
                  )}
                </div>
              </div>
            ) : (
              <div className={`text-base ${theme.textMuted}`}>
                Pick a 24/7 stream below, choose a Credenza video on the right, or paste a URL.
              </div>
            )}
          </div>

          {/* PASTE STREAM URL */}
          <div className={`p-3.5 border-b ${theme.dividerCls}`}>{renderPasteUrlBar()}</div>

          {/* 24/7 DIRECTORY vs SAVED PINS SWITCHER + CATEGORY PILLS */}
          <div className={`px-3.5 py-2.5 border-b ${theme.dividerCls} space-y-2`}>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setLeftTab("live247")}
                className={`flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-bold transition ${
                  leftTab === "live247" ? theme.accentSoft : theme.badgeCls
                }`}
              >
                <Radio className="w-4 h-4 text-rose-400" />
                24/7 Live ({livePresets.length})
              </button>
              <button
                type="button"
                onClick={() => setLeftTab("pins")}
                className={`flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-bold transition ${
                  leftTab === "pins" ? theme.accentSoft : theme.badgeCls
                }`}
              >
                <Star className="w-4 h-4 text-amber-400 fill-amber-400" />
                Saved Pins ({pins.length})
              </button>
            </div>

            {leftTab === "live247" && (
              <div className="flex flex-wrap items-center gap-1.5">
                {liveCategoryTabs.map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setLiveCategory(cat)}
                    className={`px-2.5 py-1 rounded-md border text-xs font-bold transition ${
                      liveCategory === cat ? theme.accentSoft : `${theme.badgeCls} opacity-80 hover:opacity-100`
                    }`}
                  >
                    {cat}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* SCROLLABLE 24/7 STREAMS OR PINS LIST */}
          <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-2.5">
            {leftTab === "live247" ? renderLivePresetCards(filteredLivePresets) : renderPinCards(pins)}
          </div>
        </aside>
      )}

      {/* CENTER: MAIN VIDEO PLAYER STAGE */}
      <div className="flex-1 min-w-0 flex flex-col bg-black">
        {/* PLAYER VIEWPORT */}
        <div className="flex-1 min-h-0 relative bg-black flex items-center justify-center overflow-hidden">
          {resolvingId && (
            <div className="absolute top-3 left-1/2 -translate-x-1/2 z-10 inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-slate-950/90 border border-slate-700 text-sm font-semibold text-slate-100 shadow-lg">
              <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
              Tuning live stream...
            </div>
          )}
          {parsedActive && activeItem ? (
            !isActivelyPlaying ? (
              <div className="w-full h-full relative flex items-center justify-center p-6">
                {parsedActive.thumbnailUrl && (
                  <img
                    src={parsedActive.thumbnailUrl}
                    alt={activeItem.title}
                    className="absolute inset-0 w-full h-full object-cover opacity-25 blur-sm"
                  />
                )}
                <div className="relative z-10 max-w-xl w-full rounded-2xl border border-white/15 bg-slate-950/85 backdrop-blur-md p-6 text-center space-y-4 shadow-2xl">
                  <div className={`mx-auto w-14 h-14 rounded-2xl border flex items-center justify-center ${theme.accentSoft}`}>
                    <Tv className="w-7 h-7" />
                  </div>
                  <div className="space-y-1">
                    <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                      Video Stopped · {parsedActive.providerLabel}
                    </div>
                    <h3 className="text-xl font-bold text-slate-100 line-clamp-2">{activeItem.title}</h3>
                    {activeItem.channel_name && (
                      <p className="text-sm text-slate-400">{activeItem.channel_name}</p>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => startPlayback(activeItem)}
                    className={`inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-base font-bold transition ${theme.accentBtn}`}
                  >
                    <Play className="w-5 h-5 fill-current" /> Resume Video
                  </button>
                </div>
              </div>
            ) : parsedActive.kind === "video" || parsedActive.kind === "hls" ? (
              <div className="relative w-full h-full bg-black">
                <video
                  ref={videoElRef}
                  key={parsedActive.embedUrl}
                  src={parsedActive.kind === "video" ? parsedActive.embedUrl : undefined}
                  controls
                  autoPlay
                  playsInline
                  onError={() => {
                    if (parsedActive.kind === "video") {
                      setHlsError("Could not load direct video stream.");
                    }
                  }}
                  onPlay={() => {
                    setIsActivelyPlaying(true);
                    onPlaybackStart?.({
                      title: activeItem.title,
                      subtitle: activeItem.channel_name || activeItem.source,
                    });
                  }}
                  className="w-full h-full bg-black object-contain"
                />
                {hlsError && (
                  <div className="absolute inset-0 bg-slate-950/90 flex flex-col items-center justify-center p-6 text-center gap-3">
                    <div className="text-sm font-bold text-rose-300">{hlsError}</div>
                    <a
                      href={parsedActive.externalUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-violet-600 hover:bg-violet-500 text-white text-xs font-bold"
                    >
                      Open on Twitch <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  </div>
                )}
              </div>
            ) : (
              <iframe
                key={parsedActive.embedUrl}
                src={parsedActive.embedUrl}
                title={activeItem.title || "Desk Video Player"}
                className="w-full h-full border-0"
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share; fullscreen"
                allowFullScreen
                referrerPolicy="strict-origin-when-cross-origin"
              />
            )
          ) : (
            <div className="max-w-2xl px-6 text-center space-y-4">
              <div className={`mx-auto w-16 h-16 rounded-2xl border flex items-center justify-center ${theme.accentSoft}`}>
                <Film className="w-8 h-8" />
              </div>
              <div className="space-y-1.5">
                <h2 className={`text-2xl font-bold ${theme.textPrimary}`}>Ultrawide Desk Theater</h2>
                <p className={`text-base ${theme.textMuted}`}>
                  Launch a 24/7 live channel on the left, pick a Credenza video on the right, or paste any stream URL.
                </p>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-2.5">
                {livePresets.slice(0, 6).map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => void playLivePreset(preset, false)}
                    className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border text-base font-semibold hover:brightness-125 transition ${theme.accentSoft}`}
                  >
                    <Radio className="w-4 h-4 text-rose-400" /> {preset.title}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* BOTTOM PLAYER CONTROLS BAR (right above Sports Scorecard Ticker) */}
        <div
          className={`h-11 shrink-0 px-4 ${theme.subCardBg} border-t ${theme.borderCls} flex items-center justify-between gap-3`}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <Tv className={`w-5 h-5 shrink-0 ${theme.accentText}`} />
            {activeItem ? (
              <>
                <span className={`px-2 py-0.5 rounded text-xs font-bold uppercase shrink-0 ${theme.tagCls}`}>
                  {parsedActive?.providerLabel || activeItem.source}
                </span>
                <span className={`text-base font-bold truncate ${theme.textPrimary}`} title={activeItem.title}>
                  {activeItem.title}
                </span>
                {activeItem.channel_name && (
                  <span className={`hidden sm:inline truncate text-sm ${theme.textMuted}`}>
                    · {activeItem.channel_name}
                  </span>
                )}
              </>
            ) : (
              <span className={`text-base ${theme.textMuted}`}>
                Select a 24/7 channel, Credenza feed video, or paste a stream URL
              </span>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {streamError && (
              <span className="hidden md:inline-flex items-center px-2.5 py-1 rounded border border-rose-500/40 bg-rose-500/15 text-rose-200 text-xs font-semibold">
                {streamError}
              </span>
            )}
            {activeItem && (
              <>
                {isActivelyPlaying && (
                  <button
                    type="button"
                    onClick={stopPlayback}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-rose-500/40 bg-rose-500/15 hover:bg-rose-500/25 text-rose-200 text-sm font-semibold transition"
                    title="Stop video playback"
                  >
                    <Square className="w-3.5 h-3.5 fill-current" /> Stop
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => togglePinForItem(activeItem)}
                  className={`xl:hidden inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-sm font-semibold transition ${
                    activePinned ? theme.accentSoft : theme.badgeCls
                  }`}
                  title={activePinned ? "Remove from Saved Pins" : "Pin stream for quick access"}
                >
                  <Star className={`w-4 h-4 ${activePinned ? "fill-amber-400 text-amber-400" : ""}`} />
                  {activePinned ? "Pinned" : "Pin"}
                </button>
                {parsedActive && (
                  <a
                    href={parsedActive.externalUrl}
                    target="_blank"
                    rel="noreferrer"
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-sm font-semibold hover:brightness-125 ${theme.badgeCls}`}
                    title="Open in new browser tab"
                  >
                    <ExternalLink className="w-4 h-4" /> Open
                  </a>
                )}
              </>
            )}

            <button
              type="button"
              onClick={() => setSidebarOpen((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg border text-sm font-semibold hover:brightness-125 transition ${theme.badgeCls}`}
              title={sidebarOpen ? "Collapse left & right panels for theater focus" : "Show left channels & right video feeds"}
            >
              {sidebarOpen ? <PanelRightClose className="w-4 h-4" /> : <PanelRightOpen className="w-4 h-4" />}
              {sidebarOpen ? "Hide Panels" : "Show Panels"}
            </button>
          </div>
        </div>
      </div>

      {/* RIGHT RAIL: LARGER CREDENZA VIDEO FEEDS (PLUS LIVE/PINS TABS ON COMPACT VIEWPORTS) */}
      {sidebarOpen && (
        <aside
          className={`w-[460px] xl:w-[580px] 2xl:w-[700px] shrink-0 border-l ${theme.borderCls} ${theme.cardBg} flex flex-col min-h-0`}
        >
          {/* Compact-viewport Paste URL bar (hidden on xl where left rail shows it) */}
          <div className={`xl:hidden p-3 border-b ${theme.dividerCls}`}>{renderPasteUrlBar()}</div>

          {/* SOURCE FILTER TABS + SEARCH */}
          <div className={`px-3.5 py-3 border-b ${theme.dividerCls} space-y-2.5`}>
            <div className="flex items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {sourceTabs.map((tab) => {
                  const active = sourceFilter === tab;
                  const compactOnly = tab === "Pins" || tab === "Live247";
                  return (
                    <button
                      key={tab}
                      type="button"
                      onClick={() => setSourceFilter(tab)}
                      className={`${compactOnly ? "xl:hidden " : ""}px-3 py-1.5 rounded-lg text-sm 2xl:text-base font-bold border transition ${
                        active ? theme.accentSoft : `${theme.badgeCls} opacity-85 hover:opacity-100`
                      }`}
                    >
                      {tab === "Live247" ? "24/7 Live" : tab}
                    </button>
                  );
                })}
              </div>
              <button
                type="button"
                onClick={() => void loadFeeds(true)}
                disabled={feedsLoading}
                className={`p-2 rounded-lg border text-sm shrink-0 ${theme.badgeCls}`}
                title="Refresh Credenza video feeds"
              >
                <RefreshCw className={`w-4 h-4 ${feedsLoading ? `animate-spin ${theme.accentText}` : ""}`} />
              </button>
            </div>

            {sourceFilter !== "Live247" && (
              <div className="relative">
                <Search className={`w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 ${theme.textMuted}`} />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter Credenza video feeds by title, channel, or ticker..."
                  className={`w-full pl-9 pr-3 py-2 rounded-lg border text-base focus:outline-none select-text ${theme.inputBg}`}
                />
              </div>
            )}
          </div>

          {/* SCROLLABLE LARGE VIDEO FEED LIST */}
          <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-2.5">
            {sourceFilter === "Live247" ? (
              renderLivePresetCards(livePresets)
            ) : sourceFilter === "Pins" ? (
              renderPinCards(filteredPins)
            ) : feedsLoading && feedItems.length === 0 ? (
              <div className={`flex items-center justify-center gap-2.5 py-12 text-base ${theme.textMuted}`}>
                <Loader2 className="w-5 h-5 animate-spin" /> Loading Credenza feeds...
              </div>
            ) : filteredFeeds.length === 0 ? (
              <div className={`text-base text-center py-10 ${theme.textMuted}`}>
                No videos found for this filter. Paste any URL on the left to watch immediately.
              </div>
            ) : (
              filteredFeeds.map((item) => {
                const isCurrent = activeItem?.url.trim().toLowerCase() === item.video_url.trim().toLowerCase();
                const pinned = isUrlPinned(item.video_url);
                const thumb =
                  item.thumbnail_url ||
                  (/^[a-zA-Z0-9_-]{11}$/.test(item.video_id)
                    ? `https://i.ytimg.com/vi/${item.video_id}/hqdefault.jpg`
                    : "");
                const relTime = formatRelativeTime(item.published_at);
                return (
                  <div
                    key={item.id}
                    className={`group flex gap-3.5 p-3 rounded-xl border transition ${
                      isCurrent ? theme.accentSoft : `${theme.subCardBg} ${theme.borderCls} hover:brightness-110`
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() =>
                        startPlayback({
                          title: item.title,
                          url: item.video_url,
                          source: item.source,
                          channel_name: item.channel_name,
                          thumbnail_url: thumb || null,
                          autoplay: true,
                        })
                      }
                      className="flex gap-3.5 flex-1 min-w-0 text-left"
                    >
                      <div className="w-40 2xl:w-44 aspect-video rounded-lg overflow-hidden bg-black shrink-0 relative border border-white/10">
                        {thumb && (
                          <img
                            src={thumb}
                            alt={item.title}
                            loading="lazy"
                            onError={(e) => {
                              e.currentTarget.style.display = "none";
                            }}
                            className="w-full h-full object-cover"
                          />
                        )}
                        <span className="absolute bottom-1.5 right-1.5 px-1.5 py-0.5 rounded bg-black/80 text-xs font-bold text-white inline-flex items-center">
                          <Play className="w-3.5 h-3.5 fill-white" />
                        </span>
                      </div>
                      <div className="flex-1 min-w-0 flex flex-col justify-between py-0.5 gap-1.5">
                        <div className={`text-base 2xl:text-lg font-bold line-clamp-2 leading-snug ${theme.textPrimary}`}>
                          {item.title}
                        </div>
                        <div className="flex items-center gap-2 text-sm flex-wrap">
                          <span className={`px-2 py-0.5 rounded font-bold uppercase text-xs ${theme.tagCls}`}>
                            {item.source}
                          </span>
                          <span className={`truncate font-medium ${theme.textSecondary}`}>{item.channel_name}</span>
                          {relTime && <span className={theme.textMuted}>· {relTime}</span>}
                        </div>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() =>
                        togglePinForItem({
                          title: item.title,
                          url: item.video_url,
                          source: item.source,
                          channel_name: item.channel_name,
                          thumbnail_url: thumb,
                        })
                      }
                      className={`self-start p-1.5 rounded-lg border transition shrink-0 ${
                        pinned ? theme.accentSoft : `${theme.badgeCls} opacity-75 group-hover:opacity-100`
                      }`}
                      title={pinned ? "Remove from Pins" : "Save to Quick Pins"}
                    >
                      <Star className={`w-4 h-4 ${pinned ? "fill-amber-400 text-amber-400" : ""}`} />
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </aside>
      )}
    </div>
  );
};
