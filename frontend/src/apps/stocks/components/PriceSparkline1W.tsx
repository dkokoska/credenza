import React from "react";
import { fmtPrice } from "../utils/format";

interface Props {
  points?: number[] | null;
  changePct?: number | null;
  targetEntry?: number | null;
  width?: number;
  height?: number;
}

export const PriceSparkline1W: React.FC<Props> = ({
  points,
  changePct,
  targetEntry,
  width = 58,
  height = 18,
}) => {
  if (!points || points.length < 2) {
    return <span className="text-[10px] text-slate-600">—</span>;
  }

  const padX = 2;
  const padY = 2.5;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const flat = max - min < 1e-9;
  const span = flat ? 1 : max - min;
  const toY = (val: number) =>
    flat ? height / 2 : padY + (1 - (val - min) / span) * (height - padY * 2);
  const coords = points.map((p, i) => ({
    x: padX + (i / (points.length - 1)) * (width - padX * 2),
    y: toY(p),
  }));
  const poly = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
  const last = coords[coords.length - 1];
  const isUp = (changePct ?? points[points.length - 1] - points[0]) >= 0;
  const stroke = isUp ? "#10b981" : "#f43f5e";
  const showEntryLine =
    targetEntry != null && targetEntry > 0 && !flat && targetEntry >= min && targetEntry <= max;
  const entryY = showEntryLine ? toY(targetEntry) : 0;
  const title = `1W: ${fmtPrice(points[0])} → ${fmtPrice(points[points.length - 1])} | Low ${fmtPrice(
    min
  )} – High ${fmtPrice(max)}${
    targetEntry != null && targetEntry > 0 ? ` | Entry ${fmtPrice(targetEntry)}` : ""
  }`;

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="block ml-auto overflow-visible"
      aria-label="1-week price trend"
    >
      <title>{title}</title>
      {showEntryLine && (
        <line
          x1={padX}
          y1={entryY}
          x2={width - padX}
          y2={entryY}
          stroke="#22d3ee"
          strokeOpacity={0.45}
          strokeWidth={1}
          strokeDasharray="2 2"
        />
      )}
      <polyline
        fill="none"
        stroke={stroke}
        strokeWidth={1.5}
        strokeLinecap="round"
        strokeLinejoin="round"
        points={poly}
      />
      <circle cx={last.x} cy={last.y} r={2} fill={stroke} />
    </svg>
  );
};
