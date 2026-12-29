export const MIN_ZOOM = 0.75;
export const MAX_ZOOM = 12.0;

export const GROUP_DOT_COLORS: Record<string, string> = {
  "Settlements & POIs": "bg-amber-400 border-amber-200 text-slate-950",
  "Ore & Mining": "bg-cyan-400 border-cyan-100 text-slate-950",
  "Farming & Herbs": "bg-emerald-400 border-emerald-100 text-slate-950",
  "Bandit Camps": "bg-rose-500 border-rose-200 text-white",
  "Enemy Camps": "bg-rose-500 border-rose-200 text-white",
  "Traders & Villagers": "bg-indigo-400 border-indigo-100 text-slate-950",
  "Traders & NPCs": "bg-indigo-400 border-indigo-100 text-slate-950",
  Wildlife: "bg-orange-400 border-orange-100 text-slate-950",
  "Fast Travel & Landmarks": "bg-sky-400 border-sky-100 text-slate-950",
  "Bosses & Towers": "bg-rose-500 border-rose-200 text-white",
  "Dungeons & Exploration": "bg-violet-400 border-violet-100 text-slate-950",
  "Resources & Gathering": "bg-cyan-400 border-cyan-100 text-slate-950",
  "Settlements & NPCs": "bg-indigo-400 border-indigo-100 text-slate-950",
  "Quests & Events": "bg-amber-400 border-amber-100 text-slate-950",
};

export const PIN_COLOR_SWATCHES: Record<string, { dot: string; chip: string; label: string }> = {
  amber: { dot: "bg-amber-400 border-amber-100 text-slate-950", chip: "bg-amber-400", label: "Amber" },
  emerald: { dot: "bg-emerald-400 border-emerald-100 text-slate-950", chip: "bg-emerald-400", label: "Emerald" },
  cyan: { dot: "bg-cyan-400 border-cyan-100 text-slate-950", chip: "bg-cyan-400", label: "Cyan" },
  rose: { dot: "bg-rose-500 border-rose-100 text-white", chip: "bg-rose-500", label: "Rose" },
  violet: { dot: "bg-violet-400 border-violet-100 text-slate-950", chip: "bg-violet-400", label: "Violet" },
};

export const PIN_GLOW_HEX: Record<string, string> = {
  amber: "rgba(251,191,36,0.9)",
  emerald: "rgba(52,211,153,0.9)",
  cyan: "rgba(34,211,238,0.9)",
  rose: "rgba(251,113,133,0.9)",
  indigo: "rgba(129,140,248,0.9)",
  violet: "rgba(167,139,250,0.9)",
};

export const EMBED_PRESETS = [
  { label: "MapGenie · Palworld", url: "https://mapgenie.io/palworld/maps/palpagos-islands?embed=light" },
  { label: "MapGenie · Enshrouded", url: "https://mapgenie.io/enshrouded/maps/embervale?embed=light" },
  { label: "MapGenie · Elden Ring", url: "https://mapgenie.io/elden-ring/maps/the-lands-between?embed=light" },
  { label: "MapGenie · Valheim", url: "https://mapgenie.io/valheim/maps/valheim?embed=light" },
  { label: "MapGenie · Cyberpunk 2077", url: "https://mapgenie.io/cyberpunk-2077/maps/night-city?embed=light" },
  { label: "MapGenie · Baldur's Gate 3", url: "https://mapgenie.io/baldurs-gate-3/maps/baldurs-gate?embed=light" },
];

export function formatRelativeAge(iso?: string, nowMs: number = Date.now()): string {
  if (!iso) return "";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  const secs = Math.max(0, Math.round((nowMs - ts) / 1000));
  if (secs < 8) return "just now";
  if (secs < 60) return `${secs}s ago`;
  const mins = Math.floor(secs / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  return `${hrs}h ago`;
}

export function pinGlyph(cat: string, group: string): string {
  const c = cat.toLowerCase();
  if (c.includes("fast travel")) return "FT";
  if (c.includes("watchtower")) return "W";
  if (c.includes("respawn")) return "R";
  if (c.includes("faction tower")) return "T";
  if (c.includes("alpha boss") || c.includes("sealed realm")) return "★";
  if (c.includes("bounty")) return "!";
  if (c.includes("dungeon")) return "D";
  if (c.includes("treasure")) return "$";
  if (c.includes("journal") || c.includes("note")) return "J";
  if (c.includes("arena")) return "A";
  if (c.includes("quest")) return "?";
  if (c.includes("coal")) return "C";
  if (c.includes("quartz")) return "Q";
  if (c.includes("sulfur")) return "S";
  if (c.includes("village")) return "V";
  if (c.includes("brigand") || c.includes("hq")) return "HQ";
  if (c.includes("bandit")) return "B";
  if (c.includes("shrine")) return "S";
  if (c.includes("copper")) return "Cu";
  if (c.includes("tin")) return "Sn";
  if (c.includes("iron") || c.includes("ore")) return "Fe";
  if (c.includes("granite")) return "Gr";
  if (c.includes("peat")) return "Pt";
  if (group.toLowerCase().includes("trader") || group.toLowerCase().includes("npc")) return "$";
  if (group.toLowerCase().includes("farm") || group.toLowerCase().includes("herb")) return "H";
  if (group.toLowerCase().includes("wild")) return "W";
  return "•";
}

export function compassBetween(x1: number, y1: number, x2: number, y2: number): string {
  const dx = x2 - x1;
  const dy = y2 - y1;
  if (Math.hypot(dx, dy) < 1) return "HERE";
  const deg = ((Math.atan2(dx, -dy) * 180) / Math.PI + 360) % 360;
  const dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  return dirs[Math.floor((deg + 22.5) / 45) % 8];
}

export function embedSourceLabel(url: string): string {
  const u = url.toLowerCase();
  if (u.includes("pindrop.gg")) return "PinDrop.gg";
  if (u.includes("mapgenie.io")) return "MapGenie.io";
  return "Live Web Embed";
}
