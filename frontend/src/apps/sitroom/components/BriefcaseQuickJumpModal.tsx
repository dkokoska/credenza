import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Bot,
  Crosshair,
  FolderOpen,
  Globe2,
  Newspaper,
  Radar,
  Search,
  ShieldAlert,
  Video,
  Wrench,
  X,
} from "lucide-react";
import { THEATER_LABELS, sitroomApi } from "../api";
import type { CaseSummary, SitRoomArticle, TheaterSummary } from "../types";

interface JumpItem {
  id: string;
  group: "Navigate" | "Theaters" | "Dossiers" | "Dispatches";
  title: string;
  subtitle: string;
  hash?: string;
  url?: string;
  icon: React.ReactNode;
}

const STATIC_NAV: JumpItem[] = [
  { id: "nav-map", group: "Navigate", title: "Command Map", subtitle: "Tactical Leaflet map & overlays · g m", hash: "#/sitroom/map", icon: <Globe2 className="w-3.5 h-3.5 text-rose-400" /> },
  { id: "nav-desk", group: "Navigate", title: "Situation Desk", subtitle: "Global brief & convergence · g d", hash: "#/sitroom/desk", icon: <Radar className="w-3.5 h-3.5 text-amber-400" /> },
  { id: "nav-dossiers", group: "Navigate", title: "Investigation Dossiers", subtitle: "Pinned evidence & AI case briefs · g c", hash: "#/sitroom/desk?tab=dossiers", icon: <FolderOpen className="w-3.5 h-3.5 text-rose-300" /> },
  { id: "nav-theaters", group: "Navigate", title: "Active Theaters", subtitle: "Theater SitReps & odds · g t", hash: "#/sitroom/theaters", icon: <Crosshair className="w-3.5 h-3.5 text-cyan-400" /> },
  { id: "nav-domestic", group: "Navigate", title: "Homeland Watch", subtitle: "U.S. ground truth & NWS alerts · g h", hash: "#/sitroom/domestic", icon: <ShieldAlert className="w-3.5 h-3.5 text-emerald-400" /> },
  { id: "nav-news", group: "Navigate", title: "OSINT Wire", subtitle: "RSS feeds & cluster briefs · g n", hash: "#/sitroom/news", icon: <Newspaper className="w-3.5 h-3.5 text-sky-400" /> },
  { id: "nav-video", group: "Navigate", title: "Video Briefings", subtitle: "YouTube feeds & AI summaries · g v", hash: "#/sitroom/video", icon: <Video className="w-3.5 h-3.5 text-violet-400" /> },
  { id: "nav-agent", group: "Navigate", title: "Whisper Agent", subtitle: "Tool-grounded OSINT analyst · g w", hash: "#/sitroom/agent", icon: <Bot className="w-3.5 h-3.5 text-rose-400" /> },
  { id: "nav-system", group: "Navigate", title: "System Settings", subtitle: "AI models, keys, theme, backups · g s", hash: "#/system", icon: <Wrench className="w-3.5 h-3.5 text-slate-300" /> },
];

interface Props {
  open: boolean;
  onClose: () => void;
  onNavigateHash: (hash: string) => void;
}

export const BriefcaseQuickJumpModal: React.FC<Props> = ({ open, onClose, onNavigateHash }) => {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [theaters, setTheaters] = useState<TheaterSummary[]>([]);
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [articles, setArticles] = useState<SitRoomArticle[]>([]);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActiveIndex(0);
    window.setTimeout(() => inputRef.current?.focus(), 20);
    Promise.all([
      sitroomApi.getTheaters(false).catch(() => []),
      sitroomApi.listCases("all").catch(() => []),
      sitroomApi.getNews({ theater: "global" }).catch(() => ({ articles: [] })),
    ]).then(([th, cs, nw]) => {
      setTheaters(Array.isArray(th) ? th : []);
      setCases(Array.isArray(cs) ? cs : []);
      setArticles(Array.isArray(nw?.articles) ? nw.articles : []);
    });
  }, [open]);

  const items = useMemo<JumpItem[]>(() => {
    const out: JumpItem[] = [...STATIC_NAV];
    for (const t of theaters) {
      out.push({
        id: `th-${t.id}`,
        group: "Theaters",
        title: t.name,
        subtitle: `${t.alert_level} · Score ${t.escalation_score}/100 · ${t.events_24h} events/24h`,
        hash: `#/sitroom/theaters?theater=${encodeURIComponent(t.id)}`,
        icon: <Crosshair className="w-3.5 h-3.5 text-amber-400" />,
      });
    }
    for (const c of cases) {
      out.push({
        id: `case-${c.id}`,
        group: "Dossiers",
        title: c.title,
        subtitle: `${c.status.toUpperCase()} · ${THEATER_LABELS[c.theater] || c.theater} · ${c.item_count} pinned`,
        hash: `#/sitroom/desk?tab=dossiers&case=${c.id}`,
        icon: <FolderOpen className="w-3.5 h-3.5 text-rose-400" />,
      });
    }
    for (const a of articles.slice(0, 12)) {
      out.push({
        id: `art-${a.id}`,
        group: "Dispatches",
        title: a.title,
        subtitle: `${a.publisher} · ${THEATER_LABELS[a.theater] || a.theater} · ${a.severity}`,
        hash: `#/sitroom/news?theater=${encodeURIComponent(a.theater || "global")}`,
        icon: <Newspaper className="w-3.5 h-3.5 text-slate-400" />,
      });
    }
    const q = query.trim().toLowerCase();
    if (!q) return out.slice(0, 18);
    return out
      .filter(
        (it) =>
          it.title.toLowerCase().includes(q) ||
          it.subtitle.toLowerCase().includes(q) ||
          it.group.toLowerCase().includes(q)
      )
      .slice(0, 20);
  }, [theaters, cases, articles, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!open) return null;

  const activate = (item: JumpItem | undefined) => {
    if (!item) return;
    if (item.hash) {
      onNavigateHash(item.hash);
    } else if (item.url) {
      window.open(item.url, "_blank", "noopener,noreferrer");
    }
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4 bg-black/70 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Quick Jump"
        className="w-full max-w-xl rounded-2xl bg-[#0d1424] border border-slate-700/90 shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 px-4 py-3 border-b border-slate-800">
          <Search className="w-4 h-4 text-rose-400 shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                onClose();
              } else if (e.key === "ArrowDown") {
                e.preventDefault();
                setActiveIndex((i) => (items.length ? (i + 1) % items.length : 0));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActiveIndex((i) => (items.length ? (i - 1 + items.length) % items.length : 0));
              } else if (e.key === "Enter") {
                e.preventDefault();
                activate(items[activeIndex]);
              }
            }}
            placeholder="Jump to view, theater, dossier, or dispatch..."
            className="flex-1 bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
          />
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-md text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            aria-label="Close Quick Jump"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="max-h-[55vh] overflow-y-auto p-2 space-y-0.5">
          {items.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-500">No matches for "{query}"</div>
          ) : (
            items.map((item, idx) => {
              const selected = idx === activeIndex;
              return (
                <button
                  key={item.id}
                  type="button"
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => activate(item)}
                  className={`w-full flex items-center gap-3 px-3 py-2 rounded-lg text-left transition ${
                    selected ? "bg-rose-500/15 border border-rose-500/35" : "border border-transparent hover:bg-slate-800/60"
                  }`}
                >
                  <span className="shrink-0">{item.icon}</span>
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold text-slate-100 truncate">{item.title}</div>
                    <div className="text-[10.5px] text-slate-400 truncate">{item.subtitle}</div>
                  </div>
                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[9.5px] uppercase tracking-wider text-slate-400 shrink-0">
                    {item.group}
                  </span>
                </button>
              );
            })
          )}
        </div>

        <div className="px-4 py-2 border-t border-slate-800 bg-slate-950/60 flex items-center justify-between text-[10px] text-slate-500">
          <span>↑↓ Navigate · Enter Open · Esc Close</span>
          <span className="font-mono">Ctrl+J / /</span>
        </div>
      </div>
    </div>
  );
};
