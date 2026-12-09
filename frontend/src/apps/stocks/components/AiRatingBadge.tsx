import React from "react";
import { Sparkles } from "lucide-react";
import { tierStyle } from "../utils/format";

interface Props {
  verdict?: string | null;
  conviction?: string | null;
  generatedAt?: string | null;
  compact?: boolean;
  showEmpty?: boolean;
}

const TIER_RANK: Record<string, number> = {
  "Strong Buy": 3,
  Buy: 2,
  "Hold / Watch": 1,
  Caution: 0,
  Avoid: 0,
};

export function hasQuantAiDivergence(
  quantTier?: string | null,
  aiVerdict?: string | null
): boolean {
  if (!quantTier || !aiVerdict) return false;
  const qRank = TIER_RANK[quantTier];
  const aRank = TIER_RANK[aiVerdict];
  if (qRank === undefined || aRank === undefined) return false;
  return Math.abs(qRank - aRank) >= 2;
}

export const AiRatingBadge: React.FC<Props> = ({
  verdict,
  conviction,
  generatedAt,
  compact = false,
  showEmpty = false,
}) => {
  if (!verdict) {
    return showEmpty ? <span className="text-xs text-slate-600">—</span> : null;
  }

  const convText = conviction ? conviction.trim() : "";
  const convShort = convText ? convText.charAt(0).toUpperCase() : "";
  const timeText = generatedAt
    ? ` · Updated ${new Date(generatedAt).toLocaleDateString()}`
    : "";
  const titleText = `AI Memo Verdict: ${verdict}${
    convText ? ` (${convText} Conviction)` : ""
  }${timeText}`;

  return (
    <span
      title={titleText}
      className={`inline-flex items-center gap-1 rounded border font-semibold whitespace-nowrap ${tierStyle(
        verdict
      )} ${
        compact ? "px-1.5 py-0.2 text-[9px] leading-tight" : "px-2 py-0.5 text-[10px]"
      }`}
    >
      <Sparkles className={compact ? "w-2.5 h-2.5 shrink-0" : "w-3 h-3 shrink-0"} />
      <span>
        {compact ? `AI ${verdict}` : `AI: ${verdict}`}
        {compact
          ? convShort
            ? ` · ${convShort}`
            : ""
          : convText
          ? ` · ${convText}`
          : ""}
      </span>
    </span>
  );
};
