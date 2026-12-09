import React, { useCallback, useEffect, useRef, useState } from "react";
import { Flame, MapPin, ShieldAlert } from "lucide-react";
import { alertBadgeStyle, sitroomApi } from "../api";
import { GlobalBriefCard } from "../components/GlobalBriefCard";
import { MarketImpactStrip } from "../components/MarketImpactStrip";
import { PredictionMarketsPanel } from "../components/PredictionMarketsPanel";
import { RefreshControls } from "../components/RefreshControls";
import type {
  FlashpointsResponse,
  GlobalBriefResponse,
  MarketImpactResponse,
  PredictionMarketsResponse,
} from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  onLocateOnMap: (theaterId: string) => void;
  onOpenSitRep: (theaterId: string) => void;
  refresh: SitRoomRefreshHandle;
}

export const FlashpointsPage: React.FC<Props> = ({ onLocateOnMap, onOpenSitRep, refresh }) => {
  const [radar, setRadar] = useState<FlashpointsResponse | null>(null);
  const [market, setMarket] = useState<MarketImpactResponse | null>(null);
  const [pmData, setPmData] = useState<PredictionMarketsResponse | null>(null);
  const [brief, setBrief] = useState<GlobalBriefResponse | null>(null);
  const [hasGeminiKey, setHasGeminiKey] = useState(false);
  const [briefLoading, setBriefLoading] = useState(false);
  const [briefError, setBriefError] = useState<string | null>(null);
  const reqIdRef = useRef(0);
  const prevRevisionRef = useRef(refresh.revision);

  const loadData = useCallback(async () => {
    const myReqId = ++reqIdRef.current;
    const [fp, mk, pm, gb] = await Promise.all([
      sitroomApi.getFlashpoints(false),
      sitroomApi.getMarketImpact(false),
      sitroomApi.getPredictionMarkets("all", 12, false).catch(() => null),
      sitroomApi.getGlobalBrief().catch(() => ({ brief: null, has_gemini_key: false })),
    ]);
    if (myReqId !== reqIdRef.current) return;
    setRadar(fp);
    setMarket(mk);
    setPmData(pm);
    setBrief(gb.brief ?? null);
    setHasGeminiKey(Boolean(gb.has_gemini_key));
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    if (refresh.revision > prevRevisionRef.current) {
      prevRevisionRef.current = refresh.revision;
      void loadData();
    }
  }, [refresh.revision, loadData]);

  const handleGenerateBrief = async (force: boolean) => {
    setBriefLoading(true);
    setBriefError(null);
    try {
      const res = await sitroomApi.generateGlobalBrief(force);
      setBrief(res);
    } catch (err) {
      setBriefError(err instanceof Error ? err.message : "Failed to generate Global Morning Brief");
    } finally {
      setBriefLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* President's Daily Brief Mode */}
      <GlobalBriefCard
        brief={brief}
        hasGeminiKey={hasGeminiKey}
        loading={briefLoading}
        error={briefError}
        intelUpdatedAt={refresh.status?.last_rss_at ?? radar?.updated_at}
        onGenerate={handleGenerateBrief}
      />

      <div className="flex flex-wrap items-center justify-between gap-3 bg-[#0d1424] border border-slate-800 rounded-xl p-4">
        <div className="flex items-center gap-2.5">
          <Flame className="w-5 h-5 text-rose-400" />
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Global Flashpoint Auto-Radar
            </h2>
            <p className="text-xs text-slate-400">
              Ranked 24h vs. 7-day escalation surges across Korea, Iran/ME, Ukraine, Taiwan Strait &amp; Red Sea
            </p>
          </div>
        </div>
        <RefreshControls refresh={refresh} fallbackUpdatedAt={radar?.updated_at} />
      </div>

      {/* Ranked Flashpoint Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {(radar?.alerts ?? []).map((a) => (
          <div
            key={a.theater}
            className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between gap-4"
          >
            <div className="space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold text-slate-100">{a.name}</h3>
                  <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
                    24h Volume: {a.events_24h} (7D avg {a.prior_daily_avg}/d)
                  </div>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-md border text-[10px] font-bold ${alertBadgeStyle(
                    a.alert_level
                  )}`}
                >
                  {a.alert_level} · {a.escalation_score}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="bg-slate-900/70 border border-slate-800 rounded-lg px-3 py-2">
                  <div className="text-[10px] text-slate-500 uppercase">24h Surge</div>
                  <div
                    className={`font-bold tabular-nums mt-0.5 ${
                      a.surge_pct_24h >= 25
                        ? "text-rose-400"
                        : a.surge_pct_24h >= 0
                        ? "text-amber-300"
                        : "text-emerald-400"
                    }`}
                  >
                    {a.surge_pct_24h >= 0 ? "+" : ""}
                    {a.surge_pct_24h.toFixed(1)}%
                  </div>
                </div>
                <div className="bg-slate-900/70 border border-slate-800 rounded-lg px-3 py-2">
                  <div className="text-[10px] text-slate-500 uppercase">Avg Tone</div>
                  <div className="font-bold tabular-nums text-slate-200 mt-0.5">
                    {a.avg_tone != null ? a.avg_tone.toFixed(2) : "—"}
                  </div>
                </div>
              </div>

              {a.top_headlines.length > 0 && (
                <div className="space-y-1">
                  <div className="text-[10px] uppercase tracking-wider text-slate-500">
                    Triggering Headlines
                  </div>
                  <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                    {a.top_headlines.map((h, i) => (
                      <li key={i} className="line-clamp-2">
                        {h}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="flex flex-wrap gap-1">
                {a.market_channels.map((ch) => (
                  <span
                    key={ch}
                    className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-400"
                  >
                    {ch}
                  </span>
                ))}
              </div>
            </div>

            <div className="flex items-center gap-2 pt-2 border-t border-slate-800/80">
              <button
                type="button"
                onClick={() => onLocateOnMap(a.theater)}
                className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 text-xs font-medium"
              >
                <MapPin className="w-3.5 h-3.5" />
                Locate on Map
              </button>
              <button
                type="button"
                onClick={() => onOpenSitRep(a.theater)}
                className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 text-xs font-semibold"
              >
                <ShieldAlert className="w-3.5 h-3.5" />
                Open SitRep
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Polymarket Odds & 24h Movers */}
      <PredictionMarketsPanel
        title="Polymarket Geopolitical Odds & 24h Movers"
        subtitle="Live real-money probability pricing across active conflict & diplomatic markets"
        markets={pmData?.markets ?? []}
        movers={pmData?.movers ?? []}
        showTheaterTag
        degraded={pmData?.degraded}
      />

      {/* Full Market & Portfolio Impact Matrix */}
      <MarketImpactStrip data={market} />
    </div>
  );
};
