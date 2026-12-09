import React from "react";

interface SentimentDeltas {
  d1?: number | null;
  d1w?: number | null;
  d1m?: number | null;
}

interface Props {
  score: number;
  sentiment: string;
  compact?: boolean;
  deltas?: SentimentDeltas;
}

export function sentimentTextColor(sentiment: string): string {
  switch (sentiment) {
    case "Extreme Fear":
      return "text-rose-500";
    case "Fear":
      return "text-orange-400";
    case "Neutral":
      return "text-amber-400";
    case "Greed":
      return "text-green-400";
    case "Extreme Greed":
      return "text-emerald-400";
    default:
      return "text-slate-300";
  }
}

export function sentimentBarColor(sentiment: string): string {
  switch (sentiment) {
    case "Extreme Fear":
      return "bg-rose-500";
    case "Fear":
      return "bg-orange-500";
    case "Neutral":
      return "bg-amber-400";
    case "Greed":
      return "bg-green-500";
    case "Extreme Greed":
      return "bg-emerald-500";
    default:
      return "bg-slate-500";
  }
}

function polarToCartesian(cx: number, cy: number, r: number, angleDeg: number) {
  const rad = (angleDeg * Math.PI) / 180;
  return {
    x: cx + r * Math.cos(rad),
    y: cy - r * Math.sin(rad),
  };
}

function describeArc(cx: number, cy: number, r: number, startDeg: number, endDeg: number): string {
  const start = polarToCartesian(cx, cy, r, startDeg);
  const end = polarToCartesian(cx, cy, r, endDeg);
  const largeArc = Math.abs(endDeg - startDeg) > 180 ? 1 : 0;
  return `M ${start.x.toFixed(2)} ${start.y.toFixed(2)} A ${r} ${r} 0 ${largeArc} 1 ${end.x.toFixed(2)} ${end.y.toFixed(2)}`;
}

function DeltaChip({ label, val }: { label: string; val?: number | null }) {
  if (val == null) return null;
  const cls =
    val > 0
      ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
      : val < 0
      ? "bg-rose-500/10 border-rose-500/30 text-rose-300"
      : "bg-slate-800/70 border-slate-700 text-slate-300";
  return (
    <span className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold tabular-nums ${cls}`}>
      {label} {val > 0 ? `+${val}` : val}
    </span>
  );
}

export const SentimentGauge: React.FC<Props> = ({
  score,
  sentiment,
  compact = false,
  deltas,
}) => {
  const clamped = Math.max(0, Math.min(100, score));
  const cx = 140;
  const cy = 128;
  const r = 94;

  // 5 equal segments from 180 deg (left, score 0) to 0 deg (right, score 100)
  const segments = [
    { start: 180, end: 144, color: "#ef4444" }, // Extreme Fear
    { start: 144, end: 108, color: "#f97316" }, // Fear
    { start: 108, end: 72, color: "#eab308" }, // Neutral
    { start: 72, end: 36, color: "#22c55e" }, // Greed
    { start: 36, end: 0, color: "#10b981" }, // Extreme Greed
  ];

  const needleAngle = 180 - (clamped / 100) * 180;
  const tip = polarToCartesian(cx, cy, r - 18, needleAngle);

  const hasDeltas =
    deltas && (deltas.d1 != null || deltas.d1w != null || deltas.d1m != null);

  return (
    <div
      className={`bg-[#0d1424] border border-slate-800 rounded-xl w-full h-full flex flex-col items-center justify-between ${
        compact ? "p-4" : "p-6"
      }`}
    >
      <div className="flex flex-col items-center w-full">
        <svg
          viewBox="0 0 280 150"
          className={`${compact ? "w-44" : "w-64"} h-auto overflow-visible`}
        >
          {segments.map((seg, i) => (
            <path
              key={i}
              d={describeArc(cx, cy, r, seg.start, seg.end)}
              fill="none"
              stroke={seg.color}
              strokeWidth={compact ? 17 : 18}
              strokeLinecap={i === 0 || i === segments.length - 1 ? "round" : "butt"}
            />
          ))}

          {/* Needle */}
          <line
            x1={cx}
            y1={cy}
            x2={tip.x}
            y2={tip.y}
            stroke="#f8fafc"
            strokeWidth={3}
            strokeLinecap="round"
          />
          <circle cx={cx} cy={cy} r={6} fill="#0d1424" stroke="#f8fafc" strokeWidth={3} />
        </svg>

        <div className={`text-center ${compact ? "-mt-2.5" : "-mt-3"} space-y-0.5`}>
          <div
            className={`${compact ? "text-3xl" : "text-4xl"} font-bold tabular-nums ${sentimentTextColor(
              sentiment
            )}`}
          >
            {clamped}
          </div>
          <div className={`${compact ? "text-xs" : "text-sm"} font-semibold ${sentimentTextColor(sentiment)}`}>
            {sentiment}
          </div>
        </div>

        {hasDeltas && (
          <div className="flex flex-wrap items-center justify-center gap-1.5 mt-2">
            <DeltaChip label="1D" val={deltas?.d1} />
            <DeltaChip label="1W" val={deltas?.d1w} />
            <DeltaChip label="1M" val={deltas?.d1m} />
          </div>
        )}
      </div>

      <div
        className={`w-full border-t border-slate-800 flex items-center justify-between font-medium ${
          compact ? "mt-3 pt-2 text-[9px]" : "mt-5 pt-3 text-[10px]"
        }`}
      >
        <span className="text-rose-400">Extreme Fear</span>
        <span className="text-orange-400">Fear</span>
        <span className="text-amber-400">Neutral</span>
        <span className="text-green-400">Greed</span>
        <span className="text-emerald-400">Extreme Greed</span>
      </div>
    </div>
  );
};
