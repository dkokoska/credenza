import type {
  ReelAiBriefResponse,
  ReelChannelItem,
  ReelFolderItem,
  ReelPlaylistItem,
  ReelQueueItem,
  ReelSavedQueryItem,
  ReelStatusResponse,
  ReelVideoItem,
} from "../../apps/reel/types";
import { getDemoPhotoUrl } from "../demoMedia";
import { type DemoParsedRequest, loadSlice, nowIso, saveSlice } from "../demoStore";

interface ReelDemoState {
  status: ReelStatusResponse;
  folders: ReelFolderItem[];
  channels: ReelChannelItem[];
  videos: ReelVideoItem[];
  queue: ReelQueueItem[];
  briefs: ReelAiBriefResponse[];
  playlists: ReelPlaylistItem[];
  savedQueries?: ReelSavedQueryItem[];
}

function createInitialState(): ReelDemoState {
  const now = nowIso();
  const folders: ReelFolderItem[] = [
    { id: 1, name: "Engineering", color: "rose", sort_order: 0, created_at: now, channel_count: 2, unwatched_count: 2 },
    { id: 2, name: "Markets", color: "cyan", sort_order: 1, created_at: now, channel_count: 1, unwatched_count: 1 },
  ];
  const channels: ReelChannelItem[] = [
    {
      channel_id: "UCdemoEng001",
      title: "Kernel Lab",
      handle: "@kernellab",
      folder_id: 1,
      folder_name: "Engineering",
      folder_color: "rose",
      source: "oauth",
      enabled: true,
      added_at: now,
      video_count: 2,
      is_credenza_virtual: false,
    },
    {
      channel_id: "UCdemoEng002",
      title: "Graphics Deep Dive",
      handle: "@graphicsdive",
      folder_id: 1,
      folder_name: "Engineering",
      folder_color: "rose",
      source: "oauth",
      enabled: true,
      added_at: now,
      video_count: 1,
      is_credenza_virtual: false,
    },
    {
      channel_id: "UCdemoMkt001",
      title: "Macro Signal Desk",
      handle: "@macrosignal",
      folder_id: 2,
      folder_name: "Markets",
      folder_color: "cyan",
      source: "manual",
      enabled: true,
      added_at: now,
      video_count: 1,
      is_credenza_virtual: false,
    },
  ];
  const videos: ReelVideoItem[] = [
    {
      video_id: "dQw4w9WgXcQ",
      channel_id: "UCdemoEng001",
      channel_title: "Kernel Lab",
      title: "Quantizing 26B Local Models Without Losing Tool-Calling Accuracy",
      description: "0:00 Intro\n3:15 KV-Cache Math\n11:40 Benchmarks\n20:10 Recommendations",
      thumbnail_url: getDemoPhotoUrl(1),
      published_at: now,
      duration_sec: 1480,
      is_short: false,
      live_status: "none",
      view_count: 128400,
      like_count: 6200,
      folder_id: 1,
      folder_name: "Engineering",
      folder_color: "rose",
      position_sec: 245,
      watched: false,
      rating: "none",
      in_queue: true,
      has_brief: true,
    },
    {
      video_id: "demoVid0002",
      channel_id: "UCdemoEng002",
      channel_title: "Graphics Deep Dive",
      title: "Why Hardware Video Decoders Stall Under D3D11 Compositors",
      description: "A walkthrough of DirectComposition, swap chains, and VP9 frame queues.",
      thumbnail_url: getDemoPhotoUrl(2),
      published_at: now,
      duration_sec: 1120,
      is_short: false,
      live_status: "none",
      view_count: 54200,
      folder_id: 1,
      folder_name: "Engineering",
      folder_color: "rose",
      position_sec: 0,
      watched: false,
      rating: "like",
      in_queue: false,
      has_brief: false,
    },
    {
      video_id: "demoVid0003",
      channel_id: "UCdemoMkt001",
      channel_title: "Macro Signal Desk",
      title: "Weekly Liquidity, Yield Curve & Capex Check-In",
      description: "Key takeaways across bond auctions, credit spreads, and hyperscaler capex.",
      thumbnail_url: getDemoPhotoUrl(3),
      published_at: now,
      duration_sec: 1860,
      is_short: false,
      live_status: "none",
      view_count: 89100,
      folder_id: 2,
      folder_name: "Markets",
      folder_color: "cyan",
      position_sec: 0,
      watched: false,
      rating: "none",
      in_queue: false,
      has_brief: false,
    },
    {
      video_id: "demoShort04",
      channel_id: "UCdemoEng001",
      channel_title: "Kernel Lab",
      title: "60-Second Tip: Faster SQLite WAL Checkpoints #shorts",
      description: "Quick checkpoint tip #shorts",
      thumbnail_url: getDemoPhotoUrl(4),
      published_at: now,
      duration_sec: 48,
      is_short: true,
      live_status: "none",
      view_count: 23000,
      folder_id: 1,
      folder_name: "Engineering",
      folder_color: "rose",
      position_sec: 0,
      watched: false,
      rating: "none",
      in_queue: false,
      has_brief: false,
    },
  ];
  const briefs: ReelAiBriefResponse[] = [
    {
      video_id: "dQw4w9WgXcQ",
      title: videos[0].title,
      channel_title: "Kernel Lab",
      thumbnail_url: videos[0].thumbnail_url,
      duration_sec: 1480,
      summary:
        "Benchmarks Q4_K_M, IQ4_XS, and FP8 quantization on tool-calling accuracy and latency, showing that keeping attention and KV cache in FP16 preserves structured JSON reliability while halving VRAM.",
      takeaways: [
        "Q4_K_M retains ~98% of FP16 function-calling pass rate on 26B MoE models.",
        "Aggressive 4-bit KV cache quantization disproportionately hurts long multi-tool prompts.",
        "Disable hidden thinking traces for fast deterministic extraction endpoints.",
      ],
      chapters: [
        { time: "0:00", title: "Intro", note: "Why tool calling breaks first under quantization." },
        { time: "3:15", title: "KV-Cache Math", note: "Comparing FP16 vs Q8_0 vs Q4_0 memory growth." },
        { time: "11:40", title: "Benchmarks", note: "Throughput and JSON validity across 500 prompts." },
      ],
      model_used: "demo:local-llm",
      created_at: now,
      cached: true,
    },
  ];
  const playlists: ReelPlaylistItem[] = [
    {
      playlist_id: "PLdemoWatchLater",
      title: "Weekend Deep Dives",
      description: "Long-form engineering and markets videos",
      thumbnail_url: getDemoPhotoUrl(1),
      item_count: 3,
      privacy_status: "private",
      channel_title: "Demo Account",
      updated_at: now,
    },
  ];
  const queue: ReelQueueItem[] = [
    {
      id: 1,
      video_id: videos[0].video_id,
      title: videos[0].title,
      channel_id: videos[0].channel_id,
      channel_title: videos[0].channel_title,
      thumbnail_url: videos[0].thumbnail_url,
      duration_sec: videos[0].duration_sec,
      position: 0,
      added_at: now,
      position_sec: 245,
      watched: false,
    },
  ];
  return {
    status: {
      has_api_key: true,
      api_key_masked: "AIza…DEMO",
      api_key_source: "settings",
      has_oauth_client: true,
      oauth_client_id_masked: "demo…apps",
      oauth_redirect_uri: "http://localhost:8000/api/reel/oauth/callback",
      oauth_connected: true,
      oauth_account_title: "Demo YouTube",
      oauth_account_handle: "@demo",
      sponsorblock_enabled: true,
      sponsorblock_categories: ["sponsor", "selfpromo", "interaction", "intro", "outro"],
      hide_shorts_default: true,
      include_credenza_channels: false,
      last_feed_sync_at: now,
      last_oauth_sync_at: now,
      quota_date: now.slice(0, 10),
      quota_used_today: 108,
      quota_daily_limit: 10000,
      quota_remaining: 9892,
      folder_count: folders.length,
      channel_count: channels.length,
      video_count: videos.length,
      unwatched_count: videos.filter((v) => !v.watched).length,
      queue_count: queue.length,
      brief_count: briefs.length,
    },
    folders,
    channels,
    videos,
    queue,
    briefs,
    playlists,
    savedQueries: [
      { id: 1, label: "local LLM", query: "local", created_at: now },
      { id: 2, label: "Macro", query: "macro", created_at: now },
    ],
  };
}

export function handleReelDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (!path.startsWith("/api/reel")) return undefined;

  const st = loadSlice<ReelDemoState>("reel", createInitialState);

  if (path === "/api/reel/status" && method === "GET") {
    return {
      ...st.status,
      folder_count: st.folders.length,
      channel_count: st.channels.length,
      video_count: st.videos.length,
      unwatched_count: st.videos.filter((v) => !v.watched).length,
      queue_count: st.queue.length,
      brief_count: st.briefs.length,
    };
  }

  if (path === "/api/reel/settings" && method === "PUT") {
    const p = (body || {}) as Record<string, unknown>;
    if (typeof p.sponsorblock_enabled === "boolean") st.status.sponsorblock_enabled = p.sponsorblock_enabled;
    if (Array.isArray(p.sponsorblock_categories)) st.status.sponsorblock_categories = p.sponsorblock_categories as string[];
    if (typeof p.hide_shorts_default === "boolean") st.status.hide_shorts_default = p.hide_shorts_default;
    if (typeof p.include_credenza_channels === "boolean") st.status.include_credenza_channels = p.include_credenza_channels;
    saveSlice("reel", st);
    return st.status;
  }

  if (path === "/api/reel/folders" && method === "GET") return st.folders;
  if (path === "/api/reel/folders" && method === "POST") {
    const p = (body || {}) as { name?: string; color?: string };
    const next: ReelFolderItem = {
      id: Math.max(0, ...st.folders.map((f) => f.id)) + 1,
      name: p.name || "Topic",
      color: p.color || "rose",
      sort_order: st.folders.length,
      created_at: nowIso(),
      channel_count: 0,
    };
    st.folders.push(next);
    saveSlice("reel", st);
    return next;
  }

  if (path === "/api/reel/channels" && method === "GET") return st.channels;
  if (path === "/api/reel/channels/auto-categorize" && method === "POST") {
    return {
      folders: [
        { name: "AI & Tech", color: "rose", count: 2 },
        { name: "Markets", color: "cyan", count: 1 },
      ],
      assignments: st.channels.map((c) => ({
        channel_id: c.channel_id,
        channel_title: c.title,
        folder: c.folder_name || "AI & Tech",
      })),
      model_used: "demo:local-llm",
      total_channels: st.channels.length,
    };
  }
  if (path === "/api/reel/channels/apply-categorization" && method === "POST") {
    return { created_folders: 0, updated_channels: st.channels.length, folders: st.folders };
  }
  if (path === "/api/reel/saved-queries" && method === "GET") {
    return st.savedQueries || [];
  }
  if (path === "/api/reel/saved-queries" && method === "POST") {
    const p = (body || {}) as { label?: string; query?: string };
    const list = st.savedQueries || [];
    const item: ReelSavedQueryItem = {
      id: Math.max(0, ...list.map((x) => x.id)) + 1,
      label: p.label || p.query || "Topic",
      query: p.query || "",
      created_at: nowIso(),
    };
    st.savedQueries = [...list, item];
    saveSlice("reel", st);
    return item;
  }
  if (path.startsWith("/api/reel/saved-queries/") && method === "DELETE") {
    const qid = Number(path.slice("/api/reel/saved-queries/".length));
    st.savedQueries = (st.savedQueries || []).filter((x) => x.id !== qid);
    saveSlice("reel", st);
    return { deleted: qid };
  }
  if (path === "/api/reel/hubs" && method === "GET") {
    const hideShorts = query.get("hide_shorts") !== "false";
    return {
      shelves: st.folders.map((f) => {
        const vids = st.videos.filter(
          (v) => v.folder_id === f.id && (!hideShorts || !v.is_short)
        );
        return {
          folder_id: String(f.id),
          name: f.name,
          color: f.color,
          unwatched_count: vids.filter((v) => !v.watched).length,
          total: vids.length,
          videos: vids,
        };
      }),
    };
  }
  if (path === "/api/reel/local-search" && method === "GET") {
    const q = (query.get("q") || "").toLowerCase();
    return {
      query: query.get("q") || "",
      videos: st.videos.filter((v) => v.title.toLowerCase().includes(q) || v.channel_title.toLowerCase().includes(q)),
      channels: st.channels.filter((c) => c.title.toLowerCase().includes(q)),
      briefs: st.briefs.filter((b) => b.title.toLowerCase().includes(q) || b.summary.toLowerCase().includes(q)),
      transcript_hits: [
        {
          video_id: st.videos[0].video_id,
          title: st.videos[0].title,
          channel_title: st.videos[0].channel_title,
          thumbnail_url: st.videos[0].thumbnail_url,
          start_sec: 195,
          time_label: "3:15",
          snippet: "Keeping the KV cache in higher precision preserves tool-calling accuracy.",
        },
      ],
    };
  }
  if (path === "/api/reel/feed" && method === "GET") {
    const folderId = query.get("folder_id") || "";
    const channelId = query.get("channel_id") || "";
    const unwatchedOnly = query.get("unwatched_only") === "true";
    const hideShorts = query.get("hide_shorts") !== "false";
    const q = (query.get("q") || "").toLowerCase();
    const limit = Math.max(1, Math.min(200, Number(query.get("limit") || 60) || 60));
    const offset = Math.max(0, Number(query.get("offset") || 0) || 0);
    const items = st.videos.filter((v) => {
      if (channelId && v.channel_id !== channelId) return false;
      if (folderId === "unfiled" && v.folder_id != null) return false;
      if (folderId && folderId !== "credenza" && folderId !== "unfiled" && String(v.folder_id) !== folderId) return false;
      if (unwatchedOnly && v.watched) return false;
      if (hideShorts && v.is_short) return false;
      if (q && !v.title.toLowerCase().includes(q) && !v.channel_title.toLowerCase().includes(q)) return false;
      return true;
    });
    const paged = items.slice(offset, offset + limit);
    return {
      items: paged,
      total: items.length,
      limit,
      offset,
      last_feed_sync_at: st.status.last_feed_sync_at,
      enriched_count: paged.length,
      sync_errors: [],
    };
  }

  if (path === "/api/reel/feed/refresh" && method === "POST") {
    return { fetched_count: st.videos.length, enriched_count: 0, sync_errors: [], synced_at: nowIso() };
  }

  if (path === "/api/reel/search" && method === "GET") {
    const q = query.get("q") || "";
    return {
      query: q,
      items: st.videos.slice(0, 3).map((v) => ({
        kind: "video",
        id: v.video_id,
        title: v.title,
        description: v.description || "",
        channel_id: v.channel_id,
        channel_title: v.channel_title,
        thumbnail_url: v.thumbnail_url,
        published_at: v.published_at,
        duration_sec: v.duration_sec,
        is_short: v.is_short,
        live_status: "none",
        view_count: v.view_count,
        is_subscribed: true,
        in_queue: v.in_queue,
        watched: v.watched,
      })),
      next_page_token: null,
      total_results: 3,
      requires_api_key: false,
    };
  }

  const videoMatch = path.match(/^\/api\/reel\/videos\/([^/]+)(?:\/(.+))?$/);
  if (videoMatch) {
    const vid = decodeURIComponent(videoMatch[1]);
    const sub = videoMatch[2] || "";
    const found = st.videos.find((v) => v.video_id === vid) || st.videos[0];
    if (!sub && method === "GET") {
      return {
        ...found,
        chapters: [
          { start_sec: 0, time_label: "0:00", title: "Intro" },
          { start_sec: 195, time_label: "3:15", title: "Deep Dive" },
          { start_sec: 700, time_label: "11:40", title: "Benchmarks" },
        ],
        is_subscribed: true,
      };
    }
    if (sub === "state" && method === "PATCH") {
      const p = (body || {}) as { watched?: boolean; position_sec?: number };
      if (typeof p.watched === "boolean") found.watched = p.watched;
      if (typeof p.position_sec === "number") found.position_sec = p.position_sec;
      saveSlice("reel", st);
      return { video_id: found.video_id, position_sec: found.position_sec, watched: found.watched, rating: found.rating };
    }
    if (sub === "rate" && method === "POST") {
      const p = (body || {}) as { rating?: string };
      found.rating = p.rating || "none";
      saveSlice("reel", st);
      return { video_id: found.video_id, rating: found.rating, synced_to_youtube: true };
    }
    if (sub === "transcript" && method === "GET") {
      return {
        video_id: vid,
        language: "en",
        available: true,
        cached: true,
        chapters: [
          { start_sec: 0, time_label: "0:00", title: "Intro" },
          { start_sec: 195, time_label: "3:15", title: "Deep Dive" },
        ],
        segments: [
          { start: 0, duration: 12, text: "Welcome back — today we are benchmarking local quantized models." },
          { start: 195, duration: 15, text: "Keeping the KV cache in higher precision makes a dramatic difference for JSON tool calls." },
        ],
      };
    }
    if (sub === "sponsorblock" && method === "GET") {
      return {
        video_id: vid,
        cached: true,
        segments: [{ uuid: "sb-1", category: "sponsor", action_type: "skip", start_sec: 95, end_sec: 145 }],
      };
    }
    if (sub === "comments" && method === "GET") {
      return {
        video_id: vid,
        disabled: false,
        requires_api_key: false,
        items: [
          {
            comment_id: "c1",
            author_name: "Alex M.",
            text: "The KV-cache precision comparison saved me hours of debugging.",
            like_count: 142,
            published_at: nowIso(),
            reply_count: 4,
          },
        ],
      };
    }
    if (sub === "ai-brief" && method === "POST") {
      return st.briefs[0];
    }
  }

  if (path === "/api/reel/queue" && method === "GET") return st.queue;
  if (path === "/api/reel/queue" && method === "POST") {
    const p = (body || {}) as { video_id: string; title?: string; channel_title?: string; thumbnail_url?: string; duration_sec?: number };
    const existing = st.queue.find((q) => q.video_id === p.video_id);
    if (existing) return existing;
    const item: ReelQueueItem = {
      id: Date.now(),
      video_id: p.video_id,
      title: p.title || p.video_id,
      channel_title: p.channel_title || "YouTube",
      thumbnail_url: p.thumbnail_url || getDemoPhotoUrl(1),
      duration_sec: p.duration_sec,
      position: st.queue.length,
      added_at: nowIso(),
      position_sec: 0,
      watched: false,
    };
    st.queue.push(item);
    saveSlice("reel", st);
    return item;
  }
  if (path === "/api/reel/queue/reorder" && method === "POST") return st.queue;
  if (path === "/api/reel/queue" && method === "DELETE") {
    st.queue = [];
    saveSlice("reel", st);
    return { cleared: 1 };
  }
  if (path.startsWith("/api/reel/queue/") && method === "DELETE") {
    const vid = decodeURIComponent(path.slice("/api/reel/queue/".length));
    st.queue = st.queue.filter((q) => q.video_id !== vid);
    saveSlice("reel", st);
    return { removed: vid };
  }

  if (path === "/api/reel/playlists" && method === "GET") return st.playlists;
  if (path.startsWith("/api/reel/playlists/") && path.endsWith("/items") && method === "GET") {
    return {
      playlist_id: "PLdemoWatchLater",
      items: st.videos.slice(0, 3).map((v, i) => ({
        playlist_item_id: `pli-${i}`,
        video_id: v.video_id,
        title: v.title,
        channel_id: v.channel_id,
        channel_title: v.channel_title,
        thumbnail_url: v.thumbnail_url,
        published_at: v.published_at,
        duration_sec: v.duration_sec,
        is_short: v.is_short,
        view_count: v.view_count,
        position: i,
        in_queue: v.in_queue,
        watched: v.watched,
      })),
    };
  }
  if (path === "/api/reel/library/liked" && method === "GET") return { items: st.videos.filter((v) => v.rating === "like") };
  if (path === "/api/reel/library/history" && method === "GET") return { items: st.videos.slice(0, 2) };
  if (path === "/api/reel/library/briefs" && method === "GET") return st.briefs;

  return {};
}
