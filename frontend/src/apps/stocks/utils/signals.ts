import type { StockSummary } from "../types";

export interface StockBubble {
  id: string;
  label: string;
  filterLabel: string;
  title: string;
  cls: string;
}

export function computeStockBubbles(s: StockSummary): StockBubble[] {
  const out: StockBubble[] = [];

  if (
    s.short_interest != null &&
    s.short_interest >= 0.10 &&
    ((s.change_pct ?? 0) > 0 || (s.rel_volume ?? 0) >= 1.3)
  ) {
    out.push({
      id: "short_sqz",
      label: "SHORT SQZ",
      filterLabel: "SHORT SQZ",
      title: `Short interest ${(s.short_interest * 100).toFixed(1)}% with upward/volume momentum`,
      cls: "bg-amber-500/15 border-amber-500/35 text-amber-300",
    });
  }

  if (s.bb_squeeze === 1) {
    out.push({
      id: "squeeze",
      label: "SQUEEZE",
      filterLabel: "SQUEEZE",
      title: "Bollinger Band volatility squeeze (bottom 20th percentile width)",
      cls: "bg-violet-500/15 border-violet-500/35 text-violet-300",
    });
  }

  if (s.has_recent_form4) {
    out.push({
      id: "form4",
      label: "FORM 4",
      filterLabel: "FORM 4",
      title: "Recent SEC EDGAR Form 4 insider filing",
      cls: "bg-violet-500/15 border-violet-500/35 text-violet-300",
    });
  }

  if (
    s.peg_fwd != null &&
    s.peg_fwd > 0 &&
    s.peg_fwd < 0.8 &&
    s.eps_growth_fwd != null &&
    s.eps_growth_fwd >= 0.15
  ) {
    out.push({
      id: "deep_garp",
      label: "DEEP GARP",
      filterLabel: "DEEP GARP",
      title: `Forward PEG ${s.peg_fwd.toFixed(2)} with ${(s.eps_growth_fwd * 100).toFixed(1)}% EPS growth`,
      cls: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
    });
  }

  if (s.price != null && s.week52_high != null && s.week52_high > 0 && s.price >= s.week52_high * 0.98) {
    out.push({
      id: "52w_high",
      label: "52W HIGH",
      filterLabel: "52W HIGH",
      title: `Within 2% of 52-week high ($${s.week52_high.toFixed(2)})`,
      cls: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
    });
  }

  if (s.price != null && s.week52_low != null && s.week52_low > 0 && s.price <= s.week52_low * 1.03) {
    out.push({
      id: "52w_low",
      label: "52W LOW",
      filterLabel: "52W LOW",
      title: `Within 3% of 52-week low ($${s.week52_low.toFixed(2)})`,
      cls: "bg-rose-500/15 border-rose-500/35 text-rose-300",
    });
  }

  if (s.rsi_14 != null && s.rsi_14 < 30) {
    out.push({
      id: "oversold",
      label: "OVERSOLD",
      filterLabel: "OVERSOLD (RSI<30)",
      title: `RSI-14 at ${s.rsi_14.toFixed(1)} (< 30 extreme oversold)`,
      cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
    });
  }

  if (s.rel_volume != null && s.rel_volume >= 1.5) {
    const upDay = (s.change_pct ?? 0) >= 0;
    out.push({
      id: "vol",
      label: `VOL ${s.rel_volume.toFixed(1)}x`,
      filterLabel: "VOL ≥ 1.5x",
      title: upDay
        ? `Institutional accumulation (${s.rel_volume.toFixed(1)}x 20D avg vol on up day)`
        : `Institutional distribution (${s.rel_volume.toFixed(1)}x 20D avg vol on down day)`,
      cls: upDay
        ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
        : "bg-rose-500/15 border-rose-500/35 text-rose-300",
    });
  }

  if (s.rs_vs_spy_3m != null && s.rs_vs_spy_3m >= 0.05) {
    out.push({
      id: "rs",
      label: `RS +${(s.rs_vs_spy_3m * 100).toFixed(0)}%`,
      filterLabel: "RS vs SPY ≥ +5%",
      title: `Outperforming SPY by +${(s.rs_vs_spy_3m * 100).toFixed(1)}% over 3M`,
      cls: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
    });
  }

  if (s.sma_50 != null && s.sma_200 != null && s.sma_200 > 0) {
    if (s.sma_50 > s.sma_200 && s.sma_50 <= s.sma_200 * 1.05) {
      out.push({
        id: "golden_x",
        label: "GOLDEN X",
        filterLabel: "GOLDEN X",
        title: `50D SMA ($${s.sma_50.toFixed(2)}) above 200D SMA ($${s.sma_200.toFixed(2)})`,
        cls: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
      });
    } else if (s.sma_50 < s.sma_200 && s.sma_50 >= s.sma_200 * 0.95) {
      out.push({
        id: "death_x",
        label: "DEATH X",
        filterLabel: "DEATH X",
        title: `50D SMA ($${s.sma_50.toFixed(2)}) below 200D SMA ($${s.sma_200.toFixed(2)})`,
        cls: "bg-rose-500/15 border-rose-500/35 text-rose-300",
      });
    }
  }

  if (
    s.price != null &&
    s.sma_20 != null &&
    s.sma_50 != null &&
    s.sma_200 != null &&
    s.price > s.sma_20 &&
    s.sma_20 > s.sma_50 &&
    s.sma_50 > s.sma_200
  ) {
    out.push({
      id: "bull_stack",
      label: "BULL STACK",
      filterLabel: "BULL STACK",
      title: "Stage 2 alignment: Price > 20D > 50D > 200D SMA",
      cls: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
    });
  }

  if (
    s.price != null &&
    s.sma_50 != null &&
    s.sma_50 > 0 &&
    Math.abs(s.price - s.sma_50) / s.sma_50 <= 0.02 &&
    s.sma_50 > (s.sma_200 ?? 0)
  ) {
    out.push({
      id: "sma50_test",
      label: "50D TEST",
      filterLabel: "50D TEST",
      title: `Pullback testing 50D SMA support ($${s.sma_50.toFixed(2)})`,
      cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
    });
  } else if (
    s.price != null &&
    s.sma_200 != null &&
    s.sma_200 > 0 &&
    Math.abs(s.price - s.sma_200) / s.sma_200 <= 0.02
  ) {
    out.push({
      id: "sma200_test",
      label: "200D TEST",
      filterLabel: "200D TEST",
      title: `Testing 200D SMA long-term support ($${s.sma_200.toFixed(2)})`,
      cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
    });
  }

  if (
    s.price != null &&
    s.sma_50 != null &&
    s.sma_50 > 0 &&
    (s.price - s.sma_50) / s.sma_50 >= 0.18
  ) {
    const extPct = ((s.price - s.sma_50) / s.sma_50) * 100;
    out.push({
      id: "extended",
      label: "EXTENDED",
      filterLabel: "EXTENDED (≥18% > 50D)",
      title: `Stretched +${extPct.toFixed(1)}% above 50D SMA — chase risk`,
      cls: "bg-amber-500/15 border-amber-500/35 text-amber-300",
    });
  }

  if (
    s.macd != null &&
    s.macd_signal != null &&
    s.macd_hist != null &&
    s.macd > s.macd_signal &&
    s.macd_hist > 0 &&
    (s.rsi_14 ?? 50) < 65
  ) {
    out.push({
      id: "macd_plus",
      label: "MACD +",
      filterLabel: "MACD +",
      title: `Bullish MACD crossover (${s.macd.toFixed(2)} > ${s.macd_signal.toFixed(2)})`,
      cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
    });
  }

  if (
    s.total_cash != null &&
    s.market_cap != null &&
    s.market_cap > 0 &&
    s.total_cash / s.market_cap >= 0.15 &&
    (s.debt_to_fcf == null || s.debt_to_fcf < 2.0)
  ) {
    out.push({
      id: "cash_rich",
      label: "CASH RICH",
      filterLabel: "CASH RICH",
      title: `Cash is ${((s.total_cash / s.market_cap) * 100).toFixed(1)}% of market cap with low leverage`,
      cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
    });
  }

  if (
    s.eps_estimate != null &&
    s.eps_actual != null &&
    s.eps_estimate > 0 &&
    s.eps_actual >= s.eps_estimate * 1.05
  ) {
    const beatPct = ((s.eps_actual - s.eps_estimate) / s.eps_estimate) * 100;
    out.push({
      id: "eps_beat",
      label: "EPS BEAT",
      filterLabel: "EPS BEAT",
      title: `Last EPS beat estimate by +${beatPct.toFixed(1)}% ($${s.eps_actual.toFixed(2)} vs $${s.eps_estimate.toFixed(2)})`,
      cls: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
    });
  }

  return out;
}
