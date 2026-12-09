import React from "react";
import { Newspaper } from "lucide-react";
import type { NewsItem } from "../types";

interface Props {
  symbol: string;
  news: NewsItem[];
  loading: boolean;
}

function relativeTime(iso?: string | null): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const diffMin = Math.max(1, Math.round((Date.now() - dt.getTime()) / 60000));
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.round(diffHr / 24);
  return `${diffDay}d ago`;
}

export const NewsTicker: React.FC<Props> = ({ symbol, news, loading }) => {
  if (loading && news.length === 0) {
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden flex items-center h-11">
        <div className="px-3.5 h-full bg-slate-900/95 border-r border-slate-800 flex items-center gap-2 shrink-0">
          <Newspaper className="w-3.5 h-3.5 text-cyan-400" />
          <span className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
            {symbol} News
          </span>
        </div>
        <div className="px-4 text-xs text-slate-400">Loading latest headlines...</div>
      </div>
    );
  }

  if (news.length === 0) return null;

  const durationSec = Math.max(30, news.length * 9);

  const renderGroup = (prefix: string) => (
    <div className="flex items-center gap-8 pr-8 shrink-0">
      {news.map((item, idx) => {
        const rel = relativeTime(item.published_at);
        return (
          <a
            key={`${prefix}-${idx}-${item.link}`}
            href={item.link}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-2 text-xs text-slate-200 hover:text-cyan-300 transition shrink-0"
          >
            <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] font-semibold text-slate-300">
              {item.publisher}
            </span>
            <span className="font-medium max-w-[420px] truncate">{item.title}</span>
            {rel && <span className="text-[10px] text-slate-500 tabular-nums">{rel}</span>}
          </a>
        );
      })}
    </div>
  );

  return (
    <div className="ticker-container bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden flex items-center h-11">
      <div className="px-3.5 h-full bg-slate-900/95 border-r border-slate-800 flex items-center gap-2 shrink-0 z-10">
        <Newspaper className="w-3.5 h-3.5 text-cyan-400" />
        <span className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">
          {symbol} News
        </span>
      </div>

      <div className="flex-1 overflow-hidden relative">
        <div
          className="animate-ticker"
          style={{ "--ticker-duration": `${durationSec}s` } as React.CSSProperties}
        >
          {renderGroup("a")}
          {renderGroup("b")}
        </div>
      </div>
    </div>
  );
};
