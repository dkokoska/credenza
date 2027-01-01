import React from "react";
import {
  Activity,
  BookOpen,
  Bookmark,
  Bot,
  Briefcase,
  Calendar,
  Camera,
  ChefHat,
  Compass,
  Crosshair,
  Eye,
  Film,
  Flag,
  Flame,
  Gamepad2,
  Gauge,
  GitCompare,
  Globe,
  GraduationCap,
  Grid3X3,
  Hammer,
  HardDrive,
  Home,
  Image as ImageIcon,
  Layers,
  LayoutDashboard,
  LayoutGrid,
  ListChecks,
  ListVideo,
  Map as MapIcon,
  Newspaper,
  Plane,
  PlusCircle,
  Puzzle,
  Radar,
  Receipt,
  Search,
  Settings,
  ShieldAlert,
  ShieldCheck,
  ShoppingCart,
  Sliders,
  Sparkles,
  Target,
  Ticket,
  TrendingUp,
  Trophy,
  Tv,
  Type,
  Users,
  UtensilsCrossed,
  Video,
  Youtube,
} from "lucide-react";
import { OPTIONAL_APP_PLUGINS } from "./plugins";
import type { AppCategory, AppId, AppManifest } from "./types";

export const APP_CATEGORIES: ReadonlyArray<{
  id: AppCategory;
  label: string;
  dotCls: string;
}> = [
  { id: "command", label: "Command & Markets", dotCls: "bg-cyan-400" },
  { id: "home", label: "Home & Vaults", dotCls: "bg-amber-400" },
  { id: "play", label: "Play & Travel", dotCls: "bg-violet-400" },
];

const StocksApp = React.lazy(() =>
  import("../apps/stocks/StocksApp").then((m) => ({ default: m.StocksApp }))
);
const BaseballApp = React.lazy(() =>
  import("../apps/baseball/BaseballApp").then((m) => ({ default: m.BaseballApp }))
);
const ChefApp = React.lazy(() =>
  import("../apps/chef/ChefApp").then((m) => ({ default: m.ChefApp }))
);
const SitRoomApp = React.lazy(() =>
  import("../apps/sitroom/SitRoomApp").then((m) => ({ default: m.SitRoomApp }))
);
const WatchRoomApp = React.lazy(() =>
  import("../apps/watchroom/WatchRoomApp").then((m) => ({ default: m.WatchRoomApp }))
);
const ReelApp = React.lazy(() =>
  import("../apps/reel/ReelApp").then((m) => ({ default: m.ReelApp }))
);
const TripDeskApp = React.lazy(() =>
  import("../apps/trips/TripDeskApp").then((m) => ({ default: m.TripDeskApp }))
);
const GamesApp = React.lazy(() =>
  import("../apps/games/GamesApp").then((m) => ({ default: m.GamesApp }))
);
const SidequestApp = React.lazy(() =>
  import("../apps/sidequest/SidequestApp").then((m) => ({ default: m.SidequestApp }))
);
const PhotosApp = React.lazy(() =>
  import("../apps/photos/PhotosApp").then((m) => ({ default: m.PhotosApp }))
);

const STOCK_NAV_ITEMS = [
  { id: "home", label: "Home", hash: "#/home", icon: <Home className="w-4 h-4" />, section: "Own & Plan" },
  { id: "portfolio", label: "Portfolio", hash: "#/portfolio", icon: <Briefcase className="w-4 h-4" /> },
  { id: "prebuy", label: "Antechamber", hash: "#/prebuy", icon: <Bookmark className="w-4 h-4" /> },
  { id: "endgame", label: "Endgame", hash: "#/endgame", icon: <Flag className="w-4 h-4" /> },
  { id: "metis_portfolio", label: "Metis Portfolio", hash: "#/metis-portfolio", icon: <Sparkles className="w-4 h-4" /> },
  { id: "dashboard", label: "Screening Room", hash: "#/screening", icon: <LayoutDashboard className="w-4 h-4" />, section: "Research" },
  { id: "compare", label: "Comparison Tool", hash: "#/compare", icon: <GitCompare className="w-4 h-4" /> },
  { id: "pt_builder", label: "Target Lock", hash: "#/pt-builder", icon: <Target className="w-4 h-4" /> },
  { id: "academy", label: "Alpha Academy", hash: "#/academy", icon: <GraduationCap className="w-4 h-4" /> },
  { id: "markets", label: "Market Pulse", hash: "#/markets", icon: <Gauge className="w-4 h-4" />, section: "Markets & Intel" },
  { id: "heatmap", label: "S&P 500 Heatmap", hash: "#/heatmap", icon: <LayoutGrid className="w-4 h-4" /> },
  { id: "macro", label: "Macro Horizon", hash: "#/macro", icon: <Compass className="w-4 h-4" /> },
  { id: "news", label: "Media Coverage", hash: "#/news", icon: <Newspaper className="w-4 h-4" /> },
  { id: "stocks_agent", label: "Quant Agent", hash: "#/stocks/agent", icon: <Bot className="w-4 h-4" />, section: "Tools" },
  { id: "settings", label: "Scoring Settings", hash: "#/settings", icon: <Settings className="w-4 h-4" /> },
];

const BASEBALL_NAV_ITEMS = [
  { id: "baseball_draft", label: "Draft Board", hash: "#/baseball/draft", icon: <ListChecks className="w-4 h-4" />, section: "Draft Room" },
  { id: "baseball_portfolio", label: "DC Portfolio", hash: "#/baseball/portfolio", icon: <Briefcase className="w-4 h-4" /> },
  { id: "baseball_scratchpad", label: "Scratch Pad", hash: "#/baseball/scratchpad", icon: <Bookmark className="w-4 h-4" /> },
  { id: "baseball_rater", label: "Player Rater", hash: "#/baseball/rater", icon: <Trophy className="w-4 h-4" />, section: "Player Lab" },
  { id: "baseball_radar", label: "Breakout Radar", hash: "#/baseball/radar", icon: <Radar className="w-4 h-4" /> },
  { id: "baseball_depth_charts", label: "Depth Charts", hash: "#/baseball/depth-charts", icon: <Users className="w-4 h-4" /> },
  { id: "baseball_media", label: "News & Video", hash: "#/baseball/media", icon: <Newspaper className="w-4 h-4" />, section: "Intel & Data" },
  { id: "baseball_data_hub", label: "Data & Projections", hash: "#/baseball/projections", icon: <Layers className="w-4 h-4" /> },
];

const CHEF_NAV_ITEMS = [
  { id: "chef_tonight", label: "What's For Dinner?", hash: "#/chef/tonight", icon: <Sparkles className="w-4 h-4" /> },
  { id: "chef_plan", label: "Dinner Hopper", hash: "#/chef/plan", icon: <Calendar className="w-4 h-4" /> },
  { id: "chef_groceries", label: "Groceries & Pantry", hash: "#/chef/groceries", icon: <ShoppingCart className="w-4 h-4" /> },
  { id: "chef_vault", label: "Recipe Vault", hash: "#/chef/vault", icon: <BookOpen className="w-4 h-4" /> },
  { id: "chef_school", label: "Kitchen School", hash: "#/chef/school", icon: <GraduationCap className="w-4 h-4" /> },
  { id: "chef_import", label: "Add / Import", hash: "#/chef/import", icon: <PlusCircle className="w-4 h-4" /> },
  { id: "chef_agent", label: "Chef Agent", hash: "#/chef/agent", icon: <Bot className="w-4 h-4" /> },
];

const SITROOM_NAV_ITEMS = [
  { id: "sitroom_desk", label: "Situation Desk", hash: "#/sitroom/desk", icon: <Flame className="w-4 h-4" /> },
  { id: "sitroom_map", label: "Command Map", hash: "#/sitroom/map", icon: <MapIcon className="w-4 h-4" /> },
  { id: "sitroom_theaters", label: "Active Theaters", hash: "#/sitroom/theaters", icon: <ShieldAlert className="w-4 h-4" /> },
  { id: "sitroom_domestic", label: "Homeland", hash: "#/sitroom/domestic", icon: <ShieldCheck className="w-4 h-4" /> },
  { id: "sitroom_news", label: "Intel Wire", hash: "#/sitroom/news", icon: <Newspaper className="w-4 h-4" /> },
  { id: "sitroom_agent", label: "Whisper", hash: "#/sitroom/agent", icon: <Bot className="w-4 h-4" /> },
];

const WATCHROOM_NAV_ITEMS = [
  { id: "watchroom_discover", label: "Discover", hash: "#/watchroom/discover", icon: <Compass className="w-4 h-4" /> },
  { id: "watchroom_sports", label: "Sports", hash: "#/watchroom/sports", icon: <Trophy className="w-4 h-4" /> },
  { id: "watchroom_queue", label: "Queue & Tonight", hash: "#/watchroom/queue", icon: <Bookmark className="w-4 h-4" /> },
  { id: "watchroom_trailers", label: "Trailers & News", hash: "#/watchroom/trailers", icon: <Film className="w-4 h-4" /> },
  { id: "watchroom_tv", label: "TV Remotes", hash: "#/watchroom/tv", icon: <Tv className="w-4 h-4" /> },
  { id: "watchroom_agent", label: "Watch Agent", hash: "#/watchroom/agent", icon: <Bot className="w-4 h-4" /> },
];

const REEL_NAV_ITEMS = [
  { id: "reel_queue", label: "Queue", hash: "#/reel/queue", icon: <ListVideo className="w-4 h-4" /> },
  { id: "reel_inbox", label: "Inbox", hash: "#/reel/inbox", icon: <Layers className="w-4 h-4" /> },
  { id: "reel_watch", label: "Watch", hash: "#/reel/watch", icon: <Video className="w-4 h-4" /> },
  { id: "reel_search", label: "Search", hash: "#/reel/search", icon: <Search className="w-4 h-4" /> },
  { id: "reel_library", label: "Library", hash: "#/reel/library", icon: <Bookmark className="w-4 h-4" /> },
  { id: "reel_channels", label: "Channels", hash: "#/reel/channels", icon: <Users className="w-4 h-4" /> },
  { id: "reel_agent", label: "Reel Agent", hash: "#/reel/agent", icon: <Bot className="w-4 h-4" /> },
];

const TRIPS_NAV_ITEMS = [
  { id: "trips_discover", label: "Discover", hash: "#/trips/discover", icon: <Compass className="w-4 h-4" /> },
  { id: "trips_itinerary", label: "Itinerary & Map", hash: "#/trips/itinerary", icon: <MapIcon className="w-4 h-4" /> },
  { id: "trips_sports", label: "Sports & Events", hash: "#/trips/sports", icon: <Ticket className="w-4 h-4" /> },
  { id: "trips_logistics", label: "Bookings & Budget", hash: "#/trips/logistics", icon: <Receipt className="w-4 h-4" /> },
  { id: "trips_scrapbook", label: "Scrapbook", hash: "#/trips/scrapbook", icon: <BookOpen className="w-4 h-4" /> },
  { id: "trips_agent", label: "Travel Agent", hash: "#/trips/agent", icon: <Bot className="w-4 h-4" /> },
];

const GAMES_NAV_ITEMS = [
  { id: "games_lobby", label: "Couch Lobby", hash: "#/games/lobby", icon: <Gamepad2 className="w-4 h-4" /> },
  { id: "games_connections", label: "Connections", hash: "#/games/connections", icon: <LayoutGrid className="w-4 h-4" /> },
  { id: "games_crossword", label: "Crosswords", hash: "#/games/crossword", icon: <Puzzle className="w-4 h-4" /> },
  { id: "games_spectrum", label: "Spectrum", hash: "#/games/spectrum", icon: <Compass className="w-4 h-4" /> },
  { id: "games_sudoku", label: "Sudoku", hash: "#/games/sudoku", icon: <Grid3X3 className="w-4 h-4" /> },
  { id: "games_trivia", label: "Trivia Duel", hash: "#/games/trivia", icon: <Users className="w-4 h-4" /> },
  { id: "games_wordhunt", label: "Word Hunt", hash: "#/games/wordhunt", icon: <Search className="w-4 h-4" /> },
  { id: "games_wordle", label: "Wordle", hash: "#/games/wordle", icon: <Type className="w-4 h-4" /> },
  { id: "games_history", label: "Scores & Themes", hash: "#/games/history", icon: <Trophy className="w-4 h-4" /> },
  { id: "games_agent", label: "Game Master", hash: "#/games/agent", icon: <Bot className="w-4 h-4" /> },
];

const SIDEQUEST_NAV_ITEMS = [
  { id: "sidequest_home", label: "Game Hub", hash: "#/sidequest/home", icon: <Home className="w-4 h-4" />, section: "Play & Organize" },
  { id: "sidequest_library", label: "My Library", hash: "#/sidequest/library", icon: <Gamepad2 className="w-4 h-4" /> },
  { id: "sidequest_wishlist", label: "Wishlist & Radar", hash: "#/sidequest/wishlist", icon: <Bookmark className="w-4 h-4" /> },
  { id: "sidequest_taste", label: "Taste Lab", hash: "#/sidequest/taste", icon: <Sliders className="w-4 h-4" /> },
  { id: "sidequest_videos", label: "Video Zone", hash: "#/sidequest/videos", icon: <Video className="w-4 h-4" /> },
  { id: "sidequest_game", label: "Game Workspace", hash: "#/sidequest/game", icon: <Compass className="w-4 h-4" />, section: "Companion & Canon" },
  { id: "sidequest_lists", label: "Curated Lists", hash: "#/sidequest/lists", icon: <Trophy className="w-4 h-4" /> },
  { id: "sidequest_agent", label: "Guide Agent", hash: "#/sidequest/agent", icon: <Bot className="w-4 h-4" />, section: "Tools" },
];

const PHOTOS_NAV_ITEMS = [
  { id: "photos_timeline", label: "Timeline", hash: "#/photos/timeline", icon: <Calendar className="w-4 h-4" /> },
  { id: "photos_explore", label: "Explore", hash: "#/photos/explore", icon: <Compass className="w-4 h-4" /> },
  { id: "photos_albums", label: "Albums", hash: "#/photos/albums", icon: <ImageIcon className="w-4 h-4" /> },
  { id: "photos_cull", label: "Cleanup", hash: "#/photos/cull", icon: <Eye className="w-4 h-4" /> },
  { id: "photos_agent", label: "Curator Agent", hash: "#/photos/agent", icon: <Bot className="w-4 h-4" /> },
];

export const APP_REGISTRY: AppManifest[] = [
  {
    id: "stocks",
    category: "command",
    name: "Alpha",
    subtitle: "GARP & Technical Terminal",
    pageTitle: "Alpha — Quantitative Equity Analysis Terminal",
    badgeCls: "from-cyan-500 to-emerald-500 text-slate-950",
    activeNavCls: "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30",
    icon: <Activity className="w-4 h-4" />,
    defaultTab: "home",
    defaultHash: "#/home",
    navItems: STOCK_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (/^#\/stock\/[^/?#]+$/i.test(cleanHash)) return "detail";
      if (cleanHash === "#/pt-builder" || /^#\/pt-builder\/[^/?#]+$/i.test(cleanHash)) return "pt_builder";
      if (cleanHash === "#/watchlist" || cleanHash === "#/themes" || cleanHash === "#/lists") return "dashboard";
      if (cleanHash === "#/sentiment" || cleanHash === "#/markets") return "markets";
      if (cleanHash === "#/heatmap") return "heatmap";
      if (cleanHash === "#/macro") return "macro";
      if (cleanHash === "#/insider" || cleanHash === "#/youtube" || cleanHash === "#/news") return "news";
      if (cleanHash === "#/academy") return "academy";
      if (cleanHash === "#/stocks/agent") return "stocks_agent";
      if (cleanHash === "#/metis-portfolio") return "metis_portfolio";
      const found = STOCK_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: StocksApp,
  },
  {
    id: "sitroom",
    category: "command",
    name: "Briefcase",
    subtitle: "Global Conflict & OSINT Tracker",
    pageTitle: "Briefcase — Global Conflict & OSINT Tracker",
    badgeCls: "from-rose-500 to-amber-500 text-slate-950",
    activeNavCls: "bg-rose-500/15 text-rose-300 border border-rose-500/30",
    icon: <Crosshair className="w-4 h-4" />,
    defaultTab: "sitroom_desk",
    defaultHash: "#/sitroom/desk",
    navItems: SITROOM_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (
        cleanHash === "#/sitroom" ||
        cleanHash === "#/sitroom/desk" ||
        cleanHash === "#/sitroom/radar" ||
        cleanHash === "#/sitroom/flashpoints" ||
        cleanHash === "#/sitroom/dossiers" ||
        cleanHash === "#/sitroom/cases"
      ) {
        return "sitroom_desk";
      }
      if (cleanHash === "#/sitroom/video") return "sitroom_news";
      const found = SITROOM_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: SitRoomApp,
  },
  {
    id: "baseball",
    category: "command",
    name: "Bullpen",
    subtitle: "Roto Draft & Statcast Lab",
    pageTitle: "Bullpen — Roto Draft & Statcast Lab",
    badgeCls: "from-amber-400 to-emerald-500 text-slate-950",
    activeNavCls: "bg-amber-500/15 text-amber-300 border border-amber-500/30",
    icon: <Trophy className="w-4 h-4" />,
    defaultTab: "baseball_rater",
    defaultHash: "#/baseball/rater",
    navItems: BASEBALL_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/baseball") return "baseball_rater";
      if (cleanHash === "#/baseball/projections" || cleanHash === "#/baseball/settings") {
        return "baseball_data_hub";
      }
      if (cleanHash === "#/baseball/agent") return "baseball_agent";
      const found = BASEBALL_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: BaseballApp,
  },
  {
    id: "chef",
    category: "home",
    name: "Chef",
    subtitle: "AI Kitchen, Plan & Cook Mode",
    pageTitle: "Chef — AI Kitchen, Dinner Hopper & Cook Mode",
    badgeCls: "from-orange-400 to-amber-500 text-slate-950",
    activeNavCls: "bg-orange-500/15 text-orange-300 border border-orange-500/30",
    icon: <ChefHat className="w-4 h-4" />,
    defaultTab: "chef_tonight",
    defaultHash: "#/chef/tonight",
    navItems: CHEF_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/chef") return "chef_tonight";
      if (/^#\/chef\/cook\/\d+$/i.test(cleanHash)) return "chef_cook";
      const found = CHEF_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: ChefApp,
  },
  {
    id: "photos",
    category: "home",
    name: "Darkroom",
    subtitle: "Photo Archive & AI Studio",
    pageTitle: "Darkroom — Local Photo Vault, Studio & Gemini AI Lab",
    badgeCls: "from-rose-400 to-amber-400 text-slate-950",
    activeNavCls: "bg-rose-500/15 text-rose-300 border border-rose-500/30",
    icon: <Camera className="w-4 h-4" />,
    defaultTab: "photos_timeline",
    defaultHash: "#/photos/timeline",
    navItems: PHOTOS_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/photos") return "photos_timeline";
      if (cleanHash === "#/photos/map") return "photos_explore";
      if (
        cleanHash === "#/photos/studio" ||
        cleanHash === "#/photos/ai-lab" ||
        cleanHash === "#/photos/import"
      ) {
        return "photos_timeline";
      }
      if (cleanHash === "#/photos/cleanup") return "photos_cull";
      const found = PHOTOS_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: PhotosApp,
  },
  {
    id: "games",
    category: "play",
    name: "Parlor",
    subtitle: "Couch Puzzles & 2-Device Play",
    pageTitle: "Parlor — Couch Puzzles & 2-Device Wi-Fi Play",
    badgeCls: "from-emerald-400 to-teal-500 text-slate-950",
    activeNavCls: "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30",
    icon: <Gamepad2 className="w-4 h-4" />,
    defaultTab: "games_lobby",
    defaultHash: "#/games/lobby",
    navItems: GAMES_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/games" || cleanHash === "#/games/couch") return "games_lobby";
      const found = GAMES_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: GamesApp,
  },
  {
    id: "sidequest",
    category: "play",
    name: "Sidequest",
    subtitle: "Game Hub, Steam & Atlas",
    pageTitle: "Sidequest — Game Hub, Steam Library & Interactive Atlas",
    badgeCls: "from-amber-400 to-yellow-600 text-slate-950",
    activeNavCls: "bg-amber-500/15 text-amber-300 border border-amber-500/30",
    icon: <Compass className="w-4 h-4" />,
    defaultTab: "sidequest_home",
    defaultHash: "#/sidequest/home",
    navItems: SIDEQUEST_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/sidequest") return "sidequest_home";
      if (cleanHash === "#/sidequest/steam") return "sidequest_library";
      if (
        cleanHash === "#/sidequest/hub" ||
        cleanHash === "#/sidequest/map" ||
        cleanHash === "#/sidequest/crafting" ||
        cleanHash === "#/sidequest/tech" ||
        cleanHash === "#/sidequest/compendium" ||
        cleanHash === "#/sidequest/quests"
      ) {
        return "sidequest_game";
      }
      const found = SIDEQUEST_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: SidequestApp,
  },
  {
    id: "watchroom",
    category: "home",
    name: "Tube",
    subtitle: "Streaming Hub & TV Remotes",
    pageTitle: "Tube — Streaming Hub & Living Room TV Remotes",
    badgeCls: "from-violet-500 to-fuchsia-500 text-slate-950",
    activeNavCls: "bg-violet-500/15 text-violet-300 border border-violet-500/30",
    icon: <Tv className="w-4 h-4" />,
    defaultTab: "watchroom_discover",
    defaultHash: "#/watchroom/discover",
    navItems: WATCHROOM_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/watchroom") return "watchroom_discover";
      if (cleanHash === "#/watchroom/news") return "watchroom_trailers";
      const found = WATCHROOM_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: WatchRoomApp,
  },
  {
    id: "reel",
    category: "home",
    name: "Reel",
    subtitle: "YouTube Deck, Feeds & AI Briefs",
    pageTitle: "Reel — YouTube Deck, Feeds & AI Briefs",
    badgeCls: "from-red-500 to-rose-500 text-slate-950",
    activeNavCls: "bg-red-500/15 text-red-300 border border-red-500/30",
    icon: <Youtube className="w-4 h-4" />,
    defaultTab: "reel_inbox",
    defaultHash: "#/reel/inbox",
    navItems: REEL_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/reel") {
        return typeof window !== "undefined" && window.innerWidth < 768 ? "reel_queue" : "reel_inbox";
      }
      if (cleanHash === "#/reel/queue") return "reel_queue";
      if (/^#\/reel\/watch\/[^/?#]+$/i.test(cleanHash)) return "reel_watch";
      const found = REEL_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: ReelApp,
  },
  {
    id: "trips",
    category: "play",
    name: "Wayfinder",
    subtitle: "U.S. & Canada Trips, Dining & Events",
    pageTitle: "Wayfinder — U.S. & Canada Trip Discovery, Reviews & Planner",
    badgeCls: "from-sky-400 to-indigo-500 text-slate-950",
    activeNavCls: "bg-sky-500/15 text-sky-300 border border-sky-500/30",
    icon: <Plane className="w-4 h-4" />,
    defaultTab: "trips_discover",
    defaultHash: "#/trips/discover",
    navItems: TRIPS_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/trips") return "trips_discover";
      if (cleanHash === "#/trips/explore") return "trips_discover";
      const found = TRIPS_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: TripDeskApp,
  },
  ...OPTIONAL_APP_PLUGINS.map((plugin) => plugin.manifest),
];

export function resolveRoute(rawHash: string): {
  isSystem: boolean;
  isCompanion: boolean;
  isBriefing: boolean;
  isMetis: boolean;
  isTotem: boolean;
  appId: AppId | null;
  tab: string;
} {
  const trimmed = (rawHash || "").trim().toLowerCase();
  const withoutQuery = trimmed.split("?")[0];
  const clean = withoutQuery === "#/" ? "#/" : withoutQuery.replace(/\/+$/, "");
  if (clean === "#/system") {
    return { isSystem: true, isCompanion: false, isBriefing: false, isMetis: false, isTotem: false, appId: null, tab: "system" };
  }
  if (clean === "#/companion") {
    return { isSystem: false, isCompanion: true, isBriefing: false, isMetis: false, isTotem: false, appId: null, tab: "companion" };
  }
  if (clean === "#/metis-totem") {
    return { isSystem: false, isCompanion: false, isBriefing: false, isMetis: false, isTotem: true, appId: null, tab: "metis_totem" };
  }
  if (clean === "#/metis" || clean.startsWith("#/metis/")) {
    return { isSystem: false, isCompanion: false, isBriefing: false, isMetis: true, isTotem: false, appId: null, tab: "metis" };
  }
  if (
    clean === "" ||
    clean === "#" ||
    clean === "#/" ||
    clean === "#/front-page" ||
    clean === "#/briefing" ||
    clean === "#/daily-briefing"
  ) {
    return { isSystem: false, isCompanion: false, isBriefing: true, isMetis: false, isTotem: false, appId: null, tab: "briefing" };
  }
  for (const app of APP_REGISTRY) {
    const tab = app.matchHash(clean);
    if (tab !== null) {
      return { isSystem: false, isCompanion: false, isBriefing: false, isMetis: false, isTotem: false, appId: app.id, tab };
    }
  }
  const fallback = APP_REGISTRY[0];
  return { isSystem: false, isCompanion: false, isBriefing: false, isMetis: false, isTotem: false, appId: fallback.id, tab: fallback.defaultTab };
}
