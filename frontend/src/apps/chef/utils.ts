export const AISLE_ORDER = [
  "Produce",
  "Meat & Seafood",
  "Dairy & Eggs",
  "Bakery",
  "Pantry & Dry Goods",
  "Spices & Oils",
  "Frozen",
  "Other",
];

const FRACTION_TABLE: Array<[number, string]> = [
  [0.125, "⅛"],
  [0.25, "¼"],
  [0.333, "⅓"],
  [0.375, "⅜"],
  [0.5, "½"],
  [0.625, "⅝"],
  [0.667, "⅔"],
  [0.75, "¾"],
  [0.875, "⅞"],
];

export function formatKitchenAmount(amount: number | null | undefined): string {
  if (amount == null || Number.isNaN(amount)) return "";
  const whole = Math.floor(amount + 1e-6);
  const frac = amount - whole;
  if (frac < 0.05) {
    return whole > 0 ? String(whole) : "";
  }
  for (const [val, glyph] of FRACTION_TABLE) {
    if (Math.abs(frac - val) < 0.045) {
      return whole > 0 ? `${whole}${glyph}` : glyph;
    }
  }
  return amount.toFixed(2).replace(/\.?0+$/, "");
}

export function scaleIngredientAmount(
  amount: number | null | undefined,
  baseServings: number,
  targetServings: number
): number | null {
  if (amount == null || Number.isNaN(amount)) return null;
  const safeBase = Math.max(1, baseServings || 4);
  const safeTarget = Math.max(1, targetServings || 4);
  return (amount * safeTarget) / safeBase;
}

export function formatDurationCompact(seconds: number | null | undefined): string {
  if (!seconds || seconds <= 0) return "";
  const total = Math.round(seconds);
  const hrs = Math.floor(total / 3600);
  const mins = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hrs > 0) {
    return `${hrs}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function parseTimersFromText(text: string): Array<{ label: string; seconds: number }> {
  const re = /(?:(\d+(?:\.\d+)?)\s*(?:-|to|–)?\s*)?(\d+(?:\.\d+)?)\s*(hours?|hrs?|hr|minutes?|mins?|min|seconds?|secs?|sec)\b/gi;
  const found: Array<{ label: string; seconds: number }> = [];
  const seen = new Set<number>();
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    const val = parseFloat(m[2]);
    const unit = m[3].toLowerCase();
    let secs = Math.round(val);
    if (unit.startsWith("hour") || unit.startsWith("hr")) secs = Math.round(val * 3600);
    else if (unit.startsWith("min")) secs = Math.round(val * 60);
    if (secs >= 10 && !seen.has(secs)) {
      seen.add(secs);
      found.push({
        label: m[0].trim(),
        seconds: secs,
      });
    }
  }
  return found;
}

export function todayLocalYmd(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function addDaysYmd(baseYmd: string, offset: number): string {
  const [y, m, d] = baseYmd.split("-").map(Number);
  const dt = new Date(Date.UTC(y, (m || 1) - 1, d || 1));
  dt.setUTCDate(dt.getUTCDate() + offset);
  return dt.toISOString().slice(0, 10);
}
