import React from "react";

interface Props {
  score?: number | null;
  signal?: string;
  archetypes?: string[];
  reasons?: string[];
  showNeutral?: boolean;
  compact?: boolean;
}

const ARCHETYPE_LABELS: Record<string, string> = {
  skill_jump: "Skill Jump",
  unlucky: "Unlucky",
  tools_stuff: "Tools/Stuff",
  deep_stash: "DC Stash",
};

export const BreakoutBadge: React.FC<Props> = ({
  score,
  signal,
  archetypes = [],
  reasons = [],
  showNeutral = false,
  compact = false,
}) => {
  if (score === null || score === undefined) {
    return showNeutral ? <span className="text-slate-600">—</span> : null;
  }

  const isBuy = signal === "Buy Low";
  const isSell = signal === "Sell High";
  if (!isBuy && !isSell && !showNeutral) return null;

  const archText = archetypes.map((a) => ARCHETYPE_LABELS[a] || a).join(", ");
  const reasonText = reasons.join(" · ");
  const tooltip = [
    `${signal || "Neutral"} (${score > 0 ? `+${score}` : score})`,
    archText ? `Archetypes: ${archText}` : "",
    reasonText ? `Signals: ${reasonText}` : "",
  ]
    .filter(Boolean)
    .join(" | ");

  if (!isBuy && !isSell) {
    return (
      <span
        title={tooltip}
        className="text-[11px] tabular-nums text-slate-400 font-medium"
      >
        {score > 0 ? `+${score}` : score}
      </span>
    );
  }

  const cls = isBuy
    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
    : "bg-rose-500/15 border-rose-500/40 text-rose-300";

  const label = compact
    ? `${isBuy ? "↑" : "↓"}${score > 0 ? `+${score}` : score}`
    : `${isBuy ? "Buy" : "Risk"} ${score > 0 ? `+${score}` : score}`;

  return (
    <span
      title={tooltip}
      className={`inline-flex items-center px-1.5 py-0.2 rounded border text-[10px] font-bold tabular-nums shrink-0 ${cls}`}
    >
      {label}
    </span>
  );
};
