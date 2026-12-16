import React from "react";
import { Activity, Star, TrendingDown, TrendingUp, Trophy } from "lucide-react";
import type { SportsEventItem } from "../../apps/watchroom/types";
import type { DeskTheme } from "./deskThemes";
import type { PortfolioDayPnlSummary, TickerItem } from "./deskUtils";

interface DeskMarketsTickerProps {
  theme: DeskTheme;
  tickers: TickerItem[];
  portfolioDayPnl: PortfolioDayPnlSummary | null;
  effectiveExtTickers: boolean;
  onToggleExtTickers: (e: React.MouseEvent) => void;
  onHide: () => void;
}

export const DeskMarketsTicker: React.FC<DeskMarketsTickerProps> = ({
  theme,
  tickers,
  portfolioDayPnl,
  effectiveExtTickers,
  onToggleExtTickers,
  onHide,
}) => {
  const stockTickerLoop = tickers.length >= 3 ? [...tickers, ...tickers] : tickers;
  const tickerDurationSec = Math.max(24, tickers.length * 4);

  const activePnl = portfolioDayPnl
    ? typeof portfolioDayPnl.extPnl === "number"
      ? portfolioDayPnl.extPnl
      : portfolioDayPnl.dayPnl
    : 0;
  const activePnlPct = portfolioDayPnl
    ? portfolioDayPnl.extPnlPct ?? portfolioDayPnl.dayPnlPct
    : null;

  return (
    <div className={`h-14 shrink-0 ${theme.tickerBg} border-b ${theme.borderCls} flex items-center overflow-hidden`}>
      <button
        type="button"
        onClick={onHide}
        title="Click to hide Markets ticker"
        className={`shrink-0 h-full px-4 ${theme.tickerLeadBg} border-r ${theme.borderCls} flex items-center gap-2.5 text-base font-bold cursor-pointer hover:brightness-125 transition`}
      >
        <Activity className="w-6 h-6 text-emerald-400" />
        <span className={`${theme.textSecondary} uppercase tracking-wider text-base`}>Markets</span>
        <span
          role="button"
          tabIndex={0}
          onClick={onToggleExtTickers}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              onToggleExtTickers(e as unknown as React.MouseEvent);
            }
          }}
          title={
            effectiveExtTickers
              ? "23×5 Extended & Futures overlay ON outside RTH (click to toggle)"
              : "23×5 Extended & Futures overlay OFF (click to enable)"
          }
          className={`px-2 py-0.5 rounded text-xs font-bold border transition ${
            effectiveExtTickers ? theme.accentSoft : `${theme.badgeCls} ${theme.textMuted} opacity-75`
          }`}
        >
          23×5
        </span>
        {portfolioDayPnl && (
          <span
            className={`px-2.5 py-0.5 rounded text-base tabular-nums border ${
              portfolioDayPnl.dayPnl >= 0
                ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                : "bg-rose-500/15 border-rose-500/35 text-rose-300"
            }`}
            title={`Total Portfolio Value: $${portfolioDayPnl.totalValue.toLocaleString(undefined, { maximumFractionDigits: 0 })}`}
          >
            {typeof portfolioDayPnl.extPnl === "number" ? "Ext " : "Day "}
            {activePnl >= 0 ? "+" : "-"}$
            {Math.abs(activePnl).toLocaleString(undefined, { maximumFractionDigits: 0 })}
            {typeof activePnlPct === "number"
              ? ` (${activePnlPct >= 0 ? "+" : ""}${activePnlPct.toFixed(2)}%)`
              : ""}
          </span>
        )}
      </button>

      <div className="flex-1 min-w-0 overflow-hidden ticker-container">
        {tickers.length === 0 ? (
          <div className={`px-4 text-lg ${theme.textMuted}`}>Loading market quotes...</div>
        ) : (
          <div
            className={tickers.length >= 3 ? "animate-ticker items-center gap-7 px-4" : "flex items-center gap-7 px-4"}
            style={{ "--ticker-duration": `${tickerDurationSec}s` } as React.CSSProperties}
          >
            {stockTickerLoop.map((item, i) => {
              const pos = (item.changePct ?? 0) >= 0;
              return (
                <div
                  key={`${item.key}-${i}`}
                  className="inline-flex items-center gap-2 text-xl whitespace-nowrap tabular-nums"
                >
                  <span
                    className={`text-sm px-1.5 py-0.5 rounded font-bold uppercase ${
                      item.group === "Portfolio"
                        ? theme.portTagCls
                        : item.group === "Futures"
                        ? theme.accentSoft
                        : item.group === "Crypto"
                        ? theme.cryptoTagCls
                        : theme.tagCls
                    }`}
                  >
                    {item.group === "Portfolio"
                      ? "HOLD"
                      : item.group === "Futures"
                      ? "FUT"
                      : item.group === "Index"
                      ? "IDX"
                      : item.group === "Rate"
                      ? "YLD"
                      : "CRY"}
                  </span>
                  <span className={`font-bold ${theme.textPrimary}`}>{item.symbol}</span>
                  {item.extBadge && (
                    <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-amber-300 font-bold">
                      {item.extBadge}
                    </span>
                  )}
                  <span className={theme.textSecondary}>
                    {item.format === "currency"
                      ? `$${item.price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                      : item.format === "percent"
                      ? `${item.price.toFixed(2)}%`
                      : item.price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </span>
                  {typeof item.changePct === "number" && (
                    <span
                      className={`inline-flex items-center gap-1 font-semibold ${pos ? theme.posText : theme.negText}`}
                    >
                      {pos ? <TrendingUp className="w-5 h-5" /> : <TrendingDown className="w-5 h-5" />}
                      {pos ? "+" : ""}
                      {item.changePct.toFixed(2)}%
                    </span>
                  )}
                  <span className={`${theme.textMuted} opacity-35 ml-2`}>|</span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};

interface DeskSportsTickerProps {
  theme: DeskTheme;
  sportsEvents: SportsEventItem[];
  hasLiveSports: boolean;
  onHide: () => void;
}

export const DeskSportsTicker: React.FC<DeskSportsTickerProps> = ({
  theme,
  sportsEvents,
  hasLiveSports,
  onHide,
}) => {
  const sportsTickerLoop = sportsEvents.length >= 3 ? [...sportsEvents, ...sportsEvents] : sportsEvents;
  const sportsDurationSec = Math.max(28, sportsEvents.length * 4.5);

  return (
    <div className={`h-14 shrink-0 ${theme.tickerBg} border-t ${theme.borderCls} flex items-center overflow-hidden`}>
      <button
        type="button"
        onClick={onHide}
        title="Click to hide My Teams ticker"
        className={`shrink-0 h-full px-4 ${theme.tickerLeadBg} border-r ${theme.borderCls} flex items-center gap-2 text-base font-bold uppercase tracking-wider cursor-pointer hover:brightness-125 transition text-amber-300`}
      >
        <Trophy className="w-6 h-6 text-amber-400" />
        My Teams
        {hasLiveSports && (
          <span
            className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 text-xs font-bold"
            title="Live game active — polling every 30s"
          >
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            LIVE
          </span>
        )}
      </button>

      <div className="flex-1 min-w-0 overflow-hidden ticker-container">
        {sportsEvents.length === 0 ? (
          <div className={`px-4 text-lg ${theme.textMuted}`}>
            No live, upcoming, or recent games for your favorite teams
          </div>
        ) : (
          <div
            className={
              sportsEvents.length >= 3
                ? "animate-ticker items-center gap-7 px-4"
                : "flex items-center gap-7 px-4"
            }
            style={{ "--ticker-duration": `${sportsDurationSec}s` } as React.CSSProperties}
          >
            {sportsTickerLoop.map((ev, i) => {
              const isLive = ev.state === "live";
              const away = ev.away;
              const home = ev.home;
              return (
                <div
                  key={`${ev.id}-${i}`}
                  className="inline-flex items-center gap-2.5 text-xl whitespace-nowrap tabular-nums"
                >
                  {isLive && <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse" />}
                  {ev.is_favorite && <Star className="w-5 h-5 text-amber-400 fill-amber-400" />}
                  <span className={`text-sm font-bold uppercase px-1.5 py-0.5 rounded ${theme.tagCls}`}>
                    {ev.league.toUpperCase()}
                  </span>
                  {away && home ? (
                    <span className={`font-semibold ${theme.textSecondary}`}>
                      <span className={away.winner ? theme.posText : ""}>{away.abbr}</span>{" "}
                      {away.score ? <span className={`font-bold ${theme.textPrimary}`}>{away.score}</span> : null}
                      <span className={`${theme.textMuted} mx-1.5`}>–</span>
                      <span className={home.winner ? theme.posText : ""}>{home.abbr}</span>{" "}
                      {home.score ? <span className={`font-bold ${theme.textPrimary}`}>{home.score}</span> : null}
                    </span>
                  ) : (
                    <span className={`font-semibold ${theme.textSecondary}`}>{ev.short_name || ev.name}</span>
                  )}
                  <span
                    className={`text-base font-medium ${
                      isLive
                        ? theme.posText
                        : ev.state === "final"
                        ? theme.textMuted
                        : theme.accentText
                    }`}
                  >
                    {ev.status_detail}
                  </span>
                  <span className={`${theme.textMuted} opacity-35 ml-1`}>|</span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
