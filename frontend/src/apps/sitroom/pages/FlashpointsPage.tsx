import React, { useCallback, useEffect, useRef, useState } from "react";
import { Flame, MapPin, Plus, Radar, ShieldAlert, Trash2 } from "lucide-react";
import { alertBadgeStyle, severityBadgeStyle, sitroomApi } from "../api";
import { GlobalBriefCard } from "../components/GlobalBriefCard";
import { MarketImpactStrip } from "../components/MarketImpactStrip";
import { PredictionMarketsPanel } from "../components/PredictionMarketsPanel";
import { RefreshControls } from "../components/RefreshControls";
import type {
  EmergingTheaterCandidate,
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
  const [emerging, setEmerging] = useState<EmergingTheaterCandidate[]>([]);
  const [showAddCustom, setShowAddCustom] = useState(false);
  const [customName, setCustomName] = useState("");
  const [customKeywords, setCustomKeywords] = useState("");
  const [customLat, setCustomLat] = useState("20.0");
  const [customLng, setCustomLng] = useState("0.0");
  const [customBusy, setCustomBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const reqIdRef = useRef(0);
  const prevRevisionRef = useRef(refresh.revision);

  const loadData = useCallback(async () => {
    const myReqId = ++reqIdRef.current;
    const [fp, mk, pm, gb, tr] = await Promise.all([
      sitroomApi.getFlashpoints(false),
      sitroomApi.getMarketImpact(false),
      sitroomApi.getPredictionMarkets("all", 12, false).catch(() => null),
      sitroomApi.getGlobalBrief().catch(() => ({ brief: null, has_gemini_key: false })),
      sitroomApi.getLocalTriage().catch(() => ({ triage: null })),
    ]);
    if (myReqId !== reqIdRef.current) return;
    setRadar(fp);
    setMarket(mk);
    setPmData(pm);
    setBrief(gb.brief ?? null);
    setHasGeminiKey(Boolean(gb.has_gemini_key));
    setEmerging(tr?.triage?.emerging_theaters ?? []);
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

  const handleTrackEmerging = async (cand: EmergingTheaterCandidate) => {
    setCustomBusy(cand.suggested_id);
    setNotice(null);
    try {
      const created = await sitroomApi.createCustomTheater({
        theater_id: cand.suggested_id,
        name: cand.name,
        short_name: cand.short_name,
        description: cand.description || cand.rationale,
        center_lat: cand.center_lat,
        center_lng: cand.center_lng,
        keywords: cand.keywords,
        gdelt_query: cand.gdelt_query,
      });
      setNotice(`Now tracking "${created.name}" as a live Briefcase theater.`);
      await loadData();
    } finally {
      setCustomBusy(null);
    }
  };

  const handleCreateCustom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customName.trim()) return;
    setCustomBusy("__manual__");
    setNotice(null);
    try {
      const kws = customKeywords
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const created = await sitroomApi.createCustomTheater({
        name: customName.trim(),
        keywords: kws.length > 0 ? kws : [customName.trim()],
        center_lat: Number(customLat) || 20,
        center_lng: Number(customLng) || 0,
      });
      setCustomName("");
      setCustomKeywords("");
      setShowAddCustom(false);
      setNotice(`Added custom theater "${created.name}".`);
      await loadData();
    } finally {
      setCustomBusy(null);
    }
  };

  const handleDeleteCustom = async (theaterId: string, name: string) => {
    setCustomBusy(theaterId);
    setNotice(null);
    try {
      await sitroomApi.deleteCustomTheater(theaterId);
      setNotice(`Removed custom theater "${name}".`);
      await loadData();
    } finally {
      setCustomBusy(null);
    }
  };

  const trackedIds = new Set((radar?.alerts ?? []).map((a) => a.theater));
  const trackedNamesLower = new Set((radar?.alerts ?? []).map((a) => a.name.toLowerCase()));
  const untrackedEmerging = emerging.filter(
    (e) => !trackedIds.has(e.suggested_id) && !trackedNamesLower.has(e.name.toLowerCase())
  );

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
              Ranked 24h vs. 7-day escalation surges across Middle East, Ukraine, Korea, Indo-Pacific, Red Sea, Americas/LatAm &amp; US Domestic
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAddCustom((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold"
          >
            <Plus className="w-3.5 h-3.5" />
            Track Custom Theater
          </button>
          <RefreshControls refresh={refresh} fallbackUpdatedAt={radar?.updated_at} />
        </div>
      </div>

      {notice && (
        <div className="px-3.5 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-xs text-emerald-200">
          {notice}
        </div>
      )}

      {showAddCustom && (
        <form
          onSubmit={(e) => void handleCreateCustom(e)}
          className="bg-[#0d1424] border border-cyan-500/35 rounded-xl p-4 grid grid-cols-1 sm:grid-cols-6 gap-2.5 text-xs"
        >
          <input
            type="text"
            value={customName}
            onChange={(e) => setCustomName(e.target.value)}
            placeholder="Theater Name (e.g. Arctic Shipping)"
            className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />
          <input
            type="text"
            value={customKeywords}
            onChange={(e) => setCustomKeywords(e.target.value)}
            placeholder="Keywords (comma-separated: arctic, svalbard, icebreaker)"
            className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />
          <input
            type="number"
            step="0.1"
            value={customLat}
            onChange={(e) => setCustomLat(e.target.value)}
            placeholder="Lat"
            className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />
          <div className="flex gap-2">
            <input
              type="number"
              step="0.1"
              value={customLng}
              onChange={(e) => setCustomLng(e.target.value)}
              placeholder="Lng"
              className="w-20 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <button
              type="submit"
              disabled={customBusy !== null || !customName.trim()}
              className="flex-1 px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
            >
              Add
            </button>
          </div>
        </form>
      )}

      {untrackedEmerging.length > 0 && (
        <div className="bg-[#0d1424] border border-emerald-500/35 rounded-xl p-4 space-y-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300">
            <Radar className="w-4 h-4" />
            Emerging Flashpoint Discovery (Local Gemma 4 Triage)
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {untrackedEmerging.map((cand) => (
              <div
                key={cand.suggested_id}
                className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 flex flex-col justify-between gap-2.5 text-xs"
              >
                <div className="space-y-1.5">
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-semibold text-slate-100">{cand.name}</span>
                    <span className={`px-1.5 py-0.5 rounded border text-[10px] font-bold uppercase ${severityBadgeStyle(cand.severity)}`}>
                      {cand.severity} · {cand.source_count}
                    </span>
                  </div>
                  {cand.rationale && <p className="text-[11px] text-slate-300">{cand.rationale}</p>}
                  <div className="flex flex-wrap gap-1">
                    {cand.keywords.slice(0, 4).map((kw) => (
                      <span key={kw} className="px-1.5 py-0.2 rounded bg-slate-900 border border-slate-800 text-[10px] text-cyan-300">
                        {kw}
                      </span>
                    ))}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={customBusy !== null}
                  onClick={() => void handleTrackEmerging(cand)}
                  className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold disabled:opacity-50"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Track as Theater
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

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
                  <div className="flex items-center gap-1.5">
                    <h3 className="text-sm font-semibold text-slate-100">{a.name}</h3>
                    {a.is_custom && (
                      <span className="px-1.5 py-0.2 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9.5px] font-bold text-cyan-300 uppercase">
                        Custom
                      </span>
                    )}
                  </div>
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
              {a.is_custom && (
                <button
                  type="button"
                  disabled={customBusy !== null}
                  onClick={() => void handleDeleteCustom(a.theater, a.name)}
                  title="Remove custom theater"
                  className="p-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/20 border border-slate-700 text-slate-400 hover:text-rose-300"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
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
