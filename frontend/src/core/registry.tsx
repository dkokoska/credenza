import React from "react";
import {
  Activity,
  BarChart3,
  BookOpen,
  Bookmark,
  Bot,
  Briefcase,
  Calendar,
  Camera,
  ChefHat,
  ClipboardCheck,
  ClipboardList,
  Compass,
  Crosshair,
  Database,
  Eye,
  FilePenLine,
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
  History,
  Home,
  Image as ImageIcon,
  Layers,
  LayoutDashboard,
  LayoutGrid,
  ListChecks,
  Map as MapIcon,
  MapPin,
  Newspaper,
  Plane,
  PlusCircle,
  Puzzle,
  Radar,
  Receipt,
  Search,
  Settings,
  ShieldAlert,
  ShoppingCart,
  Sliders,
  Sparkles,
  Ticket,
  Trophy,
  Tv,
  Type,
  Upload,
  Users,
  UtensilsCrossed,
  Youtube,
} from "lucide-react";
import type { AppId, AppManifest } from "./types";

const StocksApp = React.lazy(() =>
  import("../apps/stocks/StocksApp").then((m) => ({ default: m.StocksApp }))
);
const EssaysApp = React.lazy(() =>
  import("../apps/essays/EssaysApp").then((m) => ({ default: m.EssaysApp }))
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
  { id: "home", label: "Home", hash: "#/home", icon: <Home className="w-4 h-4" /> },
  { id: "portfolio", label: "Portfolio", hash: "#/portfolio", icon: <Briefcase className="w-4 h-4" /> },
  { id: "endgame", label: "Endgame", hash: "#/endgame", icon: <Flag className="w-4 h-4" /> },
  { id: "prebuy", label: "Pre-Buy Pad", hash: "#/prebuy", icon: <Bookmark className="w-4 h-4" /> },
  { id: "dashboard", label: "Screening Room", hash: "#/screening", icon: <LayoutDashboard className="w-4 h-4" /> },
  { id: "compare", label: "Comparison Tool", hash: "#/compare", icon: <GitCompare className="w-4 h-4" /> },
  { id: "lists", label: "Curated Themes", hash: "#/themes", icon: <LayoutGrid className="w-4 h-4" /> },
  { id: "markets", label: "Global Market Data", hash: "#/markets", icon: <Globe className="w-4 h-4" /> },
  { id: "sentiment", label: "Sentiment Hub", hash: "#/sentiment", icon: <Gauge className="w-4 h-4" /> },
  { id: "news", label: "Market Scoop", hash: "#/news", icon: <Newspaper className="w-4 h-4" /> },
  { id: "youtube", label: "Analyst Video Zone", hash: "#/youtube", icon: <Youtube className="w-4 h-4" /> },
  { id: "settings", label: "Scoring Settings", hash: "#/settings", icon: <Settings className="w-4 h-4" /> },
  { id: "stocks_agent", label: "Quant Agent", hash: "#/stocks/agent", icon: <Bot className="w-4 h-4" /> },
];

const ESSAY_NAV_ITEMS = [
  { id: "essay_rubrics", label: "Rubrics", hash: "#/essays/rubrics", icon: <ClipboardCheck className="w-4 h-4" /> },
  { id: "essay_assignments", label: "Assignments", hash: "#/essays/assignments", icon: <ClipboardList className="w-4 h-4" /> },
  { id: "essay_grade", label: "Grade Essays", hash: "#/essays/grade", icon: <FilePenLine className="w-4 h-4" /> },
  { id: "essay_history", label: "Essay History", hash: "#/essays/history", icon: <History className="w-4 h-4" /> },
  { id: "essay_insights", label: "Performance Insights", hash: "#/essays/insights", icon: <BarChart3 className="w-4 h-4" /> },
  { id: "essay_agent", label: "Coach Agent", hash: "#/essays/agent", icon: <Bot className="w-4 h-4" /> },
];

const BASEBALL_NAV_ITEMS = [
  { id: "baseball_rater", label: "Player Rater", hash: "#/baseball/rater", icon: <Trophy className="w-4 h-4" /> },
  { id: "baseball_projections", label: "Projections Lab", hash: "#/baseball/projections", icon: <Layers className="w-4 h-4" /> },
  { id: "baseball_radar", label: "Breakout Radar", hash: "#/baseball/radar", icon: <Radar className="w-4 h-4" /> },
  { id: "baseball_depth_charts", label: "Depth Charts", hash: "#/baseball/depth-charts", icon: <Users className="w-4 h-4" /> },
  { id: "baseball_media", label: "News & Video", hash: "#/baseball/media", icon: <Newspaper className="w-4 h-4" /> },
  { id: "baseball_scratchpad", label: "Scratch Pad", hash: "#/baseball/scratchpad", icon: <Bookmark className="w-4 h-4" /> },
  { id: "baseball_draft", label: "Draft Board", hash: "#/baseball/draft", icon: <ListChecks className="w-4 h-4" /> },
  { id: "baseball_portfolio", label: "DC Portfolio", hash: "#/baseball/portfolio", icon: <Briefcase className="w-4 h-4" /> },
  { id: "baseball_settings", label: "League & Data Hub", hash: "#/baseball/settings", icon: <Database className="w-4 h-4" /> },
  { id: "baseball_agent", label: "Draft Agent", hash: "#/baseball/agent", icon: <Bot className="w-4 h-4" /> },
];

const CHEF_NAV_ITEMS = [
  { id: "chef_tonight", label: "What's For Dinner?", hash: "#/chef/tonight", icon: <Sparkles className="w-4 h-4" /> },
  { id: "chef_plan", label: "Meal Plan", hash: "#/chef/plan", icon: <Calendar className="w-4 h-4" /> },
  { id: "chef_groceries", label: "Grocery List", hash: "#/chef/groceries", icon: <ShoppingCart className="w-4 h-4" /> },
  { id: "chef_vault", label: "Recipe Vault", hash: "#/chef/vault", icon: <BookOpen className="w-4 h-4" /> },
  { id: "chef_import", label: "Add / Import", hash: "#/chef/import", icon: <PlusCircle className="w-4 h-4" /> },
  { id: "chef_agent", label: "Chef Agent", hash: "#/chef/agent", icon: <Bot className="w-4 h-4" /> },
];

const SITROOM_NAV_ITEMS = [
  { id: "sitroom_map", label: "Command Map", hash: "#/sitroom/map", icon: <MapIcon className="w-4 h-4" /> },
  { id: "sitroom_theaters", label: "Theaters & SitRep", hash: "#/sitroom/theaters", icon: <ShieldAlert className="w-4 h-4" /> },
  { id: "sitroom_flashpoints", label: "Global Flashpoints", hash: "#/sitroom/flashpoints", icon: <Flame className="w-4 h-4" /> },
  { id: "sitroom_news", label: "OSINT & Wire Feed", hash: "#/sitroom/news", icon: <Newspaper className="w-4 h-4" /> },
  { id: "sitroom_video", label: "Video Briefings", hash: "#/sitroom/video", icon: <Youtube className="w-4 h-4" /> },
  { id: "sitroom_agent", label: "Intel Agent", hash: "#/sitroom/agent", icon: <Bot className="w-4 h-4" /> },
];

const WATCHROOM_NAV_ITEMS = [
  { id: "watchroom_discover", label: "Discover", hash: "#/watchroom/discover", icon: <Compass className="w-4 h-4" /> },
  { id: "watchroom_sports", label: "Sports", hash: "#/watchroom/sports", icon: <Trophy className="w-4 h-4" /> },
  { id: "watchroom_queue", label: "Queue & Tonight", hash: "#/watchroom/queue", icon: <Bookmark className="w-4 h-4" /> },
  { id: "watchroom_trailers", label: "Trailers", hash: "#/watchroom/trailers", icon: <Film className="w-4 h-4" /> },
  { id: "watchroom_news", label: "Ent. News", hash: "#/watchroom/news", icon: <Newspaper className="w-4 h-4" /> },
  { id: "watchroom_tv", label: "TV Remotes", hash: "#/watchroom/tv", icon: <Tv className="w-4 h-4" /> },
  { id: "watchroom_agent", label: "Watch Agent", hash: "#/watchroom/agent", icon: <Bot className="w-4 h-4" /> },
];

const TRIPS_NAV_ITEMS = [
  { id: "trips_itinerary", label: "Itinerary & Map", hash: "#/trips/itinerary", icon: <MapIcon className="w-4 h-4" /> },
  { id: "trips_sports", label: "Sports & Events", hash: "#/trips/sports", icon: <Ticket className="w-4 h-4" /> },
  { id: "trips_explore", label: "Museums & Places", hash: "#/trips/explore", icon: <MapPin className="w-4 h-4" /> },
  { id: "trips_logistics", label: "Bookings & Budget", hash: "#/trips/logistics", icon: <Receipt className="w-4 h-4" /> },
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
  { id: "sidequest_hub", label: "Hub", hash: "#/sidequest/hub", icon: <Compass className="w-4 h-4" /> },
  { id: "sidequest_map", label: "World Map", hash: "#/sidequest/map", icon: <MapIcon className="w-4 h-4" /> },
  { id: "sidequest_crafting", label: "Crafting", hash: "#/sidequest/crafting", icon: <Hammer className="w-4 h-4" /> },
  { id: "sidequest_tech", label: "Tech Tree", hash: "#/sidequest/tech", icon: <Layers className="w-4 h-4" /> },
  { id: "sidequest_compendium", label: "Compendium", hash: "#/sidequest/compendium", icon: <Flame className="w-4 h-4" /> },
  { id: "sidequest_quests", label: "Quests & Journal", hash: "#/sidequest/quests", icon: <ListChecks className="w-4 h-4" /> },
  { id: "sidequest_steam", label: "Steam Library", hash: "#/sidequest/steam", icon: <HardDrive className="w-4 h-4" /> },
  { id: "sidequest_agent", label: "Guide Agent", hash: "#/sidequest/agent", icon: <Bot className="w-4 h-4" /> },
];

const PHOTOS_NAV_ITEMS = [
  { id: "photos_timeline", label: "Timeline", hash: "#/photos/timeline", icon: <Calendar className="w-4 h-4" /> },
  { id: "photos_explore", label: "Explore", hash: "#/photos/explore", icon: <Compass className="w-4 h-4" /> },
  { id: "photos_albums", label: "Albums & Folders", hash: "#/photos/albums", icon: <ImageIcon className="w-4 h-4" /> },
  { id: "photos_studio", label: "Darkroom Studio", hash: "#/photos/studio", icon: <Sliders className="w-4 h-4" /> },
  { id: "photos_ai_lab", label: "AI Lab", hash: "#/photos/ai-lab", icon: <Sparkles className="w-4 h-4" /> },
  { id: "photos_cull", label: "Cull & Duplicates", hash: "#/photos/cull", icon: <Eye className="w-4 h-4" /> },
  { id: "photos_map", label: "Photo Map", hash: "#/photos/map", icon: <MapPin className="w-4 h-4" /> },
  { id: "photos_import", label: "Import & Phone Drop", hash: "#/photos/import", icon: <Upload className="w-4 h-4" /> },
  { id: "photos_agent", label: "Curator Agent", hash: "#/photos/agent", icon: <Bot className="w-4 h-4" /> },
];

export const APP_REGISTRY: AppManifest[] = [
  {
    id: "stocks",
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
      if (cleanHash === "" || cleanHash === "#" || cleanHash === "#/") return "home";
      if (/^#\/stock\/[^/?#]+$/i.test(cleanHash)) return "detail";
      if (cleanHash === "#/watchlist") return "dashboard";
      if (cleanHash === "#/lists") return "lists";
      if (cleanHash === "#/insider") return "news";
      const found = STOCK_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: StocksApp,
  },
  {
    id: "sitroom",
    name: "Briefcase",
    subtitle: "Global Conflict & OSINT Tracker",
    pageTitle: "Briefcase — Global Conflict & OSINT Tracker",
    badgeCls: "from-rose-500 to-amber-500 text-slate-950",
    activeNavCls: "bg-rose-500/15 text-rose-300 border border-rose-500/30",
    icon: <Crosshair className="w-4 h-4" />,
    defaultTab: "sitroom_map",
    defaultHash: "#/sitroom/map",
    navItems: SITROOM_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/sitroom") return "sitroom_map";
      const found = SITROOM_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: SitRoomApp,
  },
  {
    id: "baseball",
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
      const found = BASEBALL_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: BaseballApp,
  },
  {
    id: "chef",
    name: "Chef",
    subtitle: "AI Kitchen, Plan & Cook Mode",
    pageTitle: "Chef — AI Kitchen, Meal Planner & Cook Mode",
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
      const found = PHOTOS_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: PhotosApp,
  },
  {
    id: "essays",
    name: "Inkwell",
    subtitle: "AI Rubric & Writing Coach",
    pageTitle: "Inkwell — AI Rubric & Writing Coach",
    badgeCls: "from-indigo-400 to-violet-500 text-slate-950",
    activeNavCls: "bg-indigo-500/15 text-indigo-300 border border-indigo-500/30",
    icon: <GraduationCap className="w-4 h-4" />,
    defaultTab: "essay_grade",
    defaultHash: "#/essays/grade",
    navItems: ESSAY_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/essays") return "essay_grade";
      const found = ESSAY_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: EssaysApp,
  },
  {
    id: "games",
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
    name: "Sidequest",
    subtitle: "Game Maps, Crafting & Quests",
    pageTitle: "Sidequest — Interactive Game Maps, Crafting & Quest Atlas",
    badgeCls: "from-amber-400 to-yellow-600 text-slate-950",
    activeNavCls: "bg-amber-500/15 text-amber-300 border border-amber-500/30",
    icon: <Compass className="w-4 h-4" />,
    defaultTab: "sidequest_hub",
    defaultHash: "#/sidequest/hub",
    navItems: SIDEQUEST_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/sidequest") return "sidequest_hub";
      const found = SIDEQUEST_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: SidequestApp,
  },
  {
    id: "watchroom",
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
      const found = WATCHROOM_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: WatchRoomApp,
  },
  {
    id: "trips",
    name: "Wayfinder",
    subtitle: "U.S. Cities, Sports & Trips",
    pageTitle: "Wayfinder — U.S. Vacation, Sports & Attractions Planner",
    badgeCls: "from-sky-400 to-indigo-500 text-slate-950",
    activeNavCls: "bg-sky-500/15 text-sky-300 border border-sky-500/30",
    icon: <Plane className="w-4 h-4" />,
    defaultTab: "trips_itinerary",
    defaultHash: "#/trips/itinerary",
    navItems: TRIPS_NAV_ITEMS,
    matchHash: (cleanHash: string) => {
      if (cleanHash === "#/trips") return "trips_itinerary";
      const found = TRIPS_NAV_ITEMS.find((n) => n.hash === cleanHash);
      return found ? found.id : null;
    },
    Component: TripDeskApp,
  },
];

export function resolveRoute(rawHash: string): {
  isSystem: boolean;
  isCompanion: boolean;
  appId: AppId | null;
  tab: string;
} {
  const trimmed = (rawHash || "").trim().toLowerCase();
  const withoutQuery = trimmed.split("?")[0];
  const clean = withoutQuery === "#/" ? "#/" : withoutQuery.replace(/\/+$/, "");
  if (clean === "#/system") {
    return { isSystem: true, isCompanion: false, appId: null, tab: "system" };
  }
  if (clean === "#/companion") {
    return { isSystem: false, isCompanion: true, appId: null, tab: "companion" };
  }
  for (const app of APP_REGISTRY) {
    const tab = app.matchHash(clean);
    if (tab !== null) {
      return { isSystem: false, isCompanion: false, appId: app.id, tab };
    }
  }
  const fallback = APP_REGISTRY[0];
  return { isSystem: false, isCompanion: false, appId: fallback.id, tab: fallback.defaultTab };
}
