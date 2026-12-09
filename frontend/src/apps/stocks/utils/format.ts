export function fmtPrice(val?: number | null): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `$${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function fmtIndex(val?: number | null): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function fmtPct(val?: number | null, signed = false): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const pct = val * 100;
  const sign = signed && pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(2)}%`;
}

export function fmtNum(val?: number | null, decimals = 2, suffix = ""): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${val.toFixed(decimals)}${suffix}`;
}

export function fmtCompact(val?: number | null, isCurrency = false): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const abs = Math.abs(val);
  const prefix = isCurrency ? "$" : "";
  if (abs >= 1e12) return `${prefix}${(val / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${prefix}${(val / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${prefix}${(val / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `${prefix}${(val / 1e3).toFixed(1)}K`;
  return `${prefix}${val.toFixed(0)}`;
}

export function tierStyle(tier?: string | null): string {
  switch (tier) {
    case "Strong Buy":
      return "bg-emerald-500/15 text-emerald-300 border-emerald-500/40";
    case "Buy":
      return "bg-cyan-500/15 text-cyan-300 border-cyan-500/40";
    case "Hold / Watch":
      return "bg-amber-500/15 text-amber-300 border-amber-500/40";
    case "Caution":
    case "Avoid":
      return "bg-rose-500/15 text-rose-300 border-rose-500/40";
    default:
      return "bg-slate-700/40 text-slate-300 border-slate-600/40";
  }
}

export function scoreColor(score?: number | null): string {
  if (score === null || score === undefined) return "bg-slate-600";
  if (score >= 80) return "bg-emerald-500";
  if (score >= 65) return "bg-cyan-500";
  if (score >= 45) return "bg-amber-500";
  return "bg-rose-500";
}

export function scoreTextColor(score?: number | null): string {
  if (score === null || score === undefined) return "text-slate-400";
  if (score >= 80) return "text-emerald-400";
  if (score >= 65) return "text-cyan-400";
  if (score >= 45) return "text-amber-400";
  return "text-rose-400";
}

const SECTOR_ALIASES: Record<string, string> = {
  technology: "Information Technology",
  "information technology": "Information Technology",
  healthcare: "Health Care",
  "health care": "Health Care",
  "financial services": "Financials",
  financials: "Financials",
  "consumer cyclical": "Consumer Discretionary",
  "consumer discretionary": "Consumer Discretionary",
  "consumer defensive": "Consumer Staples",
  "consumer staples": "Consumer Staples",
  "basic materials": "Materials",
  materials: "Materials",
  energy: "Energy",
  industrials: "Industrials",
  utilities: "Utilities",
  "real estate": "Real Estate",
  "communication services": "Communication Services",
};

/** Normalize Yahoo Finance and GICS sector strings into canonical GICS names. */
export function canonicalSector(raw?: string | null): string {
  const trimmed = (raw ?? "").trim();
  if (!trimmed) return "";
  return SECTOR_ALIASES[trimmed.toLowerCase()] ?? trimmed;
}

const PUBLISHER_BADGE_MAP: Record<string, string> = {
  WSJ: "bg-amber-500/15 border-amber-500/40 text-amber-300",
  "Seeking Alpha": "bg-orange-500/15 border-orange-500/40 text-orange-300",
  CNBC: "bg-sky-500/15 border-sky-500/40 text-sky-300",
  MarketWatch: "bg-emerald-500/15 border-emerald-500/40 text-emerald-300",
  FT: "bg-rose-500/15 border-rose-500/40 text-rose-300",
  Fed: "bg-indigo-500/15 border-indigo-500/40 text-indigo-300",
  "SEC EDGAR": "bg-violet-500/15 border-violet-500/40 text-violet-300",
};

export function isKnownNewsPublisher(publisher?: string | null): boolean {
  return Boolean(publisher && publisher in PUBLISHER_BADGE_MAP);
}

export function publisherBadgeStyle(publisher?: string | null): string {
  if (publisher && publisher in PUBLISHER_BADGE_MAP) {
    return PUBLISHER_BADGE_MAP[publisher];
  }
  return "bg-slate-800 border-slate-700 text-slate-300";
}
