import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, Gauge, Globe, Layers, LockOpen, RefreshCw } from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { api } from "../api";
import { IpoRadarPanel } from "../components/IpoRadarPanel";
import type { MarketsOverviewResponse, PreBuyItem, PreBuyStage, StockSummary } from "../types";
import {
  getGlobalSessionStatus,
  MarketsPage,
  type MarketRegionFilter,
} from "./MarketsPage";
import { SentimentPage } from "./SentimentPage";

export type MarketPulseTab = "tape" | "sentiment" | "breadth" | "tables" | "ipos";

interface Props {
  stocks: StockSummary[];
  refreshVersion?: number;
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  initialTab?: MarketPulseTab;
  openNonce?: number;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSelectStock: (symbol: string) => void;
  onCompareSymbols?: (symbols: string[]) => void;
  onOpenTickerLab?: (symbol: string) => void;
  onOpenScoopTab?: (tab: "news" | "form4" | "videos") => void;
}

function shortSessionLabel(region: string): string {
  if (region.startsWith("23")) return "23×5";
  if (region.startsWith("US")) return "US";
  if (region.startsWith("Europe")) return "EU";
  if (region.startsWith("Asia")) return "Asia";
  return region;
}

export const MarketPulsePage: React.FC<Props> = ({
  stocks,
  refreshVersion = 0,
  ownedSymbols,
  prebuyMap,
  initialTab = "tape",
  openNonce = 0,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
  onOpenScoopTab,
}) => {
  const [pulseTab, setPulseTab] = useState<MarketPulseTab>(initialTab);
  const [tableRegion, setTableRegion] = useState<MarketRegionFilter>("all");
  const [overviewData, setOverviewData] = useState<MarketsOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sessions = useMemo(() => getGlobalSessionStatus(), []);

  const loadOverview = useCallback(async (force = false) => {
    if (force) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await api.getMarketsOverview(force);
      setOverviewData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load market overview");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview(false);
  }, [refreshVersion, loadOverview]);

  useEffect(() => {
    if (openNonce > 0) {
      setPulseTab(initialTab);
    }
  }, [initialTab, openNonce]);

  const handleJumpToRegion = useCallback((region: MarketRegionFilter) => {
    setTableRegion(region);
    setPulseTab("tables");
  }, []);

  const sentimentScore = overviewData?.sentiment?.score;

  return (
    <div className="space-y-4">
      <FolderTabShell
        ariaLabel="Market Pulse sections"
        activeTab={pulseTab}
        onTabChange={(id) => setPulseTab(id as MarketPulseTab)}
        tabs={[
          {
            id: "tape",
            label: "Tape & Tactical",
            icon: <Activity className="w-3.5 h-3.5" />,
          },
          {
            id: "sentiment",
            label: "Sentiment & Internals",
            icon: <Gauge className="w-3.5 h-3.5" />,
            badge:
              sentimentScore != null ? (
                <span
                  className={`px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] font-bold tabular-nums ${
                    sentimentScore >= 60
                      ? "text-emerald-300"
                      : sentimentScore <= 40
                      ? "text-rose-300"
                      : "text-amber-300"
                  }`}
                >
                  {Math.round(sentimentScore)}
                </span>
              ) : undefined,
          },
          {
            id: "breadth",
            label: "Breadth & Credit",
            icon: <Layers className="w-3.5 h-3.5" />,
          },
          {
            id: "tables",
            label: "Global Tables",
            icon: <Globe className="w-3.5 h-3.5" />,
          },
          {
            id: "ipos",
            label: "IPO & Lockups",
            icon: <LockOpen className="w-3.5 h-3.5" />,
          },
        ]}
        rightSlot={
          <div className="flex items-center gap-2">
            <div className="hidden lg:flex items-center gap-1.5">
              {sessions.map((s) => (
                <span
                  key={s.region}
                  title={`${s.region}: ${s.hours} (${s.open ? "Open" : "Closed"})`}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-950/80 border border-slate-800 text-[10.5px] whitespace-nowrap"
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      s.open ? "bg-emerald-400 animate-pulse" : "bg-slate-600"
                    }`}
                  />
                  <span className={s.open ? "text-slate-200 font-semibold" : "text-slate-500"}>
                    {shortSessionLabel(s.region)}
                  </span>
                </span>
              ))}
            </div>

            {overviewData?.updated_at && (
              <span className="hidden xl:inline text-[10.5px] text-slate-500 tabular-nums whitespace-nowrap">
                {new Date(overviewData.updated_at).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </span>
            )}

            <button
              type="button"
              onClick={() => void loadOverview(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition whitespace-nowrap"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
              <span>{refreshing ? "Refreshing..." : "Refresh"}</span>
            </button>
          </div>
        }
      />

      {pulseTab === "tape" && (
        <MarketsPage
          embedded
          embeddedView="overview"
          externalData={overviewData}
          externalLoading={loading}
          externalError={error}
          onJumpToRegion={handleJumpToRegion}
          refreshVersion={refreshVersion}
          stocks={stocks}
          ownedSymbols={ownedSymbols}
          prebuyMap={prebuyMap}
          onSelectStock={onSelectStock}
        />
      )}

      {pulseTab === "sentiment" && (
        <SentimentPage
          embedded
          embeddedView="sentiment_internals"
          externalData={overviewData}
          externalLoading={loading}
          externalError={error}
          stocks={stocks}
          refreshVersion={refreshVersion}
          ownedSymbols={ownedSymbols}
          prebuyMap={prebuyMap}
          onStagePreBuy={onStagePreBuy}
          onRemovePreBuy={onRemovePreBuy}
          onSelectStock={onSelectStock}
          onOpenScoopTab={onOpenScoopTab}
        />
      )}

      {pulseTab === "breadth" && (
        <SentimentPage
          embedded
          embeddedView="breadth_credit"
          externalData={overviewData}
          externalLoading={loading}
          externalError={error}
          stocks={stocks}
          refreshVersion={refreshVersion}
          ownedSymbols={ownedSymbols}
          prebuyMap={prebuyMap}
          onStagePreBuy={onStagePreBuy}
          onRemovePreBuy={onRemovePreBuy}
          onSelectStock={onSelectStock}
          onOpenScoopTab={onOpenScoopTab}
        />
      )}

      {pulseTab === "tables" && (
        <MarketsPage
          embedded
          embeddedView="tables"
          externalData={overviewData}
          externalLoading={loading}
          externalError={error}
          regionFilter={tableRegion}
          onChangeRegionFilter={setTableRegion}
          refreshVersion={refreshVersion}
          stocks={stocks}
          ownedSymbols={ownedSymbols}
          prebuyMap={prebuyMap}
          onSelectStock={onSelectStock}
        />
      )}

      {pulseTab === "ipos" && (
        <IpoRadarPanel
          onSelectStock={onSelectStock}
          onStagePreBuy={onStagePreBuy}
        />
      )}
    </div>
  );
};
