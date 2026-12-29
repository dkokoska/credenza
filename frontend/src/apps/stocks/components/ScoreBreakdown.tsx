import React from "react";
import {
  Bar,
  BarChart,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { StockSummary } from "../types";
import { scoreTextColor } from "../utils/format";
import { InfoTooltip } from "./InfoTooltip";

interface Props {
  stock: StockSummary;
}

export const ScoreBreakdown: React.FC<Props> = ({ stock }) => {
  const pillars = [
    { name: "Valuation", score: stock.valuation_score ?? 50 },
    { name: "Growth", score: stock.growth_score ?? 50 },
    { name: "Health", score: stock.health_score ?? 50 },
    { name: "Technical", score: stock.technical_score ?? 50 },
  ];

  const barFill = (s: number) => {
    if (s >= 80) return "#10b981";
    if (s >= 65) return "#22d3ee";
    if (s >= 45) return "#f59e0b";
    return "#f43f5e";
  };

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-slate-100">
            <InfoTooltip term="four_pillars" showIcon>
              Quantitative Score Breakdown
            </InfoTooltip>
          </h3>
          <p className="text-xs text-slate-400">
            4-pillar Balanced GARP + Technical Entry scoring model
          </p>
        </div>
        <div className={`text-2xl font-bold tabular-nums ${scoreTextColor(stock.composite_score)}`}>
          <InfoTooltip term="composite_score" className="border-b-0">
            {stock.composite_score?.toFixed(1) ?? "—"}
          </InfoTooltip>{" "}
          <span className="text-xs text-slate-500">/ 100</span>
        </div>
      </div>

      <div className="h-44 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={pillars} layout="vertical" margin={{ left: 10, right: 20, top: 4, bottom: 4 }}>
            <XAxis type="number" domain={[0, 100]} stroke="#64748b" fontSize={11} />
            <YAxis type="category" dataKey="name" stroke="#cbd5e1" fontSize={12} width={75} />
            <Tooltip
              contentStyle={{
                backgroundColor: "#0f172a",
                border: "1px solid #334155",
                borderRadius: "8px",
                fontSize: "12px",
              }}
            />
            <Bar dataKey="score" radius={[0, 4, 4, 0]} barSize={20}>
              {pillars.map((p) => (
                <Cell key={p.name} fill={barFill(p.score)} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs text-left">
          <thead>
            <tr className="border-b border-slate-800 text-slate-400 uppercase text-[10px]">
              <th className="py-2 pr-3">Pillar</th>
              <th className="py-2 pr-3">Metric</th>
              <th className="py-2 pr-3">Value</th>
              <th className="py-2 pr-3 text-right">Sub-Score</th>
              <th className="py-2 text-right">Pillar Wt</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {stock.score_breakdown.map((item) => (
              <tr key={`${item.pillar}-${item.metric}`} className="hover:bg-slate-800/40">
                <td className="py-2 pr-3 text-slate-400">{item.pillar}</td>
                <td className="py-2 pr-3 font-medium text-slate-200">{item.label}</td>
                <td className="py-2 pr-3 tabular-nums text-slate-300">{item.display_value}</td>
                <td className={`py-2 pr-3 text-right font-semibold tabular-nums ${scoreTextColor(item.sub_score)}`}>
                  {item.sub_score.toFixed(1)}
                </td>
                <td className="py-2 text-right tabular-nums text-slate-400">
                  {item.weight_in_pillar.toFixed(0)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
