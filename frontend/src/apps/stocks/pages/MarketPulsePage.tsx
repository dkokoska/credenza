import React, { useEffect, useState } from "react";
import { Gauge, Globe, LayoutGrid } from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { MarketHeatmap } from "../components/MarketHeatmap";
import type { PreBuyItem, PreBuyStage, StockSummary } from "../types";
import { MarketsPage } from "./MarketsPage";
import { SentimentPage } from "./SentimentPage";

export type MarketPulseTab = "sentiment" | "heatmap" | "tape";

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

export const MarketPulsePage: React.FC<Props> = ({
  stocks,
  refreshVersion = 0,
  ownedSymbols,
  prebuyMap,
  initialTab = "sentiment",
  openNonce = 0,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
  onCompareSymbols,
  onOpenTickerLab,
  onOpenScoopTab,
}) => {
  const [pulseTab, setPulseTab] = useState<MarketPulseTab>(initialTab);

  useEffect(() => {
    if (openNonce > 0) {
      setPulseTab(initialTab);
    }
  }, [initialTab, openNonce]);

  return (
    <div className="space-y-4">
      <FolderTabShell
        ariaLabel="Market Pulse sections"
        activeTab={pulseTab}
        onTabChange={(id) => setPulseTab(id as MarketPulseTab)}
        tabs={[
          {
            id: "sentiment",
            label: "Sentiment & Breadth",
            icon: <Gauge className="w-3.5 h-3.5" />,
          },
          {
            id: "heatmap",
            label: "S&P 500 Heatmap",
            icon: <LayoutGrid className="w-3.5 h-3.5" />,
            badge:
              stocks.length > 0 ? (
                <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                  {stocks.length}
                </span>
              ) : undefined,
          },
          {
            id: "tape",
            label: "Global Tape",
            icon: <Globe className="w-3.5 h-3.5" />,
          },
        ]}
      />

      {pulseTab === "sentiment" && (
        <SentimentPage
          embedded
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

      {pulseTab === "heatmap" && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4">
          <MarketHeatmap
            stocks={stocks}
            ownedSymbols={ownedSymbols}
            prebuyMap={prebuyMap}
            onSelectStock={onSelectStock}
            onCompareSymbols={onCompareSymbols}
            onOpenTickerLab={onOpenTickerLab}
          />
        </div>
      )}

      {pulseTab === "tape" && (
        <MarketsPage
          embedded
          refreshVersion={refreshVersion}
          stocks={stocks}
          ownedSymbols={ownedSymbols}
          prebuyMap={prebuyMap}
          onSelectStock={onSelectStock}
        />
      )}
    </div>
  );
};
