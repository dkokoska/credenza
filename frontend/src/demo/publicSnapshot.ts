import type {
  CivilDirectiveItem,
  DomesticGroundTruthPayload,
  FederalRegisterDoc,
  GlobalBriefResponse,
  InternetOutageAlert,
  MarketProxyQuote,
  PhysicalHazardItem,
  PredictionMarketItem,
  SitRoomArticle,
  SpaceWeatherStatus,
  StrategicSite,
  TheaterSummary,
} from "../apps/sitroom/types";

export interface PublicBriefcaseSnapshot {
  schema_version: number;
  source: string;
  generated_at: string;
  theaters: TheaterSummary[];
  sites: StrategicSite[];
  global_brief: GlobalBriefResponse;
  articles: SitRoomArticle[];
  hazards: PhysicalHazardItem[];
  space_weather: SpaceWeatherStatus;
  market_proxies: MarketProxyQuote[];
  prediction_markets: PredictionMarketItem[];
  federal_register: FederalRegisterDoc[];
  outages: InternetOutageAlert[];
  crosscheck_summary?: {
    cisa_kev?: {
      recent_14d_count: number;
      ransomware_14d_count: number;
      total_count: number;
      recent_items: Array<{
        cve_id: string;
        vendor: string;
        product: string;
        date_added: string;
      }>;
    };
    state_dept_level4_count?: number;
    gdacs_count?: number;
    reliefweb_count?: number;
  };
  domestic_ground_truth?: DomesticGroundTruthPayload | null;
  domestic_directives?: CivilDirectiveItem[];
}

let cachedSnapshot: PublicBriefcaseSnapshot | null = null;
let loadPromise: Promise<PublicBriefcaseSnapshot | null> | null = null;
const listeners = new Set<(snap: PublicBriefcaseSnapshot | null) => void>();

const SNAPSHOT_URLS = [
  "/api/snapshot",
  "./public-snapshot.json",
  "/public-snapshot.json",
  "./briefcase-public-snapshot.json",
];

function notifyListeners(): void {
  for (const cb of listeners) {
    try {
      cb(cachedSnapshot);
    } catch {
      // ignore subscriber errors
    }
  }
}

export function getPublicBriefcaseSnapshot(): PublicBriefcaseSnapshot | null {
  return cachedSnapshot;
}

export function subscribePublicSnapshot(
  cb: (snap: PublicBriefcaseSnapshot | null) => void
): () => void {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}

export function formatSnapshotAge(iso?: string | null): string {
  if (!iso) return "recent";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "recent";
  const diffMin = Math.max(0, Math.round((Date.now() - ms) / 60_000));
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 48) return `${diffHr}h ago`;
  const diffDay = Math.round(diffHr / 24);
  return `${diffDay}d ago`;
}

async function fetchCandidateSnapshot(url: string): Promise<PublicBriefcaseSnapshot | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 2500);
  try {
    const resp = await fetch(url, {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!resp.ok) return null;
    const ctype = (resp.headers.get("content-type") || "").toLowerCase();
    if (!ctype.includes("json")) return null;
    const data = (await resp.json()) as Partial<PublicBriefcaseSnapshot>;
    if (
      data &&
      data.schema_version === 1 &&
      Array.isArray(data.articles) &&
      Array.isArray(data.theaters)
    ) {
      return data as PublicBriefcaseSnapshot;
    }
    return null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export function ensurePublicBriefcaseSnapshotLoaded(): Promise<PublicBriefcaseSnapshot | null> {
  if (cachedSnapshot) return Promise.resolve(cachedSnapshot);
  if (loadPromise) return loadPromise;

  loadPromise = (async () => {
    if (typeof window === "undefined" || typeof fetch === "undefined") {
      return null;
    }
    for (const url of SNAPSHOT_URLS) {
      const snap = await fetchCandidateSnapshot(url);
      if (snap) {
        cachedSnapshot = snap;
        notifyListeners();
        return snap;
      }
    }
    return null;
  })();

  return loadPromise;
}
