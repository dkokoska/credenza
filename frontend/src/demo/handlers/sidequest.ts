import type {
  SidequestAiOrganizeResponse,
  SidequestEnrichJobStatus,
  SidequestGameIntelResponse,
  SidequestGameSummary,
  SidequestGameVideosResponse,
  SidequestHubOverviewResponse,
  SidequestJournalItem,
  SidequestLibraryGameItem,
  SidequestNewsItem,
  SidequestPinItem,
  SidequestPlayTonightResponse,
  SidequestQuestItem,
  SidequestRecipeItem,
  SidequestShoppingItem,
  SidequestTechItem,
  SidequestVideoFeedResponse,
  SidequestVideoItem,
  SidequestWishlistItem,
  SidequestWorkspaceResponse,
} from "../../apps/sidequest/types";
import { getDemoAtlasMapSvg, getDemoCardSvg } from "../demoMedia";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  saveSlice,
} from "../demoStore";

interface SidequestDemoState {
  library: SidequestLibraryGameItem[];
  wishlist: SidequestWishlistItem[];
  games: SidequestGameSummary[];
  pins: Record<string, SidequestPinItem[]>;
  recipes: Record<string, SidequestRecipeItem[]>;
  tech: Record<string, SidequestTechItem[]>;
  quests: Record<string, SidequestQuestItem[]>;
  journal: Record<string, SidequestJournalItem[]>;
  shopping: SidequestShoppingItem[];
  watchLaterKeys: string[];
}

function buildInitialSidequestState(): SidequestDemoState {
  const now = nowIso();
  const mapImg = getDemoAtlasMapSvg();

  const game1: SidequestGameSummary = {
    id: "starfall",
    name: "Chronicles of Starfall",
    world_name: "Aethelgard & Frostspire",
    genre: "Open-World Action RPG",
    accent: "amber",
    map_mode: "custom_image",
    map_image_url: mapImg,
    regions: ["Frostspire Peaks", "Heartland Basin", "Starfall Harbor", "Ashen Citadel"],
    stages: [
      { step: 1, title: "Outpost & Copper Forge", summary: "Establish harbor outpost and smelt iron tools.", focus_categories: ["Ore Vein", "Fast Travel"] },
      { step: 2, title: "Highland Relics", summary: "Clear Frostspire shrines and unlock glider mastery.", focus_categories: ["Shrine", "Boss"] },
    ],
    base_x: 340,
    base_y: 660,
    base_label: "Starfall Harbor Camp",
    active_stage: 1,
    pin_count: 5,
    found_count: 2,
    recipe_count: 3,
    tech_total: 4,
    tech_unlocked: 2,
    quest_total: 3,
    quest_done: 1,
    has_compendium: true,
    capabilities: { interactive_map: true, crafting: true, tech_tree: true, quests: true },
    header_image_url: getDemoCardSvg("Chronicles of Starfall", "COMPANION ATLAS", "#f59e0b"),
    updated_at: now,
  };

  const library: SidequestLibraryGameItem[] = [
    {
      id: 1,
      steam_appid: 1245620,
      title: "Elden Ring",
      platform: "Steam",
      playtime_forever_min: 4860,
      playtime_hours: 81.0,
      playtime_2weeks_min: 0,
      last_played_at: "2026-09-12",
      installed: false,
      install_path: "",
      engine: "Other",
      ue_pak_count: 0,
      disk_size_bytes: 0,
      disk_size_gb: 64.2,
      header_image_url: getDemoCardSvg("Elden Ring", "81 HRS · COMPLETED", "#fbbf24"),
      cover_image_url: getDemoCardSvg("Elden Ring", "COMPLETED", "#fbbf24"),
      genres: ["Action RPG", "Open World"],
      tags: ["Souls-like", "Exploration"],
      collections: ["All-Time Favorites"],
      release_date: "2022-02-25",
      review_summary: "Very Positive",
      review_pct: 93,
      short_description: "Vast dark fantasy realm with interconnected dungeons.",
      developers: ["FromSoftware"],
      game_modes: ["Single-player", "Online Co-op"],
      steam_deck_compat: "verified",
      achievements_unlocked: 36,
      achievements_total: 42,
      achievements_pct: 85.7,
      igdb_id: 119133,
      critic_score: 96,
      franchise: "Elden Ring",
      ttb_hastily_hr: 58,
      ttb_normally_hr: 101,
      ttb_completely_hr: 135,
      igdb_enriched_at: now,
      status: "completed",
      priority: 1,
      user_rating: 10,
      notes: "Shadow expansion cleared.",
      hidden: false,
      companion_game_id: "",
      enriched_at: now,
      created_at: now,
      updated_at: now,
    },
    {
      id: 2,
      steam_appid: 1086940,
      title: "Baldur's Gate 3",
      platform: "Steam",
      playtime_forever_min: 7200,
      playtime_hours: 120.0,
      playtime_2weeks_min: 0,
      last_played_at: "2026-10-04",
      installed: true,
      install_path: "C:/Steam/BG3",
      engine: "Other",
      ue_pak_count: 0,
      disk_size_bytes: 0,
      disk_size_gb: 138.0,
      header_image_url: getDemoCardSvg("Baldur's Gate 3", "120 HRS · COMPLETED", "#a78bfa"),
      cover_image_url: getDemoCardSvg("Baldur's Gate 3", "COMPLETED", "#a78bfa"),
      genres: ["RPG", "Tactics"],
      tags: ["CRPG", "Turn-Based"],
      collections: ["All-Time Favorites"],
      release_date: "2023-08-03",
      review_summary: "Overwhelmingly Positive",
      review_pct: 96,
      short_description: "Party-based tactical RPG set in the Forgotten Realms.",
      developers: ["Larian Studios"],
      game_modes: ["Single-player", "Co-op"],
      steam_deck_compat: "verified",
      achievements_unlocked: 44,
      achievements_total: 54,
      achievements_pct: 81.5,
      igdb_id: 119171,
      critic_score: 96,
      franchise: "Baldur's Gate",
      ttb_hastily_hr: 75,
      ttb_normally_hr: 112,
      ttb_completely_hr: 165,
      igdb_enriched_at: now,
      status: "completed",
      priority: 1,
      user_rating: 10,
      notes: "",
      hidden: false,
      companion_game_id: "",
      enriched_at: now,
      created_at: now,
      updated_at: now,
    },
    {
      id: 3,
      steam_appid: 990001,
      title: "Chronicles of Starfall",
      platform: "Steam",
      playtime_forever_min: 1440,
      playtime_hours: 24.0,
      playtime_2weeks_min: 420,
      last_played_at: now,
      installed: true,
      install_path: "C:/Steam/Starfall",
      engine: "Unreal Engine",
      ue_pak_count: 4,
      disk_size_bytes: 0,
      disk_size_gb: 48.5,
      header_image_url: getDemoCardSvg("Chronicles of Starfall", "24 HRS · PLAYING", "#38bdf8"),
      cover_image_url: getDemoCardSvg("Chronicles of Starfall", "ATLAS READY", "#38bdf8"),
      genres: ["Action RPG", "Survival Crafting"],
      tags: ["Interactive Atlas", "Open World"],
      collections: ["Currently Playing"],
      release_date: "2026-04-15",
      review_summary: "Very Positive",
      review_pct: 91,
      short_description: "Demo flagship open-world adventure with full Sidequest Atlas pins & crafting trees.",
      developers: ["Starfall Collective"],
      game_modes: ["Single-player"],
      steam_deck_compat: "verified",
      achievements_unlocked: 18,
      achievements_total: 35,
      achievements_pct: 51.4,
      igdb_id: 990001,
      critic_score: 91,
      franchise: "Starfall",
      ttb_hastily_hr: 28,
      ttb_normally_hr: 45,
      ttb_completely_hr: 72,
      igdb_enriched_at: now,
      status: "playing",
      priority: 1,
      user_rating: 9,
      notes: "Working through Frostspire Peaks shrines.",
      hidden: false,
      companion_game_id: "starfall",
      enriched_at: now,
      created_at: now,
      updated_at: now,
    },
    {
      id: 4,
      steam_appid: 1145350,
      title: "Hades II",
      platform: "Steam",
      playtime_forever_min: 390,
      playtime_hours: 6.5,
      playtime_2weeks_min: 180,
      last_played_at: now,
      installed: true,
      install_path: "C:/Steam/HadesII",
      engine: "Other",
      ue_pak_count: 0,
      disk_size_bytes: 0,
      disk_size_gb: 11.4,
      header_image_url: getDemoCardSvg("Hades II", "NEXT UP · 6.5 HRS", "#34d399"),
      cover_image_url: getDemoCardSvg("Hades II", "NEXT UP", "#34d399"),
      genres: ["Roguelite", "Action"],
      tags: ["Fast Session", "Steam Deck Verified"],
      collections: ["Steam Deck Evening Picks"],
      release_date: "2025-09-25",
      review_summary: "Overwhelmingly Positive",
      review_pct: 95,
      short_description: "Tight isometric action runs perfect for 45-minute evenings.",
      developers: ["Supergiant Games"],
      game_modes: ["Single-player"],
      steam_deck_compat: "verified",
      achievements_unlocked: 12,
      achievements_total: 40,
      achievements_pct: 30,
      igdb_id: 228530,
      critic_score: 94,
      franchise: "Hades",
      ttb_hastily_hr: 18,
      ttb_normally_hr: 32,
      ttb_completely_hr: 80,
      igdb_enriched_at: now,
      status: "next_up",
      priority: 2,
      user_rating: null,
      notes: "",
      hidden: false,
      companion_game_id: "",
      enriched_at: now,
      created_at: now,
      updated_at: now,
    },
  ];

  const wishlist: SidequestWishlistItem[] = [
    { steam_appid: 1030300, title: "Hollow Knight: Silksong", priority: 1, date_added: "2026-01-10", release_date: "TBD", is_coming_soon: true, price_formatted: "$19.99", discount_pct: 0, review_summary: "Anticipated", review_pct: null, genres: ["Metroidvania"], tags: ["Indie", "Action"], header_image_url: getDemoCardSvg("Silksong", "WISHLIST", "#fb7185"), notes: "Day-one buy", updated_at: now },
    { steam_appid: 1623730, title: "Slay the Spire 2", priority: 2, date_added: "2026-04-02", release_date: "2026", is_coming_soon: false, price_formatted: "$18.74", discount_pct: 25, review_summary: "Overwhelmingly Positive", review_pct: 95, genres: ["Deckbuilder"], tags: ["Tactics", "Roguelite"], header_image_url: getDemoCardSvg("Slay the Spire 2", "25% OFF", "#38bdf8"), notes: "On sale", updated_at: now },
  ];

  const pins: SidequestPinItem[] = [
    { id: "pin-1", game_id: "starfall", title: "Starfall Harbor Beacon", group_name: "Navigation", category: "Fast Travel", region: "Starfall Harbor", x: 320, y: 680, description: "Primary coastal camp & shipwright dock.", difficulty: "Safe", notes: "Main base", found: true, is_custom: false, color: "#38bdf8", created_at: now },
    { id: "pin-2", game_id: "starfall", title: "Glacial Iron Seam", group_name: "Resources", category: "Ore Vein", region: "Frostspire Peaks", x: 420, y: 260, description: "Rich high-purity iron cluster along ridge trail.", difficulty: "Moderate", notes: "Bring warm cloak", found: false, is_custom: false, color: "#f59e0b", created_at: now },
    { id: "pin-3", game_id: "starfall", title: "Windward Shrine of Ash", group_name: "Progression", category: "Shrine", region: "Frostspire Peaks", x: 580, y: 220, description: "Grants upgraded glider updraft stamina.", difficulty: "Challenging", notes: "", found: true, is_custom: false, color: "#a78bfa", created_at: now },
    { id: "pin-4", game_id: "starfall", title: "Heartland Ruins Vault", group_name: "Loot", category: "Treasure", region: "Heartland Basin", x: 610, y: 520, description: "Guarded relic chest containing Sunfire Core.", difficulty: "Moderate", notes: "", found: false, is_custom: false, color: "#34d399", created_at: now },
    { id: "pin-5", game_id: "starfall", title: "Warden of the Citadel", group_name: "Encounters", category: "Boss", region: "Ashen Citadel", x: 740, y: 740, description: "Stage 2 Act Boss — weak to frost oil.", difficulty: "Hard", notes: "", found: false, is_custom: false, color: "#fb7185", created_at: now },
  ];

  const recipes: SidequestRecipeItem[] = [
    { id: "rec-1", game_id: "starfall", name: "Tempered Starfall Blade", category: "Weapons", station: "Runic Anvil", skill_req: "Smithing Lv 3", output_qty: 1, craft_time_sec: 45, ingredients: [{ item_name: "Steel Ingot", qty: 4 }, { item_name: "Sunfire Core", qty: 1 }, { item_name: "Hardwood Plank", qty: 2 }], gather_sources: ["Glacial Iron Seam", "Heartland Ruins Vault"], notes: "Ideal weapon for Citadel Warden", stats: { Damage: 64, Weight: 3.2 } },
    { id: "rec-2", game_id: "starfall", name: "Steel Ingot", category: "Materials", station: "Stone Bloomery", skill_req: "Smelting Lv 2", output_qty: 2, craft_time_sec: 20, ingredients: [{ item_name: "Iron Ore", qty: 3 }, { item_name: "Charcoal", qty: 2 }], gather_sources: ["Glacial Iron Seam"], notes: "", stats: {} },
    { id: "rec-3", game_id: "starfall", name: "Frostward Cloak", category: "Armor", station: "Loom", skill_req: "Tailoring Lv 2", output_qty: 1, craft_time_sec: 30, ingredients: [{ item_name: "Pelt", qty: 5 }, { item_name: "Linen Thread", qty: 4 }], gather_sources: ["Frostspire Peaks"], notes: "Prevents cold stamina drain", stats: { FrostResist: "+35" } },
  ];

  const tech: SidequestTechItem[] = [
    { id: "t1", game_id: "starfall", name: "Stone Bloomery", tier: "Tier 1", category: "Crafting", prereq: "None", materials_required: true, material_summary: "20 Stone, 6 Timber", description: "Smelt iron & bronze bars.", unlocked: true },
    { id: "t2", game_id: "starfall", name: "Runic Anvil", tier: "Tier 2", category: "Smithing", prereq: "Stone Bloomery", materials_required: true, material_summary: "8 Steel Ingot", description: "Unlocks tempered weapons.", unlocked: true },
    { id: "t3", game_id: "starfall", name: "Gale Glider Harness", tier: "Tier 2", category: "Traversal", prereq: "Windward Shrine", materials_required: true, material_summary: "4 Silk, 2 Iron", description: "Extend mountain ridge flight.", unlocked: false },
  ];

  const quests: SidequestQuestItem[] = [
    { id: "q1", game_id: "starfall", title: "Lighting the Harbor Beacon", quest_type: "Main Story", act_or_group: "Act I", region: "Starfall Harbor", giver: "Harbormaster Orin", prereq: "", rewards: "Harbor Camp Unlock", status: "completed", steps: [{ text: "Clear drift timber from west pier", done: true }, { text: "Ignite coastal brazier", done: true }], notes: "", sort_order: 1 },
    { id: "q2", game_id: "starfall", title: "Steel Across Frostspire", quest_type: "Main Story", act_or_group: "Act II", region: "Frostspire Peaks", giver: "Forgekeeper Veyra", prereq: "Lighting the Harbor Beacon", rewards: "Citadel Gate Key", status: "active", steps: [{ text: "Gather Glacial Iron north of camp", done: true }, { text: "Retrieve Sunfire Core from Heartland Vault", done: false }, { text: "Forge Tempered Starfall Blade", done: false }], notes: "", sort_order: 2 },
  ];

  return {
    library,
    wishlist,
    games: [game1],
    pins: { starfall: pins },
    recipes: { starfall: recipes },
    tech: { starfall: tech },
    quests: { starfall: quests },
    journal: { starfall: [{ id: 1, game_id: "starfall", title: "Frostspire Ridge Shortcut", body: "Glide south from Windward Shrine directly toward Heartland Vault.", tags: ["route", "exploration"], created_at: now }] },
    shopping: [{ id: 1, game_id: "starfall", recipe_id: "rec-1", item_name: "Tempered Starfall Blade", quantity: 1, completed: false, created_at: now }],
    watchLaterKeys: ["vid-1"],
  };
}

function getSqState(): SidequestDemoState {
  return loadSlice("sidequest", buildInitialSidequestState);
}

function saveSqState(st: SidequestDemoState): void {
  saveSlice("sidequest", st);
}

function buildWorkspace(st: SidequestDemoState, gameId?: string | null): SidequestWorkspaceResponse {
  const game = (gameId ? st.games.find((g) => g.id === gameId) : null) ?? st.games[0];
  return {
    game,
    games: st.games,
    pins: st.pins[game.id] || [],
    recipes: st.recipes[game.id] || [],
    tech_nodes: st.tech[game.id] || [],
    quests: st.quests[game.id] || [],
    journal: st.journal[game.id] || [],
    shopping_list: st.shopping,
  };
}

export function handleSidequestDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (path !== "/api/sidequest" && !path.startsWith("/api/sidequest/")) return undefined;

  const st = getSqState();

  if (path === "/api/sidequest" && method === "GET") {
    return buildWorkspace(st, query.get("game_id"));
  }

  if (path === "/api/sidequest/hub/overview") {
    return {
      owned_count: st.library.length,
      installed_count: st.library.filter((g) => g.installed).length,
      playing_count: st.library.filter((g) => g.status === "playing").length,
      next_up_count: st.library.filter((g) => g.status === "next_up").length,
      unplayed_count: st.library.filter((g) => g.playtime_forever_min === 0).length,
      completed_count: st.library.filter((g) => g.status === "completed").length,
      shelved_count: st.library.filter((g) => g.status === "shelved").length,
      companion_count: st.games.length,
      total_hours: Math.round(st.library.reduce((s, g) => s + g.playtime_hours, 0)),
      wishlist_count: st.wishlist.length,
      wishlist_on_sale_count: st.wishlist.filter((w) => w.discount_pct > 0).length,
      now_playing: st.library.filter((g) => g.status === "playing" || g.status === "next_up"),
      companion_games: st.games,
      collections: ["All-Time Favorites", "Currently Playing", "Steam Deck Evening Picks"],
      genres: ["Action RPG", "Open World", "Tactics", "Roguelite"],
      franchises: ["Elden Ring", "Baldur's Gate", "Starfall", "Hades"],
      settings: { has_steam_api_key: false, steam_id: "76561198000000000", extra_steam_paths: "", last_library_sync_at: nowIso(), last_wishlist_sync_at: nowIso() },
    } as SidequestHubOverviewResponse;
  }

  if (path === "/api/sidequest/hub/news") {
    const items: SidequestNewsItem[] = [
      {
        gid: "news-1",
        title: "Chronicles of Starfall — Frostspire Relics Content Update",
        url: "https://store.steampowered.com",
        feedlabel: "Steam Announcements (Demo)",
        date_iso: nowIso(),
        excerpt: "Added interactive waypoint snapping and 2 new Frostspire shrines.",
        library_id: 3,
        steam_appid: 990001,
        game_title: "Chronicles of Starfall",
        header_image_url: st.library[2]?.header_image_url,
        companion_game_id: "starfall",
      },
      {
        gid: "news-2",
        title: "Hades II — Unseen Update Balance & Keepsake Tweaks",
        url: "https://store.steampowered.com",
        feedlabel: "Patch Notes (Demo)",
        date_iso: nowIso(),
        excerpt: "Weapon aspect tuning and Arcana card smoothing for faster surface runs.",
        library_id: 4,
        steam_appid: 1145350,
        game_title: "Hades II",
        header_image_url: st.library[3]?.header_image_url,
        companion_game_id: "",
      },
    ];
    return { items };
  }

  if (path === "/api/sidequest/library/enrich-job" || path === "/api/sidequest/library/enrich-job/start" || path === "/api/sidequest/library/enrich-job/stop") {
    return {
      running: false,
      phase: "idle",
      stop_requested: false,
      last_message: "All 4 demo library titles enriched.",
      error: "",
      started_at: nowIso(),
      finished_at: nowIso(),
      steam_done: st.library.length,
      steam_total: st.library.length,
      igdb_done: st.library.length,
      igdb_total: st.library.length,
      ach_done: st.library.length,
      ach_total: st.library.length,
    } as SidequestEnrichJobStatus;
  }

  if (path === "/api/sidequest/library") {
    return {
      games: st.library,
      collections: ["All-Time Favorites", "Currently Playing", "Steam Deck Evening Picks"],
      genres: ["Action RPG", "Open World", "Tactics", "Roguelite"],
      franchises: ["Elden Ring", "Baldur's Gate", "Starfall", "Hades"],
      settings: { has_steam_api_key: false, steam_id: "76561198000000000", extra_steam_paths: "", last_library_sync_at: nowIso(), last_wishlist_sync_at: nowIso() },
    };
  }

  const libMatch = path.match(/^\/api\/sidequest\/library\/(\d+)(?:\/(intel|videos))?$/);
  if (libMatch) {
    const lid = Number(libMatch[1]);
    const sub = libMatch[2];
    const item = st.library.find((g) => g.id === lid) ?? st.library[0];
    if (!sub && method === "PATCH") {
      Object.assign(item, body as Partial<SidequestLibraryGameItem>, { updated_at: nowIso() });
      saveSqState(st);
      return item;
    }
    if (sub === "intel") {
      return {
        library_item: item,
        current_players: 48_200,
        news: [{ gid: "n1", title: `${item.title} Performance & Patch Notes`, url: "https://store.steampowered.com", feedlabel: "Steam News (Demo)", date_iso: nowIso(), excerpt: "Stability improvements and controller glyph polish." }],
        achievements: { unlocked: item.achievements_unlocked ?? 12, total: item.achievements_total ?? 40, pct: item.achievements_pct ?? 30, rarest_unlocked: [{ apiname: "ach1", name: "Starfall Pioneer", description: "Clear the Frostspire Shrine", unlock_time: nowIso(), global_pct: 8.4 }] },
        pcgw: { wiki_url: "https://www.pcgamingwiki.com", engines: [item.engine], developers: item.developers },
        links: { hltb_search_url: `https://howlongtobeat.com/?q=${encodeURIComponent(item.title)}` },
      } as SidequestGameIntelResponse;
    }
    if (sub === "videos") {
      return { title: item.title, steam_appid: item.steam_appid, twitch_configured: false, trailers: [], youtube: [], twitch: [], saved: [] };
    }
    return item;
  }

  if (path === "/api/sidequest/ai/tonight" || path === "/api/sidequest/library/play-tonight") {
    return {
      mood_summary: "Curated 90-minute evening picks from installed demo titles.",
      model_used: "credenza-demo",
      picks: [
        { library_id: 3, steam_appid: 990001, title: "Chronicles of Starfall", installed: true, playtime_hours: 24, status: "playing", companion_game_id: "starfall", header_image_url: st.library[2].header_image_url, reason: "Active Act II shrine quest with full Interactive Atlas.", session_fit: "60–90 min" },
        { library_id: 4, steam_appid: 1145350, title: "Hades II", installed: true, playtime_hours: 6.5, status: "next_up", companion_game_id: "", header_image_url: st.library[3].header_image_url, reason: "Crisp 35-min run pacing.", session_fit: "30–45 min" },
      ],
    } as SidequestPlayTonightResponse;
  }

  if (path === "/api/sidequest/ai/organize") {
    return {
      summary: "Grouped your installed games into short-session and deep-campaign shelves (Demo).",
      model_used: "credenza-demo",
      shelves: [
        { name: "Evening 45-Min Runs", description: "Fast loop games for weeknights", game_ids: [4], titles: ["Hades II"] },
        { name: "Atlas Campaigns", description: "Story & crafting worlds", game_ids: [3], titles: ["Chronicles of Starfall"] },
      ],
      status_suggestions: [],
    } as SidequestAiOrganizeResponse;
  }

  if (path === "/api/sidequest/steam-games") {
    return { libraries_checked: ["C:/Program Files (x86)/Steam (Demo)"], games: [] };
  }

  if (path === "/api/sidequest/wishlist") {
    return { items: st.wishlist, settings: { has_steam_api_key: false, steam_id: "demo", extra_steam_paths: "", last_library_sync_at: nowIso(), last_wishlist_sync_at: nowIso() } };
  }

  const demoVideoItems: SidequestVideoItem[] = [
    { video_key: "vid-1", source: "youtube", title: "Chronicles of Starfall — Frostspire Shrine Route & Boss Tips", channel_name: "Atlas Guides (Demo)", thumbnail_url: getDemoCardSvg("Starfall Guide", "YOUTUBE", "#ef4444"), watch_url: "https://youtube.com", embed_kind: "youtube", embed_target: "", fallback_mp4_url: "", published_at: nowIso(), duration_sec: 540, matched_game_title: "Chronicles of Starfall", matched_library_id: 3, matched_companion_game_id: "starfall", matched_status: "playing", in_watch_later: st.watchLaterKeys.includes("vid-1") },
  ];

  if (path === "/api/sidequest/videos/feed") {
    return { tab: query.get("tab") || "all", twitch_configured: false, channels: [], watch_later_count: st.watchLaterKeys.length, counts: { youtube: 1, trailers: 0, twitch: 0, watch_later: st.watchLaterKeys.length }, items: demoVideoItems } as SidequestVideoFeedResponse;
  }
  if (path === "/api/sidequest/videos/channels") return { channels: [] };
  if (path === "/api/sidequest/videos/watch-later") {
    if (method === "POST") {
      const p = body as Partial<SidequestVideoItem>;
      if (p.video_key && !st.watchLaterKeys.includes(p.video_key)) {
        st.watchLaterKeys.push(p.video_key);
        saveSqState(st);
      }
      return p;
    }
    return { items: demoVideoItems.filter((v) => st.watchLaterKeys.includes(v.video_key)) };
  }
  const wlDelMatch = path.match(/^\/api\/sidequest\/videos\/watch-later\/([^/]+)$/);
  if (wlDelMatch && method === "DELETE") {
    const key = decodeURIComponent(wlDelMatch[1]);
    st.watchLaterKeys = st.watchLaterKeys.filter((k) => k !== key);
    saveSqState(st);
    return { deleted: true, video_key: key };
  }
  if (path === "/api/sidequest/videos/game") {
    return {
      title: query.get("title") || "Chronicles of Starfall",
      steam_appid: query.get("steam_appid") ? Number(query.get("steam_appid")) : null,
      twitch_configured: false,
      trailers: [],
      youtube: demoVideoItems,
      twitch: [],
      saved: demoVideoItems.filter((v) => st.watchLaterKeys.includes(v.video_key)),
    } as SidequestGameVideosResponse;
  }

  // Top-level mutation endpoints used by sidequestApi
  const topPinMatch = path.match(/^\/api\/sidequest\/pins\/([^/]+)$/);
  if (topPinMatch) {
    const pid = decodeURIComponent(topPinMatch[1]);
    for (const gid of Object.keys(st.pins)) {
      const list = st.pins[gid] || [];
      const found = list.find((x) => x.id === pid);
      if (found) {
        if (method === "DELETE") {
          st.pins[gid] = list.filter((x) => x.id !== pid);
          saveSqState(st);
          return { deleted: true };
        }
        if (method === "PATCH") {
          Object.assign(found, body as Partial<SidequestPinItem>);
          const g = st.games.find((gm) => gm.id === gid);
          if (g) g.found_count = list.filter((x) => x.found).length;
          saveSqState(st);
          return found;
        }
      }
    }
  }
  const topTechMatch = path.match(/^\/api\/sidequest\/tech\/([^/]+)$/);
  if (topTechMatch && method === "PATCH") {
    const tid = decodeURIComponent(topTechMatch[1]);
    for (const gid of Object.keys(st.tech)) {
      const t = (st.tech[gid] || []).find((x) => x.id === tid);
      if (t) {
        Object.assign(t, body as Partial<SidequestTechItem>);
        saveSqState(st);
        return t;
      }
    }
  }
  const topQuestMatch = path.match(/^\/api\/sidequest\/quests\/([^/]+)$/);
  if (topQuestMatch && method === "PATCH") {
    const qid = decodeURIComponent(topQuestMatch[1]);
    for (const gid of Object.keys(st.quests)) {
      const q = (st.quests[gid] || []).find((x) => x.id === qid);
      if (q) {
        Object.assign(q, body as Partial<SidequestQuestItem>);
        saveSqState(st);
        return q;
      }
    }
  }
  const topJournalDel = path.match(/^\/api\/sidequest\/journal\/(\d+)$/);
  if (topJournalDel && method === "DELETE") {
    const jid = Number(topJournalDel[1]);
    for (const gid of Object.keys(st.journal)) {
      st.journal[gid] = (st.journal[gid] || []).filter((x) => x.id !== jid);
    }
    saveSqState(st);
    return { deleted: true };
  }
  const topShopMatch = path.match(/^\/api\/sidequest\/shopping-list\/(\d+)$/);
  if (topShopMatch) {
    const sid = Number(topShopMatch[1]);
    if (method === "DELETE") {
      st.shopping = st.shopping.filter((x) => x.id !== sid);
      saveSqState(st);
      return { deleted: true };
    }
    const found = st.shopping.find((x) => x.id === sid);
    if (found && method === "PATCH") {
      Object.assign(found, body as Partial<SidequestShoppingItem>);
      saveSqState(st);
      return found;
    }
  }

  if (path === "/api/sidequest/games") {
    if (method === "POST") {
      const p = body as { name?: string; world_name?: string; genre?: string; map_image_url?: string };
      const gid = `game-${Date.now()}`;
      const newGame: SidequestGameSummary = {
        id: gid,
        name: p.name || "New Companion Game",
        world_name: p.world_name || "Custom Realm",
        genre: p.genre || "Open World RPG",
        accent: "amber",
        map_mode: "custom_image",
        map_image_url: p.map_image_url || getDemoAtlasMapSvg(),
        regions: ["Region 1"],
        stages: [],
        base_x: 500,
        base_y: 500,
        base_label: "Home Camp",
        active_stage: 1,
        pin_count: 0,
        found_count: 0,
        recipe_count: 0,
        tech_total: 0,
        tech_unlocked: 0,
        quest_total: 0,
        quest_done: 0,
        has_compendium: false,
        capabilities: { interactive_map: true, crafting: true, tech_tree: true, quests: true },
        updated_at: nowIso(),
      };
      st.games.push(newGame);
      st.pins[gid] = [];
      st.recipes[gid] = [];
      st.tech[gid] = [];
      st.quests[gid] = [];
      st.journal[gid] = [];
      saveSqState(st);
      return buildWorkspace(st, gid);
    }
    return { games: st.games };
  }

  const gameMatch = path.match(/^\/api\/sidequest\/games\/([^/]+)(\/.*)?$/);
  if (gameMatch) {
    const gid = decodeURIComponent(gameMatch[1]);
    const tail = gameMatch[2] || "";
    const game = st.games.find((g) => g.id === gid) ?? st.games[0];
    const gPins = st.pins[game.id] || [];
    const gRecipes = st.recipes[game.id] || [];
    const gTech = st.tech[game.id] || [];
    const gQuests = st.quests[game.id] || [];
    const gJournal = st.journal[game.id] || [];

    if (!tail || tail === "/workspace") {
      return buildWorkspace(st, game.id);
    }

    const pinMatch = tail.match(/^\/pins(?:\/([^/]+))?$/);
    if (pinMatch) {
      if (method === "POST" && !pinMatch[1]) {
        const p = body as Partial<SidequestPinItem>;
        const pin: SidequestPinItem = { id: `pin-${Date.now()}`, game_id: game.id, title: p.title || "Custom Pin", group_name: p.group_name || "Custom", category: p.category || "Marker", region: p.region || game.regions[0], x: p.x ?? 500, y: p.y ?? 500, description: p.description || "", difficulty: p.difficulty || "Safe", notes: p.notes || "", found: Boolean(p.found), is_custom: true, color: p.color || "#38bdf8", created_at: nowIso() };
        gPins.push(pin);
        game.pin_count = gPins.length;
        saveSqState(st);
        return pin;
      }
      const pid = pinMatch[1];
      if (pid && method === "PATCH") {
        const found = gPins.find((x) => x.id === pid);
        if (found) {
          Object.assign(found, body as Partial<SidequestPinItem>);
          game.found_count = gPins.filter((x) => x.found).length;
          saveSqState(st);
          return found;
        }
      }
      if (pid && method === "DELETE") {
        st.pins[game.id] = gPins.filter((x) => x.id !== pid);
        saveSqState(st);
        return { deleted: true };
      }
    }

    if (tail === "/craft-calc" && method === "POST") {
      const p = body as { recipe_id: string; quantity?: number };
      const r = gRecipes.find((x) => x.id === p.recipe_id) ?? gRecipes[0];
      const qty = Math.max(1, p.quantity || 1);
      return {
        recipe: r,
        quantity: qty,
        total_time_sec: r.craft_time_sec * qty,
        stations_needed: [r.station],
        raw_materials: r.ingredients.map((ing) => ({ item_name: ing.item_name, total_needed: ing.qty * qty, owned: 0, remaining: ing.qty * qty, gather_sources: r.gather_sources })),
        steps: [{ recipe_id: r.id, item_name: r.name, station: r.station, skill_req: r.skill_req, depth: 0, needed_qty: qty, owned: 0, net_needed: qty, batches: qty, produced_qty: qty, leftover_qty: 0, step_time_sec: r.craft_time_sec * qty }],
      };
    }

    const qMatch = tail.match(/^\/quests\/([^/]+)$/);
    if (qMatch && method === "PATCH") {
      const q = gQuests.find((x) => x.id === qMatch[1]);
      if (q) {
        Object.assign(q, body as Partial<SidequestQuestItem>);
        saveSqState(st);
        return q;
      }
    }

    const tMatch = tail.match(/^\/tech\/([^/]+)$/);
    if (tMatch && method === "PATCH") {
      const t = gTech.find((x) => x.id === tMatch[1]);
      if (t) {
        Object.assign(t, body as Partial<SidequestTechItem>);
        saveSqState(st);
        return t;
      }
    }

    if (tail === "/inventory") return { game_id: game.id, by_name: { "Iron Ore": 8, Charcoal: 5 }, count: 2, updated_at: nowIso() };
    if (tail === "/resource-finder") return { base_x: game.base_x, base_y: game.base_y, radius: 60, groups: [] };
    if (tail === "/saves/discover") return { game_id: game.id, supported: false, save_root: "", worlds: [] };
    if (tail === "/search") {
      const q = (query.get("q") || "").toLowerCase();
      const hits = [
        ...gPins.filter((p) => !q || p.title.toLowerCase().includes(q)).map((p) => ({ kind: "pin", id: p.id, title: p.title, subtitle: p.region, category: p.category })),
        ...gRecipes.filter((r) => !q || r.name.toLowerCase().includes(q)).map((r) => ({ kind: "recipe", id: r.id, title: r.name, subtitle: r.station, category: r.category })),
      ];
      return { query: q, hits };
    }
    if (tail === "/journal" && method === "POST") {
      const p = body as { title?: string; body?: string; tags?: string[] };
      const j: SidequestJournalItem = { id: nextNumericId(gJournal, 1), game_id: game.id, title: p.title || "Note", body: p.body || "", tags: p.tags || [], created_at: nowIso() };
      gJournal.unshift(j);
      st.journal[game.id] = gJournal;
      saveSqState(st);
      return j;
    }
    if (tail === "/shopping-list" || tail === "/shopping") {
      if (method === "POST") {
        const p = body as { recipe_id?: string; item_name: string; quantity?: number };
        const it = { id: nextNumericId(st.shopping, 1), game_id: game.id, recipe_id: p.recipe_id || "", item_name: p.item_name, quantity: p.quantity || 1, completed: false, created_at: nowIso() };
        st.shopping.push(it);
        saveSqState(st);
        return it;
      }
      return st.shopping;
    }
    if (tail === "/shopping-bom" || tail === "/shopping/bom") {
      return { open_items_count: st.shopping.length, total_time_sec: 45, stations_needed: ["Runic Anvil"], raw_materials: [{ item_name: "Steel Ingot", total_needed: 4, gather_sources: ["Glacial Iron Seam"] }], map_categories: ["Ore Vein"] };
    }
    if (tail === "/ask" && method === "POST") {
      return { answer: `**Loremaster (Demo):** Head north from Starfall Harbor toward Frostspire Peaks; look for Glacial Iron near the ridge bend.`, hints: ["Check Windward Shrine for a quick glide south."], related_pins: ["pin-2"], related_recipes: ["rec-1"], spoiler_free: true, model_used: "credenza-demo", generated_at: nowIso() };
    }
    if (tail === "/live-position") return { game_id: game.id, supported: false, active: false };
    if (tail === "/compendium") return { game_id: game.id, game_name: game.name, pals: [], breeding_specials: [], habitats: {}, item_sources: {}, pal_captures: {}, saved_inventory: {}, entries: [] };
  }

  return { ok: true };
}
