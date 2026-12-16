import React, { useEffect, useState } from "react";
import { Gauge, Globe, LayoutGrid } from "lucide-react";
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
      {/* Consolidated Market Pulse Header */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-cyan-500/15 border border-cyan-500/35 flex items-center justify-center text-cyan-300 shrink-0">
            <Gauge className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-base font-bold text-slate-100">Market Pulse</h1>
            <p className="text-xs text-slate-400">
              Sentiment &amp; S&amp;P breadth, 500-stock heatmap, global indices, yields, FX &amp; macro regimes
            </p>
          </div>
        </div>

        <div className="inline-flex flex-wrap items-center gap-1 bg-slate-950 border border-slate-800 rounded-xl p-1 text-xs">
          {(
            [
              ["sentiment", "Sentiment & Breadth", <Gauge className="w-3.5 h-3.5" />],
              ["heatmap", "S&P 500 Heatmap", <LayoutGrid className="w-3.5 h-3.5" />],
              ["tape", "Global Tape", <Globe className="w-3.5 h-3.5" />],
            ] as const
          ).map(([id, label, icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setPulseTab(id)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                pulseTab === id
                  ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                  : "border border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              {icon}
              <span>{label}</span>
              {id === "heatmap" && stocks.length > 0 && (
                <span className="px-1.5 py-0.5 rounded bg-slate-900 text-[10px] text-slate-400 tabular-nums">
                  {stocks.length}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>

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
