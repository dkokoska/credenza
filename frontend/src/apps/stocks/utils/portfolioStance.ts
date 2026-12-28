import { hasQuantAiDivergence } from "../components/AiRatingBadge";
import type { PortfolioHoldingItem } from "../types";

export type StanceBucket = "action" | "add" | "working" | "hold";

export interface HoldingStance {
  bucket: StanceBucket;
  priority: number;
  label: string;
  tone: "rose" | "amber" | "cyan" | "emerald" | "slate";
  tags: string[];
  reasons: string[];
  rebalanceDeltaUsd: number | null;
  rebalanceDriftPct: number | null;
}

function fmtCompactDollar(absUsd: number): string {
  if (absUsd >= 1000) return `$${(absUsd / 1000).toFixed(1)}k`;
  return `$${Math.round(absUsd)}`;
}

export function evaluateHoldingStance(
  h: PortfolioHoldingItem,
  totalPortfolioValue: number
): HoldingStance {
  const flags = new Set(h.risk_flags ?? []);
  const reasons: string[] = [];
  const candidateTags: string[] = [];

  let rebalanceDeltaUsd: number | null = null;
  let rebalanceDriftPct: number | null = null;
  if (h.target_weight_pct != null && totalPortfolioValue > 0) {
    const targetDollars = (h.target_weight_pct / 100) * totalPortfolioValue;
    rebalanceDeltaUsd = targetDollars - h.market_value;
    rebalanceDriftPct = h.weight_pct - h.target_weight_pct;
  }

  const stopHit = flags.has("Stop Hit");
  const stopNear =
    !stopHit &&
    ((h.stop_distance_pct != null && h.stop_distance_pct > 0 && h.stop_distance_pct <= 0.03) ||
      flags.has("Near Stop") ||
      flags.has("Core Pullback (Near Stop)") ||
      flags.has("Turnaround Watch (Near Stop)"));
  const targetHit = flags.has("Target Hit") || flags.has("Model Base Hit");
  const targetNear =
    !targetHit &&
    h.target_distance_pct != null &&
    h.target_distance_pct > 0 &&
    h.target_distance_pct <= 0.05;
  const scoreDrop = flags.has("Score Drop");
  const rawKnife = h.knife_status === "falling_knife";
  const cautionTier = h.signal_tier === "Caution";
  const aiAvoid = h.ai_verdict === "Avoid";
  const severeKnife =
    rawKnife &&
    ((h.rsi_14 != null && h.rsi_14 < 35) ||
      (h.total_pnl_pct != null && h.total_pnl_pct <= -0.08) ||
      (h.stop_distance_pct != null && h.stop_distance_pct <= 0.05) ||
      cautionTier ||
      aiAvoid ||
      scoreDrop);
  const softTrend = rawKnife && !severeKnife;
  const stretched = h.knife_status === "stretched_high" || (h.rsi_14 != null && h.rsi_14 > 70);
  const quantAiDiv = hasQuantAiDivergence(h.signal_tier, h.ai_verdict);
  const trimWatch =
    h.model_upside_pct != null &&
    h.model_upside_pct <= -0.1 &&
    (h.cycle_risk_level === "Elevated" || h.cycle_risk_level === "High");
  const overwt =
    rebalanceDriftPct != null &&
    rebalanceDriftPct >= 1.5 &&
    rebalanceDeltaUsd != null &&
    rebalanceDeltaUsd <= -250;
  const dipAdd = h.knife_status === "stabilized" && (h.bargain_score ?? 0) >= 40;
  const oversoldBuy =
    h.rsi_14 != null &&
    h.rsi_14 < 35 &&
    (h.signal_tier === "Strong Buy" || h.signal_tier === "Buy");
  const rebalBuy =
    rebalanceDriftPct != null &&
    rebalanceDriftPct <= -1.5 &&
    rebalanceDeltaUsd != null &&
    rebalanceDeltaUsd >= 250 &&
    (h.signal_tier === "Strong Buy" ||
      h.signal_tier === "Buy" ||
      (h.model_upside_pct ?? 0) >= 0.05);
  const deepLaggard = h.total_pnl_pct != null && h.total_pnl_pct <= -0.1;

  if (stopHit) {
    reasons.push("Stop loss triggered");
    candidateTags.push("Stop Hit");
  }
  if (stopNear) {
    if (h.stop_distance_pct != null) {
      reasons.push(`Within ${(h.stop_distance_pct * 100).toFixed(1)}% of stop loss`);
      candidateTags.push(`SL +${(h.stop_distance_pct * 100).toFixed(1)}%`);
    } else {
      reasons.push("Near stop loss");
      candidateTags.push("Near Stop");
    }
  }
  if (severeKnife) {
    reasons.push(
      `Below 20/50-DMA with severe momentum/drawdown (${h.recommended_tranche_label || "caution"})`
    );
    candidateTags.push("Falling Knife");
  }
  if (softTrend) {
    reasons.push("Below 20/50-DMA with soft momentum — quality intact, wait to add");
    candidateTags.push("Soft Trend");
  }
  if (aiAvoid) {
    reasons.push("AI Memo verdict: Avoid");
    candidateTags.push("AI Avoid");
  }
  if (cautionTier) {
    reasons.push("Quant tier dropped to Caution");
    candidateTags.push("Caution");
  }
  if (trimWatch) {
    reasons.push("Trading >=10% above cycle-adjusted Model PT with Elevated/High cycle risk");
    candidateTags.push("Trim Watch");
    const overPct = h.model_upside_pct != null ? Math.round(Math.abs(h.model_upside_pct * 100)) : 10;
    const cyc = h.cycle_risk_level === "Elevated" ? "Elev" : h.cycle_risk_level || "High";
    candidateTags.push(`+${overPct}% vs PT · ${cyc} cycle`);
  }
  if (targetHit) {
    reasons.push(flags.has("Target Hit") ? "Price target reached" : "Model base target reached");
    candidateTags.push("Take Profit");
  }
  if (targetNear && h.target_distance_pct != null) {
    reasons.push(`Within ${(h.target_distance_pct * 100).toFixed(1)}% of price target`);
    candidateTags.push(`TP +${(h.target_distance_pct * 100).toFixed(1)}%`);
  }
  if (scoreDrop) {
    reasons.push("Significant 7-day Quant score drop");
    candidateTags.push("Score Drop");
  }
  if (quantAiDiv) {
    reasons.push(`Quant (${h.signal_tier ?? "—"}) diverges from AI (${h.ai_verdict ?? "—"})`);
    candidateTags.push("Quant/AI Split");
  }
  if (stretched) {
    reasons.push(
      h.rsi_14 != null
        ? `Extended momentum (RSI ${h.rsi_14.toFixed(0)})`
        : "Stretched above trend"
    );
    candidateTags.push(h.rsi_14 != null ? `RSI ${h.rsi_14.toFixed(0)}` : "Stretched");
  }
  if (overwt && rebalanceDeltaUsd != null) {
    reasons.push(
      `Overweight +${rebalanceDriftPct!.toFixed(1)}% vs target (Trim ${fmtCompactDollar(
        Math.abs(rebalanceDeltaUsd)
      )})`
    );
    candidateTags.push(`Trim ${fmtCompactDollar(Math.abs(rebalanceDeltaUsd))}`);
  }
  if (dipAdd) {
    reasons.push(
      `${h.tactical_top_trigger || "Stabilized dip"} · Bargain score ${h.bargain_score}`
    );
    candidateTags.push(`Dip ${h.bargain_score}`);
  }
  if (oversoldBuy && h.rsi_14 != null) {
    reasons.push(`Oversold Buy/Strong Buy (RSI ${h.rsi_14.toFixed(0)})`);
    candidateTags.push(`RSI ${h.rsi_14.toFixed(0)}`);
  }
  if (rebalBuy && rebalanceDeltaUsd != null) {
    reasons.push(
      `Underweight ${rebalanceDriftPct!.toFixed(1)}% vs target (Buy ${fmtCompactDollar(
        rebalanceDeltaUsd
      )})`
    );
    candidateTags.push(`Buy ${fmtCompactDollar(rebalanceDeltaUsd)}`);
  }
  if (deepLaggard && h.total_pnl_pct != null) {
    reasons.push(`Position drawdown (${(h.total_pnl_pct * 100).toFixed(1)}% vs cost)`);
    candidateTags.push(`${(h.total_pnl_pct * 100).toFixed(0)}% PnL`);
  }

  let bucket: StanceBucket;
  let priority: number;
  let label: string;
  let tone: HoldingStance["tone"];

  if (stopHit) {
    bucket = "action";
    priority = 100;
    label = "Stop Hit";
    tone = "rose";
  } else if (stopNear) {
    bucket = "action";
    priority = 98;
    label = "Stop Near";
    tone = "rose";
  } else if (severeKnife) {
    bucket = "action";
    priority = 95;
    label = "Falling Knife";
    tone = "rose";
  } else if (cautionTier || aiAvoid) {
    bucket = "action";
    priority = 92;
    label = aiAvoid ? "AI Avoid" : "Caution";
    tone = "rose";
  } else if (trimWatch) {
    bucket = "action";
    priority = 88;
    label = "Trim Watch";
    tone = "rose";
  } else if (targetHit) {
    bucket = "action";
    priority = 84;
    label = "Take Profit";
    tone = "amber";
  } else if (scoreDrop || quantAiDiv) {
    bucket = "action";
    priority = 80;
    label = "Review";
    tone = "amber";
  } else if (stretched) {
    bucket = "action";
    priority = 76;
    label = "Stretched";
    tone = "amber";
  } else if (overwt) {
    bucket = "action";
    priority = 72;
    label = "Trim Overwt";
    tone = "amber";
  } else if (targetNear) {
    bucket = "working";
    priority = 66;
    label = "Target Near";
    tone = "emerald";
  } else if (dipAdd) {
    bucket = "add";
    priority = 60;
    label = "Dip Add";
    tone = "cyan";
  } else if (oversoldBuy) {
    bucket = "add";
    priority = 56;
    label = "Oversold";
    tone = "cyan";
  } else if (rebalBuy) {
    bucket = "add";
    priority = 52;
    label = "Rebal Buy";
    tone = "cyan";
  } else if (softTrend) {
    bucket = "hold";
    priority = 42;
    label = "Soft Trend";
    tone = "amber";
  } else if (
    h.signal_tier === "Strong Buy" ||
    h.signal_tier === "Buy" ||
    (h.total_pnl >= 0 && (h.model_upside_pct ?? 0) >= 0)
  ) {
    bucket = "working";
    priority = 30;
    label = "Working";
    tone = "emerald";
    if (reasons.length === 0) {
      if (h.signal_tier === "Strong Buy" || h.signal_tier === "Buy") {
        reasons.push(`Quant ${h.signal_tier}${h.model_upside_pct != null && h.model_upside_pct > 0 ? ` · +${(h.model_upside_pct * 100).toFixed(0)}% Model PT` : ""}`);
      } else {
        reasons.push("Positive total P&L with positive Model PT upside");
      }
    }
  } else {
    bucket = "hold";
    priority = 10;
    label = "Hold";
    tone = "slate";
    if (reasons.length === 0) {
      reasons.push("No urgent risk, trim, or add triggers");
    }
  }

  // Keep up to 2 secondary tags distinct from the primary label
  const primaryLower = label.toLowerCase();
  const tags = candidateTags
    .filter((t) => t.toLowerCase() !== primaryLower)
    .slice(0, 2);

  if (tags.length === 0) {
    if (bucket === "working" && h.model_upside_pct != null && h.model_upside_pct > 0) {
      tags.push(`+${(h.model_upside_pct * 100).toFixed(0)}% PT`);
    } else if (rebalanceDeltaUsd != null && Math.abs(rebalanceDriftPct ?? 0) < 0.25 && Math.abs(rebalanceDeltaUsd) < 25) {
      tags.push("On Target");
    }
  }

  return {
    bucket,
    priority,
    label,
    tone,
    tags,
    reasons,
    rebalanceDeltaUsd,
    rebalanceDriftPct,
  };
}
