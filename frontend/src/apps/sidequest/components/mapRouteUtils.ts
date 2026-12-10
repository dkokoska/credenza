import type { SidequestPinItem } from "../types";

export interface LevelBandOption {
  id: string;
  label: string;
  min: number;
  max: number;
  kind: "lv" | "tier";
}

export interface ParsedLevel {
  kind: "lv" | "tier" | "none";
  value: number | null;
}

export function compassDirection(x1: number, y1: number, x2: number, y2: number): string {
  const dx = x2 - x1;
  const dy = y2 - y1;
  if (Math.hypot(dx, dy) < 1) return "HERE";
  const deg = ((Math.atan2(dx, -dy) * 180) / Math.PI + 360) % 360;
  const dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  return dirs[Math.floor((deg + 22.5) / 45) % 8];
}

export function parsePinLevel(difficulty: string): ParsedLevel {
  const raw = (difficulty || "").trim();
  if (!raw) return { kind: "none", value: null };
  if (/^starter$/i.test(raw)) return { kind: "lv", value: 1 };
  const lvMatch = raw.match(/(?:lv|lvl|level)\s*\.?\s*(\d+)/i);
  if (lvMatch) {
    return { kind: "lv", value: Number(lvMatch[1]) };
  }
  const tierMatch = raw.match(/(?:tier|t)\s*\.?\s*(\d+)/i);
  if (tierMatch) {
    return { kind: "tier", value: Number(tierMatch[1]) };
  }
  return { kind: "none", value: null };
}

export function getLevelBands(pins: SidequestPinItem[]): LevelBandOption[] {
  let lvCount = 0;
  let tierCount = 0;
  for (const p of pins) {
    const parsed = parsePinLevel(p.difficulty);
    if (parsed.kind === "lv") lvCount += 1;
    else if (parsed.kind === "tier") tierCount += 1;
  }
  if (lvCount === 0 && tierCount === 0) return [];
  if (lvCount >= tierCount) {
    return [
      { id: "lv-1-15", label: "Lv 1–15", min: 1, max: 15, kind: "lv" },
      { id: "lv-16-30", label: "Lv 16–30", min: 16, max: 30, kind: "lv" },
      { id: "lv-31-45", label: "Lv 31–45", min: 31, max: 45, kind: "lv" },
      { id: "lv-46-55", label: "Lv 46–55", min: 46, max: 55, kind: "lv" },
      { id: "lv-56-plus", label: "Lv 56+", min: 56, max: 999, kind: "lv" },
    ];
  }
  return [
    { id: "tier-1", label: "Tier 1", min: 1, max: 1, kind: "tier" },
    { id: "tier-2", label: "Tier 2", min: 2, max: 2, kind: "tier" },
    { id: "tier-3", label: "Tier 3", min: 3, max: 3, kind: "tier" },
    { id: "tier-4-plus", label: "Tier 4+", min: 4, max: 99, kind: "tier" },
  ];
}

export function pinMatchesLevelBand(
  pin: SidequestPinItem,
  band: LevelBandOption | null
): "match" | "outside" | "unleveled" {
  if (!band) return "match";
  const parsed = parsePinLevel(pin.difficulty);
  if (parsed.kind === "none" || parsed.value === null) return "unleveled";
  if (parsed.kind !== band.kind) return "unleveled";
  return parsed.value >= band.min && parsed.value <= band.max ? "match" : "outside";
}

export interface RouteLeg {
  index: number;
  pin: SidequestPinItem;
  distance: number;
  direction: string;
}

export interface OptimizedRouteResult {
  ordered: SidequestPinItem[];
  legs: RouteLeg[];
  returnDistance: number;
  totalDistance: number;
}

function distPt(a: { x: number; y: number }, b: { x: number; y: number }): number {
  return Math.hypot(b.x - a.x, b.y - a.y);
}

/** Optimize multi-stop farm loop with Nearest Neighbor + 2-Opt refinement. */
export function optimizeGatherRoute(
  start: { x: number; y: number },
  stops: SidequestPinItem[],
  returnToBase = true
): OptimizedRouteResult {
  const uniqueMap = new Map<string, SidequestPinItem>();
  for (const s of stops) {
    if (!uniqueMap.has(s.id)) uniqueMap.set(s.id, s);
  }
  const pool = Array.from(uniqueMap.values());
  if (pool.length === 0) {
    return { ordered: [], legs: [], returnDistance: 0, totalDistance: 0 };
  }

  // Nearest neighbor initialization
  const ordered: SidequestPinItem[] = [];
  const remaining = [...pool];
  let cursor = { x: start.x, y: start.y };
  while (remaining.length > 0) {
    let bestIdx = 0;
    let bestD = Infinity;
    for (let i = 0; i < remaining.length; i++) {
      const d = distPt(cursor, remaining[i]);
      if (d < bestD) {
        bestD = d;
        bestIdx = i;
      }
    }
    const chosen = remaining.splice(bestIdx, 1)[0];
    ordered.push(chosen);
    cursor = { x: chosen.x, y: chosen.y };
  }

  // 2-opt refinement on path starting from `start` (optionally closing back to `start`)
  const routeCost = (arr: SidequestPinItem[]): number => {
    let sum = distPt(start, arr[0]);
    for (let i = 0; i < arr.length - 1; i++) {
      sum += distPt(arr[i], arr[i + 1]);
    }
    if (returnToBase) {
      sum += distPt(arr[arr.length - 1], start);
    }
    return sum;
  };

  if (ordered.length >= 3) {
    let improved = true;
    let guard = 0;
    while (improved && guard < 40) {
      improved = false;
      guard += 1;
      for (let i = 0; i < ordered.length - 1; i++) {
        for (let k = i + 1; k < ordered.length; k++) {
          const cand = [
            ...ordered.slice(0, i),
            ...ordered.slice(i, k + 1).reverse(),
            ...ordered.slice(k + 1),
          ];
          if (routeCost(cand) + 1e-6 < routeCost(ordered)) {
            ordered.splice(0, ordered.length, ...cand);
            improved = true;
          }
        }
      }
    }
  }

  const legs: RouteLeg[] = [];
  let prev = { x: start.x, y: start.y };
  let total = 0;
  ordered.forEach((pin, idx) => {
    const d = Math.round(distPt(prev, pin) * 10) / 10;
    total += d;
    legs.push({
      index: idx + 1,
      pin,
      distance: d,
      direction: compassDirection(prev.x, prev.y, pin.x, pin.y),
    });
    prev = { x: pin.x, y: pin.y };
  });

  const ret = returnToBase ? Math.round(distPt(prev, start) * 10) / 10 : 0;
  total += ret;
  return {
    ordered,
    legs,
    returnDistance: ret,
    totalDistance: Math.round(total * 10) / 10,
  };
}
