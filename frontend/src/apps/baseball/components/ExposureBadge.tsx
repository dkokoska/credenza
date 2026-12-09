import React from "react";

interface Props {
  exposureCount?: number;
  totalDrafts?: number;
  exposurePct?: number;
  ownedDraftNames?: string[];
  showSingle?: boolean;
}

export const ExposureBadge: React.FC<Props> = ({
  exposureCount = 0,
  totalDrafts = 0,
  exposurePct = 0,
  ownedDraftNames = [],
  showSingle = false,
}) => {
  if (!exposureCount || totalDrafts === 0) return null;
  if (totalDrafts < 2 && !showSingle) return null;

  const pct = Math.round(exposurePct);
  const cls =
    pct >= 50
      ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
      : pct >= 25
      ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
      : "bg-cyan-500/15 border-cyan-500/35 text-cyan-300";

  const tip =
    ownedDraftNames.length > 0
      ? `Owned in ${exposureCount}/${totalDrafts} DC drafts (${pct}%): ${ownedDraftNames.join(", ")}`
      : `Owned in ${exposureCount}/${totalDrafts} DC drafts (${pct}%)`;

  return (
    <span
      title={tip}
      className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-bold tabular-nums shrink-0 ${cls}`}
    >
      {exposureCount}/{totalDrafts} · {pct}%
    </span>
  );
};
