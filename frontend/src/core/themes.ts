export type CredenzaThemeId =
  | "midnight"
  | "oled"
  | "amber"
  | "emerald"
  | "crimson"
  | "tokyo"
  | "nordic"
  | "gruvbox"
  | "monochrome"
  | "catppuccin"
  | "rosepine"
  | "dracula"
  | "solarized"
  | "copper"
  | "everforest";

export interface CredenzaThemeMeta {
  id: CredenzaThemeId;
  name: string;
  description: string;
  swatchCls: string;
  previewBg: string;
  previewCard: string;
  previewBorder: string;
  previewAccent: string;
}

export const UI_THEME_STORAGE_KEY = "credenza_ui_theme";

export const CREDENZA_THEMES: CredenzaThemeMeta[] = [
  {
    id: "midnight",
    name: "Midnight Slate",
    description: "Credenza default deep slate & cyan",
    swatchCls: "bg-gradient-to-br from-slate-800 to-cyan-500",
    previewBg: "#0b1120",
    previewCard: "#0d1424",
    previewBorder: "#1e293b",
    previewAccent: "#22d3ee",
  },
  {
    id: "oled",
    name: "OLED Pitch Black",
    description: "True black background for high-contrast displays",
    swatchCls: "bg-gradient-to-br from-black to-sky-400",
    previewBg: "#000000",
    previewCard: "#080808",
    previewBorder: "#27272a",
    previewAccent: "#38bdf8",
  },
  {
    id: "amber",
    name: "Amber Terminal",
    description: "Warm stone charcoal & amber desk tone",
    swatchCls: "bg-gradient-to-br from-stone-900 to-amber-500",
    previewBg: "#0c0906",
    previewCard: "#17110a",
    previewBorder: "#5c2d0c",
    previewAccent: "#f59e0b",
  },
  {
    id: "emerald",
    name: "Emerald Quant",
    description: "Dark forest pine glass & emerald surface",
    swatchCls: "bg-gradient-to-br from-emerald-950 to-emerald-400",
    previewBg: "#040d0a",
    previewCard: "#081a14",
    previewBorder: "#064e3b",
    previewAccent: "#34d399",
  },
  {
    id: "crimson",
    name: "Crimson War Room",
    description: "Obsidian plum-black tactical surface",
    swatchCls: "bg-gradient-to-br from-neutral-950 to-rose-600",
    previewBg: "#090608",
    previewCard: "#160d12",
    previewBorder: "#4c0519",
    previewAccent: "#fb7185",
  },
  {
    id: "tokyo",
    name: "Tokyo Night",
    description: "Deep indigo night & soft twilight cards",
    swatchCls: "bg-gradient-to-br from-[#1a1b26] to-indigo-400",
    previewBg: "#11131f",
    previewCard: "#1a1e30",
    previewBorder: "#292e42",
    previewAccent: "#7aa2f7",
  },
  {
    id: "nordic",
    name: "Nordic Frost",
    description: "Polar steel slate & muted frost borders",
    swatchCls: "bg-gradient-to-br from-slate-700 to-sky-300",
    previewBg: "#131720",
    previewCard: "#1f2636",
    previewBorder: "#2e3648",
    previewAccent: "#88c0d0",
  },
  {
    id: "gruvbox",
    name: "Gruvbox Espresso",
    description: "Earthy umber charcoal & warm espresso panels",
    swatchCls: "bg-gradient-to-br from-[#282828] to-orange-400",
    previewBg: "#141210",
    previewCard: "#221e1a",
    previewBorder: "#3c3836",
    previewAccent: "#fe8019",
  },
  {
    id: "monochrome",
    name: "Monochrome Graphite",
    description: "Neutral carbon graphite without blue tint",
    swatchCls: "bg-gradient-to-br from-neutral-900 to-neutral-300",
    previewBg: "#0d0d0e",
    previewCard: "#19191c",
    previewBorder: "#2d2d32",
    previewAccent: "#e5e5e5",
  },
  {
    id: "catppuccin",
    name: "Catppuccin Mocha",
    description: "Soft mocha espresso & lavender accents",
    swatchCls: "bg-gradient-to-br from-[#1e1e2e] to-purple-300",
    previewBg: "#11111b",
    previewCard: "#1e1e2e",
    previewBorder: "#313244",
    previewAccent: "#cba6f7",
  },
  {
    id: "rosepine",
    name: "Rosé Pine",
    description: "Velvet twilight slate & dusty rose pine",
    swatchCls: "bg-gradient-to-br from-[#1f1d2e] to-rose-300",
    previewBg: "#12101b",
    previewCard: "#1f1d2e",
    previewBorder: "#2e2b42",
    previewAccent: "#ebbcba",
  },
  {
    id: "dracula",
    name: "Dracula Violet",
    description: "Deep obsidian plum & electric violet",
    swatchCls: "bg-gradient-to-br from-[#282a36] to-violet-400",
    previewBg: "#12131c",
    previewCard: "#212230",
    previewBorder: "#303244",
    previewAccent: "#bd93f9",
  },
  {
    id: "solarized",
    name: "Solarized Abyss",
    description: "Classic deep cyan-teal ocean dark",
    swatchCls: "bg-gradient-to-br from-[#002b36] to-teal-400",
    previewBg: "#001920",
    previewCard: "#052832",
    previewBorder: "#0c3844",
    previewAccent: "#2aa198",
  },
  {
    id: "copper",
    name: "Copper Study",
    description: "Warm mahogany charcoal & burnished copper",
    swatchCls: "bg-gradient-to-br from-[#2b1812] to-orange-300",
    previewBg: "#110b09",
    previewCard: "#201511",
    previewBorder: "#34241d",
    previewAccent: "#e07a5f",
  },
  {
    id: "everforest",
    name: "Everforest Moss",
    description: "Muted sage woodland & soft moss panels",
    swatchCls: "bg-gradient-to-br from-[#232a2e] to-lime-300",
    previewBg: "#141917",
    previewCard: "#212825",
    previewBorder: "#303a35",
    previewAccent: "#a7c080",
  },
];

const VALID_THEME_SET = new Set<CredenzaThemeId>(CREDENZA_THEMES.map((t) => t.id));

export function normalizeCredenzaTheme(raw?: string | null): CredenzaThemeId {
  const clean = (raw || "").trim().toLowerCase() as CredenzaThemeId;
  return VALID_THEME_SET.has(clean) ? clean : "midnight";
}

export function readStoredCredenzaTheme(): CredenzaThemeId {
  try {
    return normalizeCredenzaTheme(localStorage.getItem(UI_THEME_STORAGE_KEY));
  } catch {
    return "midnight";
  }
}

export function writeStoredCredenzaTheme(theme: CredenzaThemeId): void {
  try {
    localStorage.setItem(UI_THEME_STORAGE_KEY, theme);
  } catch {
    // Ignore storage errors
  }
}
