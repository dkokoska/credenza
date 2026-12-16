export type DeskThemeId =
  | "midnight"
  | "oled"
  | "amber"
  | "emerald"
  | "crimson"
  | "tokyo"
  | "nordic"
  | "gruvbox"
  | "monochrome";

/**
 * Subset of DeskTheme consumed by embedded Companion views (Music / Video / Frame).
 * Kept strictly independent from main suite themes (frontend/src/core/themes.ts).
 */
export interface DeskSurfaceTheme {
  cardBg: string;
  subCardBg: string;
  inputBg: string;
  borderCls: string;
  dividerCls: string;
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  accentText: string;
  accentBtn: string;
  accentSoft: string;
  tagCls: string;
  badgeCls: string;
}

export interface DeskTheme extends DeskSurfaceTheme {
  id: DeskThemeId;
  name: string;
  swatchCls: string;
  shellBg: string;
  tickerBg: string;
  tickerLeadBg: string;
  controlBarBg: string;
  userBubble: string;
  aiBubble: string;
  posText: string;
  negText: string;
  portTagCls: string;
  cryptoTagCls: string;
}

/**
 * Shared Companion Dock typographic scale preserving the ultrawide/secondary-monitor
 * readability proportions without ad-hoc (+25% / +50%) overrides.
 */
export const DESK_TYPE = {
  micro: "text-xs",
  label: "text-xs uppercase tracking-wider font-bold",
  body: "text-sm",
  lead: "text-base",
  metric: "text-lg font-bold tabular-nums",
  clock: "text-4xl xl:text-5xl font-bold tracking-tight tabular-nums",
  temp: "text-4xl font-bold tabular-nums leading-none",
} as const;

export const DESK_THEMES: Record<DeskThemeId, DeskTheme> = {
  midnight: {
    id: "midnight",
    name: "Midnight Slate",
    swatchCls: "bg-gradient-to-br from-slate-800 to-cyan-500",
    shellBg: "bg-[#060a13] text-slate-100",
    tickerBg: "bg-[#090f1d]",
    tickerLeadBg: "bg-slate-950/90",
    controlBarBg: "bg-[#0c1322]",
    cardBg: "bg-[#0d1424]",
    subCardBg: "bg-slate-900/75",
    inputBg: "bg-slate-950/90 text-slate-100 placeholder:text-slate-500 border-slate-700",
    borderCls: "border-slate-800/90",
    dividerCls: "border-slate-800/80",
    textPrimary: "text-slate-50",
    textSecondary: "text-slate-200",
    textMuted: "text-slate-400",
    accentText: "text-cyan-300",
    accentBtn: "bg-cyan-500 hover:bg-cyan-400 text-slate-950",
    accentSoft: "bg-cyan-500/20 text-cyan-200 border-cyan-500/40",
    userBubble: "bg-slate-900/85 border-slate-700 text-slate-100",
    aiBubble: "bg-cyan-950/35 border-cyan-500/35 text-slate-100",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-slate-800 text-slate-300",
    portTagCls: "bg-cyan-500/15 text-cyan-300",
    cryptoTagCls: "bg-amber-500/15 text-amber-300",
    badgeCls: "bg-slate-900 border-slate-700 text-slate-200",
  },
  oled: {
    id: "oled",
    name: "OLED Pitch Black",
    swatchCls: "bg-gradient-to-br from-black to-sky-400",
    shellBg: "bg-black text-zinc-100",
    tickerBg: "bg-[#030303]",
    tickerLeadBg: "bg-black",
    controlBarBg: "bg-[#050505]",
    cardBg: "bg-[#080808]",
    subCardBg: "bg-zinc-950",
    inputBg: "bg-black text-zinc-100 placeholder:text-zinc-600 border-zinc-800",
    borderCls: "border-zinc-800",
    dividerCls: "border-zinc-800/90",
    textPrimary: "text-white",
    textSecondary: "text-zinc-200",
    textMuted: "text-zinc-400",
    accentText: "text-sky-400",
    accentBtn: "bg-sky-400 hover:bg-sky-300 text-black",
    accentSoft: "bg-sky-500/20 text-sky-200 border-sky-400/45",
    userBubble: "bg-zinc-900/90 border-zinc-700 text-zinc-100",
    aiBubble: "bg-sky-950/25 border-sky-500/30 text-zinc-100",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-zinc-900 text-zinc-300",
    portTagCls: "bg-sky-500/15 text-sky-300",
    cryptoTagCls: "bg-amber-500/15 text-amber-300",
    badgeCls: "bg-zinc-950 border-zinc-800 text-zinc-200",
  },
  amber: {
    id: "amber",
    name: "Amber Terminal",
    swatchCls: "bg-gradient-to-br from-stone-900 to-amber-500",
    shellBg: "bg-[#0c0906] text-amber-50",
    tickerBg: "bg-[#120d08]",
    tickerLeadBg: "bg-[#090704]",
    controlBarBg: "bg-[#140f09]",
    cardBg: "bg-[#17110a]",
    subCardBg: "bg-[#100c07]",
    inputBg: "bg-[#0a0704] text-amber-50 placeholder:text-stone-500 border-amber-900/60",
    borderCls: "border-amber-900/45",
    dividerCls: "border-amber-900/40",
    textPrimary: "text-amber-50",
    textSecondary: "text-amber-100/90",
    textMuted: "text-stone-400",
    accentText: "text-amber-300",
    accentBtn: "bg-amber-500 hover:bg-amber-400 text-stone-950",
    accentSoft: "bg-amber-500/20 text-amber-200 border-amber-500/45",
    userBubble: "bg-stone-900/90 border-amber-900/55 text-amber-50",
    aiBubble: "bg-amber-950/35 border-amber-500/35 text-amber-50",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-stone-900 text-stone-300",
    portTagCls: "bg-amber-500/20 text-amber-300",
    cryptoTagCls: "bg-orange-500/20 text-orange-300",
    badgeCls: "bg-stone-900 border-amber-900/50 text-amber-100",
  },
  emerald: {
    id: "emerald",
    name: "Emerald Quant",
    swatchCls: "bg-gradient-to-br from-emerald-950 to-emerald-400",
    shellBg: "bg-[#040d0a] text-emerald-50",
    tickerBg: "bg-[#06130f]",
    tickerLeadBg: "bg-[#030a07]",
    controlBarBg: "bg-[#071611]",
    cardBg: "bg-[#081a14]",
    subCardBg: "bg-[#05120e]",
    inputBg: "bg-[#030b08] text-emerald-50 placeholder:text-emerald-700 border-emerald-900/60",
    borderCls: "border-emerald-900/50",
    dividerCls: "border-emerald-900/45",
    textPrimary: "text-emerald-50",
    textSecondary: "text-emerald-100/90",
    textMuted: "text-emerald-300/65",
    accentText: "text-emerald-300",
    accentBtn: "bg-emerald-400 hover:bg-emerald-300 text-emerald-950",
    accentSoft: "bg-emerald-500/20 text-emerald-200 border-emerald-500/45",
    userBubble: "bg-[#0b231b] border-emerald-800/70 text-emerald-50",
    aiBubble: "bg-emerald-950/45 border-emerald-500/35 text-emerald-50",
    posText: "text-emerald-300",
    negText: "text-rose-400",
    tagCls: "bg-emerald-950 text-emerald-200",
    portTagCls: "bg-teal-500/20 text-teal-200",
    cryptoTagCls: "bg-amber-500/20 text-amber-200",
    badgeCls: "bg-[#05140f] border-emerald-900/60 text-emerald-100",
  },
  crimson: {
    id: "crimson",
    name: "Crimson War Room",
    swatchCls: "bg-gradient-to-br from-neutral-950 to-rose-600",
    shellBg: "bg-[#090608] text-rose-50",
    tickerBg: "bg-[#110a0d]",
    tickerLeadBg: "bg-[#070406]",
    controlBarBg: "bg-[#130b0f]",
    cardBg: "bg-[#160d12]",
    subCardBg: "bg-[#0e080b]",
    inputBg: "bg-[#090507] text-rose-50 placeholder:text-rose-900/80 border-rose-950",
    borderCls: "border-rose-950/80",
    dividerCls: "border-rose-950/70",
    textPrimary: "text-rose-50",
    textSecondary: "text-rose-100/90",
    textMuted: "text-rose-300/60",
    accentText: "text-rose-400",
    accentBtn: "bg-rose-500 hover:bg-rose-400 text-neutral-950",
    accentSoft: "bg-rose-500/20 text-rose-200 border-rose-500/45",
    userBubble: "bg-[#1c1016] border-rose-900/60 text-rose-50",
    aiBubble: "bg-rose-950/40 border-rose-500/35 text-rose-50",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-rose-950/80 text-rose-200",
    portTagCls: "bg-red-500/20 text-red-200",
    cryptoTagCls: "bg-amber-500/20 text-amber-200",
    badgeCls: "bg-[#12090d] border-rose-950 text-rose-100",
  },
  tokyo: {
    id: "tokyo",
    name: "Tokyo Night",
    swatchCls: "bg-gradient-to-br from-[#1a1b26] to-indigo-400",
    shellBg: "bg-[#11131f] text-[#c0caf5]",
    tickerBg: "bg-[#161929]",
    tickerLeadBg: "bg-[#0d0f18]",
    controlBarBg: "bg-[#181b2c]",
    cardBg: "bg-[#1a1e30]",
    subCardBg: "bg-[#141726]",
    inputBg: "bg-[#0f111c] text-[#c0caf5] placeholder:text-[#565f89] border-[#292e42]",
    borderCls: "border-[#292e42]",
    dividerCls: "border-[#24283b]",
    textPrimary: "text-[#c0caf5]",
    textSecondary: "text-[#a9b1d6]",
    textMuted: "text-[#7882b0]",
    accentText: "text-[#7aa2f7]",
    accentBtn: "bg-[#7aa2f7] hover:bg-[#89b4fa] text-[#11131f]",
    accentSoft: "bg-indigo-500/20 text-indigo-200 border-indigo-400/45",
    userBubble: "bg-[#1f2335] border-[#3b4261] text-[#c0caf5]",
    aiBubble: "bg-[#1b2238] border-[#7aa2f7]/35 text-[#c0caf5]",
    posText: "text-[#73daca]",
    negText: "text-[#f7768e]",
    tagCls: "bg-[#24283b] text-[#a9b1d6]",
    portTagCls: "bg-[#7aa2f7]/20 text-[#89b4fa]",
    cryptoTagCls: "bg-[#e0af68]/20 text-[#e0af68]",
    badgeCls: "bg-[#161929] border-[#292e42] text-[#c0caf5]",
  },
  nordic: {
    id: "nordic",
    name: "Nordic Frost",
    swatchCls: "bg-gradient-to-br from-slate-700 to-sky-300",
    shellBg: "bg-[#131720] text-[#eceff4]",
    tickerBg: "bg-[#191f2b]",
    tickerLeadBg: "bg-[#10141c]",
    controlBarBg: "bg-[#1c2230]",
    cardBg: "bg-[#1f2636]",
    subCardBg: "bg-[#171c28]",
    inputBg: "bg-[#111620] text-[#eceff4] placeholder:text-[#6c7a96] border-[#2e3648]",
    borderCls: "border-[#2e3648]",
    dividerCls: "border-[#293040]",
    textPrimary: "text-[#eceff4]",
    textSecondary: "text-[#d8dee9]",
    textMuted: "text-[#8fa1c0]",
    accentText: "text-[#88c0d0]",
    accentBtn: "bg-[#88c0d0] hover:bg-[#8fbcbb] text-[#131720]",
    accentSoft: "bg-sky-400/20 text-[#b4e3ef] border-[#88c0d0]/45",
    userBubble: "bg-[#242c3d] border-[#3b465e] text-[#eceff4]",
    aiBubble: "bg-[#1a2836] border-[#88c0d0]/35 text-[#eceff4]",
    posText: "text-[#a3be8c]",
    negText: "text-[#bf616a]",
    tagCls: "bg-[#2a3346] text-[#d8dee9]",
    portTagCls: "bg-[#81a1c1]/20 text-[#9fc3e6]",
    cryptoTagCls: "bg-[#ebcb8b]/20 text-[#ebcb8b]",
    badgeCls: "bg-[#171c28] border-[#2e3648] text-[#e5e9f0]",
  },
  gruvbox: {
    id: "gruvbox",
    name: "Gruvbox Espresso",
    swatchCls: "bg-gradient-to-br from-[#282828] to-orange-400",
    shellBg: "bg-[#141210] text-[#ebdbb2]",
    tickerBg: "bg-[#1b1815]",
    tickerLeadBg: "bg-[#0f0e0c]",
    controlBarBg: "bg-[#1e1b18]",
    cardBg: "bg-[#221e1a]",
    subCardBg: "bg-[#191613]",
    inputBg: "bg-[#12100e] text-[#ebdbb2] placeholder:text-[#7c6f64] border-[#3c3836]",
    borderCls: "border-[#3c3836]",
    dividerCls: "border-[#32302f]",
    textPrimary: "text-[#fbf1c7]",
    textSecondary: "text-[#ebdbb2]",
    textMuted: "text-[#a89984]",
    accentText: "text-[#fe8019]",
    accentBtn: "bg-[#fe8019] hover:bg-[#fabd2f] text-[#141210]",
    accentSoft: "bg-orange-500/20 text-[#fabd2f] border-[#fe8019]/45",
    userBubble: "bg-[#282420] border-[#504945] text-[#ebdbb2]",
    aiBubble: "bg-[#291e14] border-[#fe8019]/35 text-[#fbf1c7]",
    posText: "text-[#b8bb26]",
    negText: "text-[#fb4934]",
    tagCls: "bg-[#32302f] text-[#ebdbb2]",
    portTagCls: "bg-[#fabd2f]/20 text-[#fabd2f]",
    cryptoTagCls: "bg-[#fe8019]/20 text-[#fe8019]",
    badgeCls: "bg-[#1c1916] border-[#3c3836] text-[#ebdbb2]",
  },
  monochrome: {
    id: "monochrome",
    name: "Monochrome Graphite",
    swatchCls: "bg-gradient-to-br from-neutral-900 to-neutral-300",
    shellBg: "bg-[#0d0d0e] text-neutral-100",
    tickerBg: "bg-[#131315]",
    tickerLeadBg: "bg-[#080809]",
    controlBarBg: "bg-[#161618]",
    cardBg: "bg-[#19191c]",
    subCardBg: "bg-[#121214]",
    inputBg: "bg-[#0b0b0c] text-neutral-100 placeholder:text-neutral-500 border-neutral-700",
    borderCls: "border-neutral-800",
    dividerCls: "border-neutral-800",
    textPrimary: "text-white",
    textSecondary: "text-neutral-200",
    textMuted: "text-neutral-400",
    accentText: "text-neutral-200",
    accentBtn: "bg-neutral-200 hover:bg-white text-neutral-950",
    accentSoft: "bg-neutral-200/15 text-white border-neutral-400/50",
    userBubble: "bg-neutral-800/80 border-neutral-700 text-neutral-100",
    aiBubble: "bg-neutral-900 border-neutral-600 text-neutral-100",
    posText: "text-emerald-400",
    negText: "text-rose-400",
    tagCls: "bg-neutral-800 text-neutral-200",
    portTagCls: "bg-neutral-700/70 text-white",
    cryptoTagCls: "bg-neutral-700/70 text-neutral-200",
    badgeCls: "bg-neutral-900 border-neutral-700 text-neutral-200",
  },
};

export const THEME_STORAGE_KEY = "credenza_desk_theme";
export const SCRATCHPAD_STORAGE_KEY = "credenza_desk_scratchpad";
export const CLOCK_24H_STORAGE_KEY = "credenza_desk_clock_24h";
export const PINNED_MODE_STORAGE_KEY = "credenza_desk_pinned_mode";
export const HIDE_MARKETS_TICKER_KEY = "credenza_desk_hide_markets_ticker";
export const HIDE_SPORTS_TICKER_KEY = "credenza_desk_hide_sports_ticker";
export const DESK_EXT_TICKER_KEY = "credenza_desk_ext_tickers";
