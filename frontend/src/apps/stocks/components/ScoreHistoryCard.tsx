import React from "react";
import { TrendingUp } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ScoreHistoryPoint } from "../types";
import { scoreTextColor } from "../utils/format";

interface Props {
  history: ScoreHistoryPoint[];
}

export const ScoreHistoryCard: React.FC<Props> = ({ history }) => {
  const latest = history.length > 0 ? history[history.length - 1] : null;
  const first = history.length > 1 ? history[0] : null;
  const delta = latest && first ? Number((latest.composite_score - first.composite_score).toFixed(1)) : null;
  const hasModelTargets = history.some((h) => h.model_base_target != null && h.model_base_target > 0);

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <TrendingUp className="w-4 h-4 text-cyan-400" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Buy Score History</h3>
            <p className="text-[11px] text-slate-400">
              Daily Composite Score vs. Price trajectory
            </p>
          </div>
        </div>

        {delta !== null && (
          <span
            className={`text-xs font-bold tabular-nums px-2 py-0.5 rounded ${
              delta >= 0
                ? "bg-emerald-500/15 text-emerald-400"
                : "bg-rose-500/15 text-rose-400"
            }`}
          >
            {delta >= 0 ? `▲ +${delta.toFixed(1)}` : `▼ ${delta.toFixed(1)}`} pts
          </span>
        )}
      </div>

      {history.length < 2 ? (
        <div className="py-8 text-center text-xs text-slate-400 border border-dashed border-slate-800 rounded-lg space-y-1">
          {latest ? (
            <>
              <div>
                Current snapshot ({latest.date}):{" "}
                <span className={`font-bold tabular-nums ${scoreTextColor(latest.composite_score)}`}>
                  {latest.composite_score.toFixed(1)}
                </span>
              </div>
              <div className="text-[11px] text-slate-500">
                Score trend chart builds automatically as daily refreshes record new snapshots.
              </div>
            </>
          ) : (
            <div>No score snapshots recorded yet.</div>
          )}
        </div>
      ) : (
        <div className="h-48 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={history} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
              <XAxis dataKey="date" stroke="#64748b" fontSize={10} />
              <YAxis yAxisId="score" domain={[0, 100]} stroke="#22d3ee" fontSize={10} />
              <YAxis yAxisId="price" orientation="right" domain={["auto", "auto"]} stroke="#10b981" fontSize={10} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  border: "1px solid #334155",
                  borderRadius: "8px",
                  fontSize: "12px",
                }}
              />
              <Legend wrapperStyle={{ fontSize: "11px" }} />
              <Line
                yAxisId="score"
                type="monotone"
                dataKey="composite_score"
                name="Buy Score"
                stroke="#22d3ee"
                strokeWidth={2}
                dot={{ r: 3 }}
                isAnimationActive={false}
              />
              <Line
                yAxisId="price"
                type="monotone"
                dataKey="price"
                name="Price ($)"
                stroke="#10b981"
                strokeWidth={2}
                dot={{ r: 3 }}
                isAnimationActive={false}
              />
              {hasModelTargets && (
                <Line
                  yAxisId="price"
                  type="monotone"
                  dataKey="model_base_target"
                  name="Model Base ($)"
                  stroke="#818cf8"
                  strokeDasharray="4 4"
                  strokeWidth={1.5}
                  dot={false}
                  connectNulls
                  isAnimationActive={false}
                />
              )}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};
