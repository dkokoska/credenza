import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Cpu, ExternalLink, Flame, Layers, Loader2, Newspaper, Plus, RefreshCw, Rss, Search, ShieldCheck, Sparkles, Youtube } from "lucide-react";

const VideoBriefingsPage = React.lazy(() =>
  import("./VideoBriefingsPage").then((m) => ({ default: m.VideoBriefingsPage }))
);
import {
  CATEGORY_LABELS,
  THEATER_LABELS,
  formatRelativeTime,
  severityBadgeStyle,
  sitroomApi,
} from "../api";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { DeepReadModal } from "../../../core/components/DeepReadModal";
import { PinToCaseButton } from "../components/PinToCaseButton";
import type { ClusterBriefResponse, LocalOsintTriageResponse, NewsResponse, SitRoomArticle } from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  activeTheater?: string;
  onChangeTheater?: (theaterId: string) => void;
  onNavigateHash?: (hash: string) => void;
  refresh: SitRoomRefreshHandle;
  initialSubTab?: "wire" | "video";
}

const STOP_WORDS = new Set([
  "that", "this", "with", "from", "have", "will", "into", "over", "after",
  "about", "amid", "near", "more", "says", "said", "their", "they", "were",
  "been", "what", "when", "than", "then", "also", "some", "most", "could",
  "would", "should", "against", "between", "under", "during", "report", "reports",
]);

function tokenizeTitle(title: string): Set<string> {
  const words = title.toLowerCase().replace(/[^a-z0-9\s]/g, " ").split(/\s+/);
  const out = new Set<string>();
  for (const w of words) {
    if (w.length >= 3 && !STOP_WORDS.has(w)) out.add(w);
  }
  return out;
}

function sharedTokenCount(a: Set<string>, b: Set<string>): number {
  let inter = 0;
  for (const t of a) {
    if (b.has(t)) inter += 1;
  }
  return inter;
}

function jaccardSimilarity(a: Set<string>, b: Set<string>): number {
  if (a.size === 0 || b.size === 0) return 0;
  let inter = 0;
  for (const t of a) {
    if (b.has(t)) inter += 1;
  }
  return inter / (a.size + b.size - inter);
}

interface ArticleCluster {
  lead: SitRoomArticle;
  similar: SitRoomArticle[];
}

export const OsintNewsPage: React.FC<Props> = ({ activeTheater, onChangeTheater, onNavigateHash, refresh, initialSubTab }) => {
  const initialTheater = activeTheater && activeTheater !== "global" ? activeTheater : "all";
  const [theater, setTheater] = useState(initialTheater);
  const [subTab, setSubTab] = useState<"wire" | "video">(initialSubTab ?? "wire");

  useEffect(() => {
    if (initialSubTab) {
      setSubTab(initialSubTab);
    }
  }, [initialSubTab]);
  const [category, setCategory] = useState("all");
  const [query, setQuery] = useState("");
  const [groupDuplicates, setGroupDuplicates] = useState(true);
  const [corroboratedOnly, setCorroboratedOnly] = useState(false);
  const [expandedClusters, setExpandedClusters] = useState<Record<string, boolean>>({});
  const [clusterBriefs, setClusterBriefs] = useState<Record<string, ClusterBriefResponse>>({});
  const [clusterBusy, setClusterBusy] = useState<Record<string, boolean>>({});
  const [data, setData] = useState<NewsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [triage, setTriage] = useState<LocalOsintTriageResponse | null>(null);
  const [triageLoading, setTriageLoading] = useState(false);
  const [triageErr, setTriageErr] = useState<string | null>(null);
  const [triageOpen, setTriageOpen] = useState(true);
  const [trackedNotice, setTrackedNotice] = useState<string | null>(null);
  const [deepReadTarget, setDeepReadTarget] = useState<{ url: string; title: string } | null>(null);
  const prevRevisionRef = useRef(refresh.revision);

  const loadNews = useCallback(
    async (silent = false) => {
      if (!silent) {
        setLoading(true);
      }
      try {
        const res = await sitroomApi.getNews({ theater, category, force: false });
        setData(res);
        if (res.cluster_briefs && Object.keys(res.cluster_briefs).length > 0) {
          setClusterBriefs((prev) => ({ ...res.cluster_briefs, ...prev }));
        }
      } finally {
        if (!silent) {
          setLoading(false);
        }
      }
    },
    [theater, category]
  );

  useEffect(() => {
    if (!activeTheater) return;
    const mapped = activeTheater === "global" ? "all" : activeTheater;
    setTheater(mapped);
  }, [activeTheater]);

  useEffect(() => {
    void loadNews(false);
  }, [loadNews]);

  useEffect(() => {
    sitroomApi
      .getLocalTriage()
      .then((res) => {
        if (res.triage) setTriage(res.triage);
      })
      .catch(() => {});
  }, []);

  const handleRunLocalTriage = async () => {
    setTriageLoading(true);
    setTriageErr(null);
    setTriageOpen(true);
    try {
      const res = await sitroomApi.runLocalTriage(true);
      setTriage(res);
    } catch (err) {
      setTriageErr(err instanceof Error ? err.message : "Local OSINT triage failed");
    } finally {
      setTriageLoading(false);
    }
  };

  useEffect(() => {
    if (refresh.revision > prevRevisionRef.current) {
      prevRevisionRef.current = refresh.revision;
      void loadNews(true);
    }
  }, [refresh.revision, loadNews]);

  const filteredArticles = useMemo(() => {
    const raw = data?.articles ?? [];
    const q = query.trim().toLowerCase();
    if (!q) return raw;
    return raw.filter((art) =>
      `${art.title} ${art.summary ?? ""} ${art.publisher} ${art.location_name ?? ""}`
        .toLowerCase()
        .includes(q)
    );
  }, [data?.articles, query]);

  const clusteredArticles = useMemo<ArticleCluster[]>(() => {
    if (!groupDuplicates) {
      return filteredArticles.map((lead) => ({ lead, similar: [] }));
    }
    const clusters: Array<{ lead: SitRoomArticle; tokens: Set<string>; similar: SitRoomArticle[] }> = [];
    for (const art of filteredArticles) {
      const tokens = tokenizeTitle(art.title);
      let matched = false;
      for (const cl of clusters) {
        if (cl.lead.theater !== art.theater) continue;
        const j = jaccardSimilarity(cl.tokens, tokens);
        const shared = sharedTokenCount(cl.tokens, tokens);
        const sameLoc = Boolean(
          cl.lead.location_name &&
          art.location_name &&
          cl.lead.location_name.toLowerCase() === art.location_name.toLowerCase()
        );
        if (j >= 0.36 || shared >= 3 || (sameLoc && shared >= 2)) {
          cl.similar.push(art);
          matched = true;
          break;
        }
      }
      if (!matched) {
        clusters.push({ lead: art, tokens, similar: [] });
      }
    }
    const mapped = clusters.map(({ lead, similar }) => ({ lead, similar }));
    if (corroboratedOnly) {
      return mapped.filter((c) => {
        const pubs = new Set([c.lead.publisher, ...c.similar.map((s) => s.publisher)].filter(Boolean));
        return pubs.size >= 2;
      });
    }
    return mapped;
  }, [filteredArticles, groupDuplicates, corroboratedOnly]);

  const handleSynthesizeCluster = async (lead: SitRoomArticle, similar: SitRoomArticle[], force = false) => {
    const key = lead.id;
    setClusterBusy((prev) => ({ ...prev, [key]: true }));
    setExpandedClusters((prev) => ({ ...prev, [key]: true }));
    try {
      const all = [lead, ...similar];
      const res = await sitroomApi.synthesizeCluster({
        cluster_key: key,
        theater: lead.theater,
        force,
        articles: all.map((a) => ({
          title: a.title,
          publisher: a.publisher,
          summary: a.summary || "",
          published_at: a.published_at || "",
          url: a.link || "",
          severity: a.severity,
        })),
      });
      setClusterBriefs((prev) => ({ ...prev, [key]: res }));
    } catch {
      // non-fatal
    } finally {
      setClusterBusy((prev) => ({ ...prev, [key]: false }));
    }
  };

  return (
    <div className="space-y-4">
      <FolderTabShell
        ariaLabel="Intel Wire sections"
        activeTab={subTab}
        onTabChange={(id) => setSubTab(id as "wire" | "video")}
        accent="rose"
        tabs={[
          {
            id: "wire",
            label: "OSINT & Wire Dispatches",
            icon: <Newspaper className="w-3.5 h-3.5" />,
          },
          {
            id: "video",
            label: "Video Briefings",
            icon: <Youtube className="w-3.5 h-3.5 text-rose-400" />,
          },
        ]}
        rightSlot={
          <span className="text-[11px] text-slate-500 hidden sm:inline">
            {subTab === "wire"
              ? "Curated wire feeds, defense OSINT, and conflict dispatches"
              : "Defense, geopolitical, and sovereign-risk video channels"}
          </span>
        }
      />

      {subTab === "video" ? (
        <React.Suspense
          fallback={
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-400">
              Loading Video Briefings...
            </div>
          }
        >
          <VideoBriefingsPage
            activeTheater={theater === "all" ? "global" : theater}
            onChangeTheater={onChangeTheater}
            onNavigateHash={onNavigateHash}
            refresh={refresh}
          />
        </React.Suspense>
      ) : (
        <>
          {/* Controls */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative">
            <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search dispatches, locations, sources..."
              className="w-64 pl-9 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-rose-500"
            />
          </div>

          <select
            value={theater}
            onChange={(e) => {
              const next = e.target.value;
              setTheater(next);
              onChangeTheater?.(next === "all" ? "global" : next);
            }}
            className="px-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
          >
            <option value="all">All Theaters</option>
            {Object.entries(THEATER_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>

          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="px-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
          >
            <option value="all">All Categories</option>
            {Object.entries(CATEGORY_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setGroupDuplicates((v) => !v)}
            title="Cluster near-duplicate wire & OSINT stories across publishers"
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition ${
              groupDuplicates
                ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800"
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            Group Duplicates
            {groupDuplicates && filteredArticles.length > clusteredArticles.length && (
              <span className="text-[10px] text-amber-300/90 tabular-nums">
                ({clusteredArticles.length}/{filteredArticles.length})
              </span>
            )}
          </button>
          {groupDuplicates && (
            <button
              type="button"
              onClick={() => setCorroboratedOnly((v) => !v)}
              title="Show only stories corroborated by 2+ distinct outlets"
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition ${
                corroboratedOnly
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                  : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800"
              }`}
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              Corroborated Only
            </button>
          )}
          <button
            type="button"
            onClick={() => onNavigateHash?.("#/sitroom/desk?tab=settings")}
            title="Manage RSS feeds in Situation Desk → Settings"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300 text-xs font-medium transition"
          >
            <Rss className="w-3.5 h-3.5" />
            Manage Feeds ({data?.feeds.length ?? 0})
          </button>
        </div>
      </div>

      {/* Local OSINT Triage Card */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => setTriageOpen((v) => !v)}
            className="flex items-center gap-2 text-left"
          >
            <Cpu className="w-4 h-4 text-emerald-400" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-100">
                  Local OSINT Triage &amp; Incident Clustering
                </span>
                {triage && (
                  <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[10px] text-emerald-300 font-mono">
                    {triage.clusters.length} clusters · {triage.deduped_count} deduped · {triage.model_used}
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-400">
                Consolidates overlapping wire dispatches, extracts actors/locations, and triages Watch Alerts on your loaded local model
              </p>
            </div>
            {triage && (triageOpen ? <ChevronUp className="w-4 h-4 text-slate-400" /> : <ChevronDown className="w-4 h-4 text-slate-400" />)}
          </button>

          <button
            type="button"
            disabled={triageLoading}
            onClick={() => void handleRunLocalTriage()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-xs font-semibold text-emerald-300 disabled:opacity-50 transition"
          >
            {triageLoading ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                Triaging Dispatches...
              </>
            ) : (
              <>
                <Cpu className="w-3.5 h-3.5" />
                {triage ? "Re-run Local Triage" : "Run Local Triage"}
              </>
            )}
          </button>
        </div>

        {triageErr && (
          <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
            {triageErr}
          </div>
        )}

        {triage && triageOpen && (
          <div className="space-y-3 pt-1">
            {trackedNotice && (
              <div className="p-2 rounded-lg bg-emerald-500/15 border border-emerald-500/35 text-xs text-emerald-200">
                {trackedNotice}
              </div>
            )}
            {(triage.emerging_theaters ?? []).length > 0 && (
              <div className="rounded-lg border border-emerald-500/35 bg-emerald-950/15 p-2.5 space-y-2">
                <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-300">
                  Emerging Flashpoints Outside Current Theaters
                </div>
                <div className="flex flex-wrap gap-2">
                  {(triage.emerging_theaters ?? []).map((cand) => (
                    <div
                      key={cand.suggested_id}
                      className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-950/80 border border-slate-800 px-2.5 py-1.5 text-[11px]"
                    >
                      <span className="font-semibold text-slate-100">{cand.name}</span>
                      <span className="text-slate-400">{cand.rationale}</span>
                      <button
                        type="button"
                        onClick={async () => {
                          const created = await sitroomApi.createCustomTheater({
                            theater_id: cand.suggested_id,
                            name: cand.name,
                            short_name: cand.short_name,
                            description: cand.description || cand.rationale,
                            center_lat: cand.center_lat,
                            center_lng: cand.center_lng,
                            keywords: cand.keywords,
                            gdelt_query: cand.gdelt_query,
                          });
                          setTrackedNotice(`Added "${created.name}" to Briefcase theaters.`);
                          refresh.triggerRefresh({ includeGdelt: false, includeMarket: false });
                        }}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-[10px]"
                      >
                        <Plus className="w-3 h-3" />
                        Track as Theater
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
            {triage.watch_triage.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {triage.watch_triage.map((wt, i) => (
                  <div
                    key={`${wt.rule_keyword}-${i}`}
                    className={`px-2.5 py-1.5 rounded-lg border text-[11px] flex items-center gap-2 ${severityBadgeStyle(
                      wt.urgency === "low" ? "moderate" : wt.urgency
                    )}`}
                  >
                    <span className="font-bold uppercase">{wt.urgency}</span>
                    <span className="font-semibold">"{wt.rule_keyword}"</span>
                    {wt.rationale && <span className="text-slate-200/90">· {wt.rationale}</span>}
                  </div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {triage.clusters.map((cl, i) => (
                <div
                  key={`${cl.headline}-${i}`}
                  className="bg-slate-950/60 border border-slate-800 rounded-lg p-3 space-y-1.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-xs font-semibold text-slate-100 leading-snug">{cl.headline}</div>
                    <span
                      className={`px-1.5 py-0.5 rounded border text-[10px] font-bold uppercase shrink-0 ${severityBadgeStyle(
                        cl.severity
                      )}`}
                    >
                      {cl.severity} · {cl.escalation_score}
                    </span>
                  </div>
                  {cl.summary && <p className="text-[11px] text-slate-300 leading-relaxed">{cl.summary}</p>}
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                    <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300">
                      {THEATER_LABELS[cl.theater] || cl.theater}
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 tabular-nums">
                      {cl.source_count} source{cl.source_count === 1 ? "" : "s"}
                    </span>
                    {cl.actors.map((a) => (
                      <span key={a} className="px-1.5 py-0.5 rounded bg-cyan-500/10 border border-cyan-500/25 text-cyan-300">
                        {a}
                      </span>
                    ))}
                    {cl.locations.map((loc) => (
                      <span key={loc} className="px-1.5 py-0.5 rounded bg-indigo-500/10 border border-indigo-500/25 text-indigo-300">
                        {loc}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Articles Feed */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl divide-y divide-slate-800/70">
        {clusteredArticles.map(({ lead: art, similar }) => {
          const isExpanded = !!expandedClusters[art.id];
          const uniquePubs = Array.from(new Set([art.publisher, ...similar.map((s) => s.publisher)].filter(Boolean)));
          const isCorroborated = uniquePubs.length >= 2;
          const brief = clusterBriefs[art.id];
          const isSynthBusy = Boolean(clusterBusy[art.id]);
          return (
            <div key={art.id} className="p-4 space-y-2.5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1.5 flex-1 min-w-[260px]">
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                    <span
                      className={`px-1.5 py-0.5 rounded border font-bold uppercase ${severityBadgeStyle(
                        art.severity
                      )}`}
                    >
                      {art.severity}
                    </span>
                    <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
                      {THEATER_LABELS[art.theater] || art.theater}
                    </span>
                    <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400">
                      {CATEGORY_LABELS[art.category] || art.category}
                    </span>
                    {isCorroborated ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 font-semibold">
                        <ShieldCheck className="w-3 h-3" /> Corroborated · {uniquePubs.length} outlets
                      </span>
                    ) : (
                      <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-500">
                        Single-Source
                      </span>
                    )}
                    <span className="text-slate-300 font-semibold">{art.publisher}</span>
                    {art.location_name && <span className="text-cyan-300">· {art.location_name}</span>}
                    <span className="text-slate-500">· {formatRelativeTime(art.published_at)}</span>
                    {similar.length > 0 && (
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedClusters((prev) => ({ ...prev, [art.id]: !prev[art.id] }))
                        }
                        className="ml-1 inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-200 font-semibold"
                      >
                        +{similar.length} similar ({similar.map((s) => s.publisher).slice(0, 3).join(", ")}
                        {similar.length > 3 ? "…" : ""})
                        {isExpanded ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                      </button>
                    )}
                  </div>
                  <div className="text-sm font-medium text-slate-100">{art.title}</div>
                  {art.summary && <p className="text-xs text-slate-400 line-clamp-2">{art.summary}</p>}
                </div>

                <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                  {similar.length > 0 && (
                    <button
                      type="button"
                      disabled={isSynthBusy}
                      onClick={() => void handleSynthesizeCluster(art, similar, Boolean(brief))}
                      className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-medium disabled:opacity-50 transition ${
                        brief
                          ? "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
                          : "bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/35 text-emerald-200"
                      }`}
                      title={
                        brief
                          ? "Regenerate multi-source AI synthesis for this cluster"
                          : "Generate cached multi-source AI synthesis for this cluster"
                      }
                    >
                      {isSynthBusy ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : brief ? (
                        <RefreshCw className="w-3.5 h-3.5" />
                      ) : (
                        <Sparkles className="w-3.5 h-3.5" />
                      )}
                      {brief ? "Re-synthesize" : "Synthesize"}
                    </button>
                  )}
                  <PinToCaseButton
                    item={{
                      item_type: similar.length > 0 ? "cluster" : "article",
                      title: art.title,
                      subtitle: similar.length > 0
                        ? `${uniquePubs.length} outlets: ${uniquePubs.slice(0, 4).join(", ")}`
                        : art.summary || "",
                      url: art.link,
                      source: art.publisher,
                      theater: art.theater,
                      severity: art.severity,
                      occurred_at: art.published_at || "",
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => setDeepReadTarget({ url: art.link, title: art.title })}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-orange-500/10 hover:bg-orange-500/20 border border-orange-500/30 text-xs text-orange-300 transition"
                    title="Extract clean article text via Firecrawl (cached locally)"
                  >
                    <Flame className="w-3.5 h-3.5" />
                    Deep Read
                  </button>
                  <a
                    href={art.link}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-cyan-300"
                  >
                    Read
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                </div>
              </div>

              {brief && (
                <div className="p-3 rounded-lg bg-emerald-950/20 border border-emerald-500/30 space-y-2 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-bold text-emerald-200">{brief.headline}</span>
                      {brief.auto_synthesized && (
                        <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9.5px] font-bold text-cyan-300 uppercase">
                          Auto
                        </span>
                      )}
                      {brief.infra_emergency && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-[9.5px] font-bold text-amber-200 uppercase">
                          Infra Emergency
                        </span>
                      )}
                      {(brief.affected_states ?? []).map((st) => (
                        <span
                          key={st}
                          className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-500/35 text-[9.5px] font-bold text-rose-200"
                        >
                          {st}
                        </span>
                      ))}
                    </div>
                    <span className="text-[10px] font-mono text-slate-400">
                      {brief.corroboration_grade} · {brief.source_count} sources · {brief.model_used}
                    </span>
                  </div>
                  <p className="text-slate-200 leading-relaxed">{brief.what_happened}</p>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px]">
                    {brief.confirmed_points.length > 0 && (
                      <div>
                        <span className="font-bold text-emerald-300">Confirmed:</span>
                        <ul className="list-disc pl-4 text-slate-300 space-y-0.5 mt-0.5">
                          {brief.confirmed_points.map((p, i) => <li key={i}>{p}</li>)}
                        </ul>
                      </div>
                    )}
                    {brief.disputed_or_unclear.length > 0 && (
                      <div>
                        <span className="font-bold text-amber-300">Disputed / Unclear:</span>
                        <ul className="list-disc pl-4 text-slate-300 space-y-0.5 mt-0.5">
                          {brief.disputed_or_unclear.map((d, i) => <li key={i}>{d}</li>)}
                        </ul>
                      </div>
                    )}
                  </div>
                  {brief.market_angle && (
                    <div className="text-[11px] text-cyan-200">
                      <strong>Market Angle:</strong> {brief.market_angle}
                    </div>
                  )}
                </div>
              )}

              {isExpanded && similar.length > 0 && (
                <div className="pl-3 border-l-2 border-amber-500/30 space-y-1.5 pt-1">
                  {similar.map((dup) => (
                    <div
                      key={dup.id}
                      className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300"
                    >
                      <div className="min-w-0 flex items-center gap-2">
                        <span className="text-[11px] font-semibold text-amber-200 shrink-0">
                          {dup.publisher}
                        </span>
                        <span className="text-slate-300 truncate">{dup.title}</span>
                        <span className="text-[10px] text-slate-500 shrink-0">
                          {formatRelativeTime(dup.published_at)}
                        </span>
                      </div>
                      <a
                        href={dup.link}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] text-cyan-300 hover:underline shrink-0"
                      >
                        Read <ExternalLink className="w-3 h-3" />
                      </a>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
        {filteredArticles.length === 0 && (
          <div className="p-8 text-center text-xs text-slate-500">
            {loading ? "Aggregating OSINT and wire feeds..." : "No matching conflict reports found."}
          </div>
        )}
      </div>
        </>
      )}
      <DeepReadModal
        open={Boolean(deepReadTarget)}
        url={deepReadTarget?.url || ""}
        fallbackTitle={deepReadTarget?.title}
        onClose={() => setDeepReadTarget(null)}
      />
    </div>
  );
};
