import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, Keyboard, Search, TrendingUp, X } from "lucide-react";
import type { PortfolioHoldingItem, StockSummary } from "../types";

interface Props {
  watchlist: StockSummary[];
  holdings?: PortfolioHoldingItem[];
  onNavigateHash: (hash: string) => void;
  onSelectStock: (symbol: string) => void;
}

interface JumpOption {
  id: string;
  kind: "view" | "ticker" | "direct";
  title: string;
  subtitle: string;
  badge?: string;
  action: () => void;
}

const ALPHA_VIEWS: Array<{ id: string; title: string; subtitle: string; hash: string; chord: string }> = [
  { id: "home", title: "Home", subtitle: "Alpha overview & daily pulse", hash: "#/home", chord: "g h" },
  { id: "portfolio", title: "Portfolio", subtitle: "Holdings, sleeves, risk & CSV tools", hash: "#/portfolio", chord: "g p" },
  { id: "screening", title: "Screening Room", subtitle: "GARP & technical screener table", hash: "#/screening", chord: "g s" },
  { id: "pt_builder", title: "Target Lock", subtitle: "Book PT ledger & calibration queue", hash: "#/pt-builder", chord: "g t" },
  { id: "prebuy", title: "Antechamber", subtitle: "Pre-buy staging & entry zones", hash: "#/prebuy", chord: "g a" },
  { id: "endgame", title: "Endgame", subtitle: "Retirement & withdrawal simulator", hash: "#/endgame", chord: "g e" },
  { id: "markets", title: "Market Pulse", subtitle: "Indices, futures, sentiment & tape", hash: "#/markets", chord: "g m" },
  { id: "heatmap", title: "S&P 500 Heatmap", subtitle: "Cap-weighted sector treemap & lenses", hash: "#/heatmap", chord: "" },
  { id: "macro", title: "Macro Horizon", subtitle: "Cycle quadrant & divergences", hash: "#/macro", chord: "" },
  { id: "news", title: "Media Coverage", subtitle: "Market news, SEC filings & YouTube", hash: "#/news", chord: "g n" },
  { id: "compare", title: "Comparison Tool", subtitle: "Side-by-side peer metrics", hash: "#/compare", chord: "" },
  { id: "academy", title: "Alpha Academy", subtitle: "Scoring formulas & equity guides", hash: "#/academy", chord: "" },
  { id: "agent", title: "Quant Agent", subtitle: "AI research & portfolio agent", hash: "#/stocks/agent", chord: "" },
  { id: "settings", title: "Scoring Settings", subtitle: "Pillar weights & investor playbook", hash: "#/settings", chord: "" },
];

const CHORD_MAP: Record<string, string> = {
  h: "#/home",
  p: "#/portfolio",
  s: "#/screening",
  t: "#/pt-builder",
  a: "#/prebuy",
  e: "#/endgame",
  m: "#/markets",
  n: "#/news",
};

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return true;
  if (target.isContentEditable) return true;
  return false;
}

export const AlphaCommandPalette: React.FC<Props> = ({
  watchlist,
  holdings = [],
  onNavigateHash,
  onSelectStock,
}) => {
  const [mode, setMode] = useState<"closed" | "jump" | "shortcuts">("closed");
  const [query, setQuery] = useState("");
  const [activeIdx, setActiveIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const chordArmedRef = useRef<number>(0);

  useEffect(() => {
    const onOpenJump = () => {
      setQuery("");
      setActiveIdx(0);
      setMode("jump");
    };
    const onOpenShortcuts = () => {
      setMode("shortcuts");
    };
    window.addEventListener("alpha:open-quick-jump", onOpenJump);
    window.addEventListener("alpha:open-shortcuts", onOpenShortcuts);
    return () => {
      window.removeEventListener("alpha:open-quick-jump", onOpenJump);
      window.removeEventListener("alpha:open-shortcuts", onOpenShortcuts);
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        setQuery("");
        setActiveIdx(0);
        setMode((m) => (m === "jump" ? "closed" : "jump"));
        return;
      }

      if (e.key === "Escape" && mode !== "closed") {
        e.preventDefault();
        setMode("closed");
        return;
      }

      if (isEditableTarget(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;

      if (e.key === "/") {
        e.preventDefault();
        setQuery("");
        setActiveIdx(0);
        setMode("jump");
        return;
      }

      if (e.key === "?") {
        e.preventDefault();
        setMode((m) => (m === "shortcuts" ? "closed" : "shortcuts"));
        return;
      }

      if (mode !== "closed") return;

      const low = e.key.toLowerCase();
      const now = Date.now();
      if (chordArmedRef.current > 0 && now - chordArmedRef.current < 900) {
        chordArmedRef.current = 0;
        const dest = CHORD_MAP[low];
        if (dest) {
          e.preventDefault();
          onNavigateHash(dest);
          return;
        }
      }
      if (low === "g") {
        chordArmedRef.current = now;
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mode, onNavigateHash]);

  useEffect(() => {
    if (mode !== "jump") return;
    const t = window.setTimeout(() => inputRef.current?.focus(), 15);
    return () => window.clearTimeout(t);
  }, [mode]);

  const holdingSet = useMemo(
    () => new Set(holdings.map((h) => h.symbol.toUpperCase())),
    [holdings]
  );

  const options = useMemo<JumpOption[]>(() => {
    const q = query.trim().toLowerCase();
    const qUpper = query.trim().toUpperCase();
    const out: JumpOption[] = [];

    const viewMatches = ALPHA_VIEWS.filter(
      (v) => !q || v.title.toLowerCase().includes(q) || v.subtitle.toLowerCase().includes(q)
    );
    for (const v of viewMatches) {
      out.push({
        id: `view:${v.id}`,
        kind: "view",
        title: v.title,
        subtitle: v.subtitle,
        badge: v.chord || undefined,
        action: () => {
          setMode("closed");
          onNavigateHash(v.hash);
        },
      });
    }

    const tickerSeen = new Set<string>();
    const tickerMatches = watchlist.filter((s) => {
      if (!q) return holdingSet.has(s.symbol.toUpperCase());
      return s.symbol.toLowerCase().includes(q) || (s.name || "").toLowerCase().includes(q);
    });
    tickerMatches.sort((a, b) => {
      const aHeld = holdingSet.has(a.symbol.toUpperCase()) ? 0 : 1;
      const bHeld = holdingSet.has(b.symbol.toUpperCase()) ? 0 : 1;
      if (aHeld !== bHeld) return aHeld - bHeld;
      const aPref = a.symbol.toLowerCase().startsWith(q) ? 0 : 1;
      const bPref = b.symbol.toLowerCase().startsWith(q) ? 0 : 1;
      return aPref - bPref || a.symbol.localeCompare(b.symbol);
    });

    for (const s of tickerMatches.slice(0, 10)) {
      tickerSeen.add(s.symbol.toUpperCase());
      out.push({
        id: `ticker:${s.symbol}`,
        kind: "ticker",
        title: s.symbol,
        subtitle: s.name || s.sector || "Stock Detail",
        badge: holdingSet.has(s.symbol.toUpperCase()) ? "HELD" : s.signal_tier || undefined,
        action: () => {
          setMode("closed");
          onSelectStock(s.symbol);
        },
      });
    }

    if (q && /^[A-Z][A-Z0-9.\-]{0,7}$/.test(qUpper) && !tickerSeen.has(qUpper)) {
      out.unshift({
        id: `direct:${qUpper}`,
        kind: "direct",
        title: `Open ${qUpper}`,
        subtitle: "Jump directly to Stock Detail",
        badge: "TICKER",
        action: () => {
          setMode("closed");
          onSelectStock(qUpper);
        },
      });
    }

    return out.slice(0, 16);
  }, [query, watchlist, holdingSet, onNavigateHash, onSelectStock]);

  useEffect(() => {
    setActiveIdx(0);
  }, [query, mode]);

  if (mode === "closed") return null;

  if (mode === "shortcuts") {
    const shortcuts = [
      { keys: "/ or Ctrl+J", label: "Open Quick Jump (tickers & views)" },
      { keys: "Ctrl+K", label: "Open Metis AI Quick-Bar" },
      { keys: "?", label: "Toggle this Keyboard Shortcuts sheet" },
      { keys: "Esc", label: "Close active modal, palette, or menu" },
      { keys: "g h", label: "Go to Home" },
      { keys: "g p", label: "Go to Portfolio" },
      { keys: "g s", label: "Go to Screening Room" },
      { keys: "g t", label: "Go to Target Lock" },
      { keys: "g a", label: "Go to Antechamber" },
      { keys: "g e", label: "Go to Endgame" },
      { keys: "g m", label: "Go to Market Pulse" },
      { keys: "g n", label: "Go to Media Coverage" },
    ];
    return (
      <div
        className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm"
        onClick={() => setMode("closed")}
      >
        <div
          className="w-full max-w-md rounded-2xl bg-[#0d1424] border border-slate-700 shadow-2xl overflow-hidden"
          onClick={(e) => e.stopPropagation()}
        >
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-bold text-slate-100">
              <Keyboard className="w-4 h-4 text-cyan-400" />
              Keyboard Shortcuts
            </div>
            <button
              type="button"
              onClick={() => setMode("closed")}
              className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
              aria-label="Close shortcuts"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="p-4 divide-y divide-slate-800/70 text-xs">
            {shortcuts.map((s) => (
              <div key={s.keys} className="flex items-center justify-between py-2 gap-3">
                <span className="text-slate-300">{s.label}</span>
                <kbd className="px-2 py-0.5 rounded bg-slate-950 border border-slate-700 font-mono text-[10.5px] text-cyan-300 shrink-0">
                  {s.keys}
                </kbd>
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] p-4 bg-black/75 backdrop-blur-sm"
      onClick={() => setMode("closed")}
    >
      <div
        className="w-full max-w-lg rounded-2xl bg-[#0d1424] border border-slate-700 shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-3.5 py-2.5 border-b border-slate-800 flex items-center gap-2.5">
          <Search className="w-4 h-4 text-cyan-400 shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActiveIdx((i) => Math.min(options.length - 1, i + 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActiveIdx((i) => Math.max(0, i - 1));
              } else if (e.key === "Enter" && options[activeIdx]) {
                e.preventDefault();
                options[activeIdx].action();
              }
            }}
            placeholder="Jump to a ticker (e.g. NVDA) or Alpha screen..."
            className="flex-1 bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
          />
          <kbd className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 font-mono text-[10px] text-slate-400">
            Esc
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-1.5 space-y-0.5">
          {options.length === 0 ? (
            <div className="py-6 text-center text-xs text-slate-500">No matching views or tickers.</div>
          ) : (
            options.map((opt, idx) => (
              <button
                key={opt.id}
                type="button"
                onMouseEnter={() => setActiveIdx(idx)}
                onClick={opt.action}
                className={`w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-left text-xs transition ${
                  idx === activeIdx
                    ? "bg-cyan-500/15 border border-cyan-500/35 text-slate-100"
                    : "border border-transparent text-slate-300 hover:bg-slate-800/70"
                }`}
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  {opt.kind === "view" ? (
                    <ArrowRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  ) : (
                    <TrendingUp className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                  )}
                  <div className="min-w-0">
                    <div className="font-semibold text-slate-100 truncate">{opt.title}</div>
                    <div className="text-[10.5px] text-slate-400 truncate">{opt.subtitle}</div>
                  </div>
                </div>
                {opt.badge && (
                  <kbd className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 font-mono text-[10px] text-slate-400 shrink-0">
                    {opt.badge}
                  </kbd>
                )}
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
