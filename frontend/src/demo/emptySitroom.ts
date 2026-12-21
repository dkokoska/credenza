export interface SymbolGeoExposureResponse {
  exposed: boolean;
  channel?: string;
  sensitivity?: string;
  highest_theater?: string | null;
  highest_score: number;
  summary?: string;
}

export interface SitRoomRefreshStatus {
  running?: boolean;
  stage?: string;
  feeds_total?: number;
  feeds_ok?: number;
  feeds_failed?: number;
  last_rss_at?: string | null;
  [key: string]: unknown;
}

export const sitroomApi = {
  getRefreshStatus: async (): Promise<SitRoomRefreshStatus | null> => null,
  startRefresh: async (_opts?: Record<string, unknown>): Promise<SitRoomRefreshStatus | null> => null,
  getSymbolExposure: async (_symbol: string): Promise<SymbolGeoExposureResponse | null> => null,
};

export const getSitRoomAutoRefreshPref = () => false;
export const setSitRoomAutoRefreshPref = (_val: boolean) => {};
