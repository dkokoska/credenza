import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  Clock,
  FileSpreadsheet,
  FlaskConical,
  GraduationCap,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Star,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  AcademyGuideItem,
  AcademyReferenceData,
  AcademyTickerLabResponse,
  PreBuyItem,
  PreBuyStage,
  StockSummary,
} from "../types";

export type AcademySubTab = "guides" | "lab" | "reference";

interface Props {
  stocks: StockSummary[];
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  refreshVersion?: number;
  initialSubTab?: AcademySubTab;
  initialSymbol?: string | null;
  initialGuideSlug?: string | null;
  openNonce?: number;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSelectStock: (symbol: string) => void;
}

const TRACK_OPTIONS = [
  "All",
  "Financial Statements",
  "Valuation & Ratios",
  "Balance Sheet & Risk",
  "Alpha Scoring & Signals",
  "Technicals & Entries",
  "Position Sizing & Catalysts",
];

function verdictPillClass(verdict: string): string {
  switch (verdict) {
    case "strong":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "caution":
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
    case "neutral":
      return "bg-cyan-500/15 border-cyan-500/35 text-cyan-200";
    default:
      return "bg-slate-800 border-slate-700 text-slate-400";
  }
}

export const AlphaAcademyPage: React.FC<Props> = ({
  stocks,
  ownedSymbols,
  prebuyMap,
  refreshVersion = 0,
  initialSubTab,
  initialSymbol,
  initialGuideSlug,
  openNonce = 0,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
}) => {
  const [subTab, setSubTab] = useState<AcademySubTab>(initialSubTab || "guides");

  // Playbook Guides state
  const [guides, setGuides] = useState<AcademyGuideItem[]>([]);
  const [guidesLoading, setGuidesLoading] = useState(true);
  const [levelFilter, setLevelFilter] = useState<"All" | "Foundations" | "Alpha Mastery">("All");
  const [trackFilter, setTrackFilter] = useState("All");
  const [searchQ, setSearchQ] = useState("");
  const [favOnly, setFavOnly] = useState(false);
  const [selectedGuide, setSelectedGuide] = useState<AcademyGuideItem | null>(null);
  const [showAiBuilder, setShowAiBuilder] = useState(false);
  const [aiTopic, setAiTopic] = useState("");
  const [aiTrack, setAiTrack] = useState("Valuation & Ratios");
  const [aiLevel, setAiLevel] = useState<"Foundations" | "Alpha Mastery">("Foundations");
  const [generatingGuide, setGeneratingGuide] = useState(false);
  const [guideError, setGuideError] = useState<string | null>(null);

  // Live Ticker Lab state
  const defaultSymbol = useMemo(() => {
    if (initialSymbol) return initialSymbol.toUpperCase();
    const equities = stocks.filter((s) => !s.is_benchmark);
    if (equities.length === 0) return "";
    const ownedFirst = equities.find((s) => ownedSymbols?.has(s.symbol));
    return (ownedFirst || equities[0]).symbol;
  }, [initialSymbol, stocks, ownedSymbols]);

  const [labSymbol, setLabSymbol] = useState<string>(defaultSymbol);
  const [labSearch, setLabSearch] = useState("");
  const [labData, setLabData] = useState<AcademyTickerLabResponse | null>(null);
  const [labLoading, setLabLoading] = useState(false);
  const [labError, setLabError] = useState<string | null>(null);
  const [walkthroughBusy, setWalkthroughBusy] = useState(false);

  // Cheat sheets state
  const [reference, setReference] = useState<AcademyReferenceData | null>(null);

  useEffect(() => {
    if (initialSubTab) setSubTab(initialSubTab);
    if (initialSymbol) setLabSymbol(initialSymbol.toUpperCase());
  }, [initialSubTab, initialSymbol, openNonce]);

  useEffect(() => {
    if (!labSymbol && defaultSymbol) {
      setLabSymbol(defaultSymbol);
    }
  }, [labSymbol, defaultSymbol]);

  const loadGuides = useCallback(async () => {
    setGuidesLoading(true);
    setGuideError(null);
    try {
      const list = await api.listAcademyGuides({
        level: levelFilter,
        track: trackFilter,
        q: searchQ,
        favorite_only: favOnly,
      });
      setGuides(list);
      if (initialGuideSlug) {
        const hit = list.find((g) => g.slug === initialGuideSlug);
        if (hit) setSelectedGuide(hit);
      }
    } catch (err) {
      setGuideError(err instanceof Error ? err.message : "Failed to load Academy guides");
    } finally {
      setGuidesLoading(false);
    }
  }, [levelFilter, trackFilter, searchQ, favOnly, initialGuideSlug]);

  useEffect(() => {
    void loadGuides();
  }, [loadGuides]);

  useEffect(() => {
    if (initialGuideSlug && guides.length > 0) {
      const hit = guides.find((g) => g.slug === initialGuideSlug);
      if (hit) setSelectedGuide(hit);
    }
  }, [initialGuideSlug, openNonce, guides]);

  useEffect(() => {
    api
      .getAcademyReference()
      .then(setReference)
      .catch(() => {});
  }, []);

  const loadTickerLab = useCallback(async (sym: string) => {
    if (!sym) return;
    setLabLoading(true);
    setLabError(null);
    try {
      const res = await api.getAcademyTickerLab(sym);
      setLabData(res);
    } catch (err) {
      setLabData(null);
      setLabError(err instanceof Error ? err.message : `Failed to load Ticker Lab for ${sym}`);
    } finally {
      setLabLoading(false);
    }
  }, []);

  useEffect(() => {
    if (subTab === "lab" && labSymbol) {
      void loadTickerLab(labSymbol);
    }
  }, [subTab, labSymbol, loadTickerLab]);

  const handleToggleFav = async (g: AcademyGuideItem, e?: React.MouseEvent) => {
    e?.stopPropagation();
    try {
      const updated = await api.updateAcademyGuide(g.id, { favorite: !g.favorite });
      setGuides((prev) => prev.map((it) => (it.id === g.id ? updated : it)));
      if (selectedGuide?.id === g.id) setSelectedGuide(updated);
    } catch {
      // non-fatal
    }
  };

  const handleDeleteGuide = async (g: AcademyGuideItem, e?: React.MouseEvent) => {
    e?.stopPropagation();
    if (g.is_builtin) return;
    try {
      await api.deleteAcademyGuide(g.id);
      setGuides((prev) => prev.filter((it) => it.id !== g.id));
      if (selectedGuide?.id === g.id) setSelectedGuide(null);
    } catch (err) {
      setGuideError(err instanceof Error ? err.message : "Failed to delete guide");
    }
  };

  const handleGenerateGuide = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!aiTopic.trim() || generatingGuide) return;
    setGeneratingGuide(true);
    setGuideError(null);
    try {
      const created = await api.generateAcademyGuide({
        topic: aiTopic.trim(),
        track: aiTrack,
        level: aiLevel,
      });
      setGuides((prev) => [created, ...prev]);
      setSelectedGuide(created);
      setAiTopic("");
      setShowAiBuilder(false);
    } catch (err) {
      setGuideError(err instanceof Error ? err.message : "AI guide generation failed");
    } finally {
      setGeneratingGuide(false);
    }
  };

  const handleGenerateWalkthrough = async (force = false) => {
    if (!labSymbol || walkthroughBusy) return;
    setWalkthroughBusy(true);
    setLabError(null);
    try {
      const wt = await api.generateAcademyWalkthrough(labSymbol, force);
      setLabData((prev) => (prev ? { ...prev, walkthrough: wt } : prev));
    } catch (err) {
      setLabError(err instanceof Error ? err.message : "Walk-through generation failed");
    } finally {
      setWalkthroughBusy(false);
    }
  };

  const openGuideBySlug = async (slug?: string) => {
    if (!slug) return;
    let found = guides.find((g) => g.slug === slug);
    if (!found) {
      try {
        const list = await api.listAcademyGuides({ metric_key: slug });
        if (list.length > 0) found = list[0];
      } catch {
        // ignore
      }
    }
    if (found) setSelectedGuide(found);
  };

  const tickerChoices = useMemo(() => {
    const q = labSearch.trim().toLowerCase();
    const eq = stocks.filter((s) => !s.is_benchmark);
    const filtered = q
      ? eq.filter(
          (s) =>
            s.symbol.toLowerCase().includes(q) || (s.name || "").toLowerCase().includes(q)
        )
      : eq;
    return filtered.slice(0, 12);
  }, [stocks, labSearch]);

  return (
    <div className="space-y-5">
      {/* Header & Unified Consolidation Tabs */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-cyan-500/15 border border-cyan-500/35 flex items-center justify-center text-cyan-300 shrink-0">
            <GraduationCap className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-base font-bold text-slate-100">Alpha Academy</h1>
            <p className="text-xs text-slate-400">
              Financial statements, valuation ratios, Alpha signal playbooks &amp; live ticker X-rays
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 bg-slate-950 border border-slate-800 rounded-xl p-1 text-xs">
          {(
            [
              ["guides", "Playbook Guides", <BookOpen className="w-3.5 h-3.5" />],
              ["lab", "Live Ticker Lab", <FlaskConical className="w-3.5 h-3.5" />],
              ["reference", "Cheat Sheets", <FileSpreadsheet className="w-3.5 h-3.5" />],
            ] as const
          ).map(([id, label, icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setSubTab(id)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold transition ${
                subTab === id
                  ? "bg-cyan-500/20 border border-cyan-500/40 text-cyan-200"
                  : "text-slate-400 hover:text-slate-200 border border-transparent"
              }`}
            >
              {icon}
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* TAB 1: PLAYBOOK GUIDES */}
      {subTab === "guides" && (
        <div className="space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2.5">
              <div className="flex flex-wrap items-center gap-1.5">
                {(["All", "Foundations", "Alpha Mastery"] as const).map((lvl) => (
                  <button
                    key={lvl}
                    type="button"
                    onClick={() => setLevelFilter(lvl)}
                    className={`px-3 py-1 rounded-lg text-xs font-semibold border transition ${
                      levelFilter === lvl
                        ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                        : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {lvl}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => setFavOnly((f) => !f)}
                  className={`inline-flex items-center gap-1 px-3 py-1 rounded-lg text-xs font-semibold border transition ${
                    favOnly
                      ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                      : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Star className={`w-3.5 h-3.5 ${favOnly ? "fill-amber-400 text-amber-400" : ""}`} />
                  Favorites
                </button>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={searchQ}
                    onChange={(e) => setSearchQ(e.target.value)}
                    placeholder="Search ratios, filings, setups..."
                    className="pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500 w-56"
                  />
                </div>
                <button
                  type="button"
                  onClick={() => setShowAiBuilder((v) => !v)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-500/20 hover:bg-indigo-500/30 border border-indigo-500/45 text-indigo-200 text-xs font-semibold transition"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  Generate Guide with AI
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              {TRACK_OPTIONS.map((tr) => (
                <button
                  key={tr}
                  type="button"
                  onClick={() => setTrackFilter(tr)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-medium border transition ${
                    trackFilter === tr
                      ? "bg-slate-800 border-slate-600 text-slate-100"
                      : "bg-slate-950/60 border-slate-800/80 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {tr}
                </button>
              ))}
            </div>

            {showAiBuilder && (
              <form
                onSubmit={(e) => void handleGenerateGuide(e)}
                className="pt-3 mt-2 border-t border-slate-800 grid grid-cols-1 md:grid-cols-12 gap-2.5 items-end"
              >
                <div className="md:col-span-5">
                  <label className="block text-[10.5px] font-semibold uppercase tracking-wider text-slate-400 mb-1">
                    Topic / Question
                  </label>
                  <input
                    type="text"
                    value={aiTopic}
                    onChange={(e) => setAiTopic(e.target.value)}
                    placeholder="e.g., ROIC vs. ROE for capital-heavy industrials"
                    className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-cyan-500"
                  />
                </div>
                <div className="md:col-span-3">
                  <label className="block text-[10.5px] font-semibold uppercase tracking-wider text-slate-400 mb-1">
                    Track
                  </label>
                  <select
                    value={aiTrack}
                    onChange={(e) => setAiTrack(e.target.value)}
                    className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100"
                  >
                    {TRACK_OPTIONS.filter((t) => t !== "All").map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="md:col-span-2">
                  <label className="block text-[10.5px] font-semibold uppercase tracking-wider text-slate-400 mb-1">
                    Level
                  </label>
                  <select
                    value={aiLevel}
                    onChange={(e) =>
                      setAiLevel(e.target.value as "Foundations" | "Alpha Mastery")
                    }
                    className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100"
                  >
                    <option value="Foundations">Foundations</option>
                    <option value="Alpha Mastery">Alpha Mastery</option>
                  </select>
                </div>
                <div className="md:col-span-2 flex gap-1.5">
                  <button
                    type="submit"
                    disabled={generatingGuide || aiTopic.trim().length < 3}
                    className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold disabled:opacity-45"
                  >
                    {generatingGuide ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <Plus className="w-3.5 h-3.5" />
                    )}
                    {generatingGuide ? "Drafting..." : "Create"}
                  </button>
                </div>
              </form>
            )}
          </div>

          {guideError && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {guideError}
            </div>
          )}

          {guidesLoading ? (
            <div className="py-12 flex items-center justify-center gap-2 text-xs text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
              Loading Academy curriculum...
            </div>
          ) : guides.length === 0 ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-400">
              No guides match this filter. Try clearing the search or generating a custom guide above.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
              {guides.map((g) => (
                <div
                  key={g.id}
                  onClick={() => setSelectedGuide(g)}
                  className="bg-[#0d1424] hover:bg-slate-900/80 border border-slate-800 hover:border-cyan-500/40 rounded-xl p-4 cursor-pointer transition flex flex-col justify-between gap-3"
                >
                  <div className="space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5 text-[10.5px]">
                        <span
                          className={`px-2 py-0.5 rounded font-semibold border ${
                            g.level === "Alpha Mastery"
                              ? "bg-indigo-500/15 border-indigo-500/35 text-indigo-200"
                              : "bg-cyan-500/15 border-cyan-500/35 text-cyan-200"
                          }`}
                        >
                          {g.level}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                          {g.track}
                        </span>
                        {!g.is_builtin && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 font-semibold">
                            AI Custom
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={(e) => void handleToggleFav(g, e)}
                          className="p-1 rounded hover:bg-slate-800 text-slate-400"
                          title={g.favorite ? "Remove favorite" : "Save to favorites"}
                        >
                          <Star
                            className={`w-3.5 h-3.5 ${
                              g.favorite ? "fill-amber-400 text-amber-400" : ""
                            }`}
                          />
                        </button>
                        {!g.is_builtin && (
                          <button
                            type="button"
                            onClick={(e) => void handleDeleteGuide(g, e)}
                            className="p-1 rounded hover:bg-rose-950/60 text-slate-500 hover:text-rose-300"
                            title="Delete custom guide"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>

                    <h3 className="text-sm font-bold text-slate-100 leading-snug">{g.title}</h3>
                    <p className="text-xs text-slate-400 leading-relaxed line-clamp-2">
                      {g.summary}
                    </p>
                  </div>

                  <div className="pt-2 border-t border-slate-800/70 flex items-center justify-between text-[11px] text-slate-400">
                    <span className="truncate font-mono text-cyan-300/90 max-w-[72%]">
                      {g.healthy_range || g.formula}
                    </span>
                    <span className="shrink-0">{g.steps.length} steps · {g.read_minutes}m</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: LIVE TICKER LAB */}
      {subTab === "lab" && (
        <div className="space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="relative flex-1 min-w-[220px] max-w-md">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={labSearch}
                  onChange={(e) => setLabSearch(e.target.value)}
                  placeholder="Pick any tracked ticker (e.g., APA, NVDA, MSFT)..."
                  className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-cyan-500"
                />
              </div>
              {labData && (
                <button
                  type="button"
                  onClick={() => onSelectStock(labData.symbol)}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-300 hover:underline"
                >
                  Open {labData.symbol} Full Terminal <ArrowUpRight className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {tickerChoices.map((s) => (
                <button
                  key={s.symbol}
                  type="button"
                  onClick={() => setLabSymbol(s.symbol)}
                  className={`px-2.5 py-1 rounded-lg border text-xs font-semibold transition ${
                    labSymbol === s.symbol
                      ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                      : "bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  {s.symbol}
                  {ownedSymbols?.has(s.symbol) && (
                    <span className="ml-1 text-[10px] text-emerald-400">●</span>
                  )}
                </button>
              ))}
            </div>
          </div>

          {labError && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {labError}
            </div>
          )}

          {labLoading ? (
            <div className="py-12 flex items-center justify-center gap-2 text-xs text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
              Running educational X-Ray on {labSymbol}...
            </div>
          ) : labData ? (
            <div className="space-y-4">
              {/* Stock Banner */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xl font-bold text-white">{labData.symbol}</span>
                    <span className="text-sm text-slate-300">{labData.name}</span>
                    {labData.sector && (
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-[11px] text-slate-300">
                        {labData.sector}
                      </span>
                    )}
                    {labData.signal_tier && (
                      <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[11px] font-semibold">
                        {labData.signal_tier}
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-400 mt-1 flex flex-wrap items-center gap-3 tabular-nums">
                    <span>
                      Price:{" "}
                      <strong className="text-slate-100">
                        {labData.price != null ? `$${labData.price.toFixed(2)}` : "—"}
                      </strong>
                    </span>
                    <span>Mkt Cap: {labData.market_cap}</span>
                    <span>
                      Alpha Score:{" "}
                      <strong className="text-cyan-300">
                        {labData.composite_score != null
                          ? `${labData.composite_score.toFixed(1)}/100`
                          : "—"}
                      </strong>
                    </span>
                  </div>
                </div>

                <button
                  type="button"
                  disabled={walkthroughBusy}
                  onClick={() => void handleGenerateWalkthrough(Boolean(labData.walkthrough))}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-500/20 hover:bg-indigo-500/30 border border-indigo-500/45 text-indigo-200 text-xs font-bold disabled:opacity-50 transition"
                >
                  {walkthroughBusy ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : labData.walkthrough ? (
                    <RefreshCw className="w-3.5 h-3.5" />
                  ) : (
                    <Sparkles className="w-3.5 h-3.5" />
                  )}
                  {walkthroughBusy
                    ? "Drafting Walk-Through..."
                    : labData.walkthrough
                    ? "Regenerate AI Walk-Through"
                    : "Generate AI Walk-Through"}
                </button>
              </div>

              {/* AI Walk-Through Card (when generated/cached) */}
              {labData.walkthrough && (
                <div className="bg-[#0d1424] border border-indigo-500/35 rounded-xl p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-300 flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5" />
                      AI Plain-English Walk-Through · {labData.symbol}
                    </span>
                    <span className="text-[11px] font-mono text-slate-400 inline-flex items-center gap-1.5">
                      {labData.walkthrough.generated_at && (
                        <>
                          <Clock className="w-3 h-3" />
                          <span>
                            {new Date(labData.walkthrough.generated_at).toLocaleString()}
                          </span>
                        </>
                      )}
                      {labData.walkthrough.model && <span>· {labData.walkthrough.model}</span>}
                    </span>
                  </div>
                  <h3 className="text-sm font-bold text-slate-100">
                    {labData.walkthrough.headline}
                  </h3>
                  <p className="text-xs text-slate-300 leading-relaxed">
                    {labData.walkthrough.plain_english_thesis}
                  </p>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs">
                    <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-1">
                      <div className="text-[10.5px] font-bold uppercase text-cyan-300">
                        Valuation Take
                      </div>
                      <p className="text-slate-300 leading-relaxed">
                        {labData.walkthrough.valuation_take}
                      </p>
                    </div>
                    <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-1">
                      <div className="text-[10.5px] font-bold uppercase text-emerald-300">
                        Balance Sheet Take
                      </div>
                      <p className="text-slate-300 leading-relaxed">
                        {labData.walkthrough.balance_sheet_take}
                      </p>
                    </div>
                    <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-1">
                      <div className="text-[10.5px] font-bold uppercase text-amber-300">
                        Timing &amp; Trend Take
                      </div>
                      <p className="text-slate-300 leading-relaxed">
                        {labData.walkthrough.technical_take}
                      </p>
                    </div>
                  </div>
                  {labData.walkthrough.key_questions.length > 0 && (
                    <div className="pt-1 text-xs text-slate-300">
                      <span className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">
                        Due Diligence Questions to Check Next:
                      </span>
                      <ul className="mt-1 space-y-1 list-disc list-inside text-slate-300">
                        {labData.walkthrough.key_questions.map((q, i) => (
                          <li key={i}>{q}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              {/* Green Lights & Watch-Outs */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                <div className="bg-[#0d1424] border border-emerald-500/30 rounded-xl p-4 space-y-2">
                  <div className="text-xs font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Educational Green Lights
                  </div>
                  {labData.green_lights.length > 0 ? (
                    <ul className="space-y-1.5 text-xs text-slate-300">
                      {labData.green_lights.map((gl, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0" />
                          <span>{gl}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-slate-500">No standout green lights flagged yet.</p>
                  )}
                </div>

                <div className="bg-[#0d1424] border border-amber-500/30 rounded-xl p-4 space-y-2">
                  <div className="text-xs font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5" />
                    Watch-Outs &amp; Risk Checks
                  </div>
                  {labData.watch_outs.length > 0 ? (
                    <ul className="space-y-1.5 text-xs text-slate-300">
                      {labData.watch_outs.map((wo, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0" />
                          <span>{wo}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-slate-500">No major quantitative red flags flagged.</p>
                  )}
                </div>
              </div>

              {/* 4 Deterministic X-Ray Sections */}
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-3.5">
                {labData.sections.map((sec) => (
                  <div
                    key={sec.id}
                    className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5"
                  >
                    <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                      {sec.title}
                    </h3>
                    <div className="divide-y divide-slate-800/80">
                      {sec.items.map((it) => (
                        <div key={it.key} className="py-2.5 first:pt-0 last:pb-0 space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <button
                              type="button"
                              onClick={() => void openGuideBySlug(it.guide_slug)}
                              className="text-xs font-semibold text-slate-100 hover:text-cyan-300 hover:underline text-left"
                            >
                              {it.label}
                            </button>
                            <div className="flex items-center gap-2 shrink-0">
                              <span className="font-mono text-xs font-bold text-slate-100 tabular-nums">
                                {it.display_value}
                              </span>
                              <span
                                className={`px-2 py-0.5 rounded border text-[10px] font-semibold uppercase ${verdictPillClass(
                                  it.verdict
                                )}`}
                              >
                                {it.verdict}
                              </span>
                            </div>
                          </div>
                          <p className="text-[11px] text-slate-400">{it.explanation}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-400">
              Select a tracked ticker above to inspect its numbers through an educational lens.
            </div>
          )}
        </div>
      )}

      {/* TAB 3: CHEAT SHEETS */}
      {subTab === "reference" && reference && (
        <div className="space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <h2 className="text-xs font-bold uppercase tracking-wider text-cyan-300">
              Valuation &amp; Risk Ratio Benchmarks (Click any row for full lesson)
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="text-[11px] uppercase text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="py-2 pr-3">Metric</th>
                    <th className="py-2 px-3">Formula</th>
                    <th className="py-2 px-3 text-emerald-300">Healthy Range</th>
                    <th className="py-2 pl-3 text-amber-300">Caution Zone</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {reference.ratio_benchmarks.map((rb) => (
                    <tr
                      key={rb.metric}
                      onClick={() => void openGuideBySlug(rb.guide_slug)}
                      className="hover:bg-slate-800/50 cursor-pointer transition"
                    >
                      <td className="py-2.5 pr-3 font-semibold text-cyan-200">{rb.metric}</td>
                      <td className="py-2.5 px-3 font-mono text-[11px] text-slate-300">
                        {rb.formula}
                      </td>
                      <td className="py-2.5 px-3 text-emerald-300">{rb.healthy}</td>
                      <td className="py-2.5 pl-3 text-amber-200/90">{rb.caution}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <h2 className="text-xs font-bold uppercase tracking-wider text-amber-300">
                SEC Filings Quick Decoder
              </h2>
              <div className="space-y-2.5">
                {reference.sec_forms.map((sf) => (
                  <div
                    key={sf.form}
                    onClick={() => void openGuideBySlug(sf.guide_slug)}
                    className="rounded-xl border border-slate-800 bg-slate-950/60 hover:border-cyan-500/40 p-3 cursor-pointer space-y-1 transition"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-slate-100">{sf.form}</span>
                      <span className="text-[10.5px] font-mono text-slate-400">{sf.cadence}</span>
                    </div>
                    <p className="text-xs text-slate-300">{sf.what_it_is}</p>
                    <p className="text-[11px] text-cyan-300/90">Check: {sf.where_to_look}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <h2 className="text-xs font-bold uppercase tracking-wider text-emerald-300">
                Alpha Signals &amp; Screening Dictionary
              </h2>
              <div className="space-y-2.5">
                {reference.alpha_signals.map((sig) => (
                  <div
                    key={sig.name}
                    onClick={() => void openGuideBySlug(sig.guide_slug)}
                    className="rounded-xl border border-slate-800 bg-slate-950/60 hover:border-cyan-500/40 p-3 cursor-pointer space-y-1 transition"
                  >
                    <div className="text-xs font-bold text-emerald-300">{sig.name}</div>
                    <p className="text-xs text-slate-300">{sig.meaning}</p>
                    <p className="text-[11px] text-slate-400">Playbook: {sig.how_to_use}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Guide Detail Reader Modal */}
      {selectedGuide && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4"
          onClick={() => setSelectedGuide(null)}
        >
          <div
            className="max-w-2xl w-full max-h-[88vh] bg-[#0d1424] border border-slate-700 rounded-2xl shadow-2xl flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <span className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 font-semibold">
                  {selectedGuide.level}
                </span>
                <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                  {selectedGuide.track}
                </span>
                <span className="text-slate-400">{selectedGuide.read_minutes} min read</span>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void handleToggleFav(selectedGuide)}
                  className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-800"
                  title="Favorite guide"
                >
                  <Star
                    className={`w-4 h-4 ${
                      selectedGuide.favorite ? "fill-amber-400 text-amber-400" : ""
                    }`}
                  />
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedGuide(null)}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              <div className="space-y-2">
                <h2 className="text-xl font-bold text-white leading-snug">
                  {selectedGuide.title}
                </h2>
                <p className="text-sm text-slate-300 leading-relaxed">{selectedGuide.summary}</p>
              </div>

              {(selectedGuide.formula || selectedGuide.healthy_range) && (
                <div className="rounded-xl border border-slate-800 bg-slate-950/80 p-3.5 space-y-2 text-xs">
                  {selectedGuide.formula && (
                    <div>
                      <span className="text-[10.5px] font-bold uppercase text-slate-400">
                        Formula / Framework
                      </span>
                      <div className="font-mono text-cyan-200 mt-0.5">
                        {selectedGuide.formula}
                      </div>
                    </div>
                  )}
                  {selectedGuide.healthy_range && (
                    <div className="pt-1.5 border-t border-slate-800/80">
                      <span className="text-[10.5px] font-bold uppercase text-slate-400">
                        Benchmarks
                      </span>
                      <div className="text-emerald-300 font-medium mt-0.5">
                        {selectedGuide.healthy_range}
                      </div>
                    </div>
                  )}
                </div>
              )}

              <div className="space-y-2">
                <div className="text-xs font-bold uppercase tracking-wider text-slate-300">
                  Step-by-Step Analysis
                </div>
                {selectedGuide.steps.map((st, i) => (
                  <div
                    key={i}
                    className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5 space-y-1"
                  >
                    <div className="text-xs font-bold text-slate-100">
                      {i + 1}. {st.title}
                    </div>
                    <p className="text-xs text-slate-300 leading-relaxed">{st.detail}</p>
                  </div>
                ))}
              </div>

              {selectedGuide.red_flags.length > 0 && (
                <div className="space-y-2">
                  <div className="text-xs font-bold uppercase tracking-wider text-amber-300">
                    Red Flags &amp; How to Avoid Them
                  </div>
                  {selectedGuide.red_flags.map((rf, i) => (
                    <div
                      key={i}
                      className="rounded-xl border border-amber-500/25 bg-amber-950/15 p-3.5 space-y-1 text-xs"
                    >
                      <div className="font-semibold text-amber-200">{rf.mistake}</div>
                      <div className="text-slate-300">Fix: {rf.fix}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
