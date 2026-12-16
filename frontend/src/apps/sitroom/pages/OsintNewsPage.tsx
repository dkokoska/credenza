import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Cpu, ExternalLink, Layers, Loader2, Newspaper, Plus, Rss, Search, Trash2, Youtube } from "lucide-react";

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
import { RefreshControls } from "../components/RefreshControls";
import type { LocalOsintTriageResponse, NewsResponse, RssFeedItem, SitRoomArticle } from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  activeTheater?: string;
  onChangeTheater?: (theaterId: string) => void;
  refresh: SitRoomRefreshHandle;
  initialSubTab?: "wire" | "video";
}

const STOP_WORDS = new Set(["that", "this", "with", "from", "have", "will", "into", "over", "after", "about", "amid", "near", "more", "says", "said"]);

function tokenizeTitle(title: string): Set<string> {
  const words = title.toLowerCase().replace(/[^a-z0-9\s]/g, " ").split(/\s+/);
  const out = new Set<string>();
  for (const w of words) {
    if (w.length >= 4 && !STOP_WORDS.has(w)) out.add(w);
  }
  return out;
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

export const OsintNewsPage: React.FC<Props> = ({ activeTheater, onChangeTheater, refresh, initialSubTab }) => {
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
  const [expandedClusters, setExpandedClusters] = useState<Record<string, boolean>>({});
  const [disablingFailing, setDisablingFailing] = useState(false);
  const [data, setData] = useState<NewsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [showManage, setShowManage] = useState(false);

  const [newName, setNewName] = useState("");
  const [newUrl, setNewUrl] = useState("");
  const [newTheater, setNewTheater] = useState("global");
  const [newCategory, setNewCategory] = useState("osint");
  const [feedErr, setFeedErr] = useState<string | null>(null);
  const [triage, setTriage] = useState<LocalOsintTriageResponse | null>(null);
  const [triageLoading, setTriageLoading] = useState(false);
  const [triageErr, setTriageErr] = useState<string | null>(null);
  const [triageOpen, setTriageOpen] = useState(true);
  const [trackedNotice, setTrackedNotice] = useState<string | null>(null);
  const prevRevisionRef = useRef(refresh.revision);

  const loadNews = useCallback(
    async (silent = false) => {
      if (!silent) {
        setLoading(true);
      }
      try {
        const res = await sitroomApi.getNews({ theater, category, force: false });
        setData(res);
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

  const reloadFeedList = async () => {
    try {
      const feeds = await sitroomApi.getRssFeeds();
      setData((prev) => (prev ? { ...prev, feeds } : prev));
    } catch {
      // non-fatal
    }
  };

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
        if (jaccardSimilarity(cl.tokens, tokens) >= 0.55) {
          cl.similar.push(art);
          matched = true;
          break;
        }
      }
      if (!matched) {
        clusters.push({ lead: art, tokens, similar: [] });
      }
    }
    return clusters.map(({ lead, similar }) => ({ lead, similar }));
  }, [filteredArticles, groupDuplicates]);

  const feedHealthStats = useMemo(() => {
    const feeds = data?.feeds ?? [];
    const okCount = feeds.filter((f) => f.last_status === "ok").length;
    const errFeeds = feeds.filter((f) => f.last_status === "error");
    const enabledErrCount = errFeeds.filter((f) => f.enabled).length;
    return { okCount, errCount: errFeeds.length, enabledErrCount, errFeeds };
  }, [data?.feeds]);

  const handleDisableFailingFeeds = async () => {
    const targets = feedHealthStats.errFeeds.filter((f) => f.enabled);
    if (targets.length === 0) return;
    setDisablingFailing(true);
    try {
      await Promise.all(targets.map((f) => sitroomApi.toggleRssFeed(f.id, false)));
      await loadNews(true);
    } finally {
      setDisablingFailing(false);
    }
  };

  const handleAddFeed = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedErr(null);
    try {
      await sitroomApi.addRssFeed({
        name: newName,
        url: newUrl,
        theater: newTheater,
        category: newCategory,
      });
      setNewName("");
      setNewUrl("");
      await reloadFeedList();
      void refresh.triggerRefresh({ includeGdelt: false, includeMarket: false });
    } catch (err) {
      setFeedErr(err instanceof Error ? err.message : "Could not add feed");
    }
  };

  const handleToggleFeed = async (feed: RssFeedItem) => {
    await sitroomApi.toggleRssFeed(feed.id, !feed.enabled);
    await reloadFeedList();
    void refresh.triggerRefresh({ includeGdelt: false, includeMarket: false });
  };

  const handleDeleteFeed = async (feedId: number) => {
    await sitroomApi.deleteRssFeed(feedId);
    await reloadFeedList();
    void refresh.triggerRefresh({ includeGdelt: false, includeMarket: false });
  };

  return (
    <div className="space-y-4">
      {/* Intel Wire Folder Tabs */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3.5 pt-2.5 pb-0 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1 -mb-px">
          <button
            type="button"
            onClick={() => setSubTab("wire")}
            className={`inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-t-lg border-b-2 transition-colors ${
              subTab === "wire"
                ? "border-sky-400 text-sky-200 bg-slate-900/70"
                : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            <Newspaper className="w-3.5 h-3.5" />
            OSINT &amp; Wire Dispatches
          </button>
          <button
            type="button"
            onClick={() => setSubTab("video")}
            className={`inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-t-lg border-b-2 transition-colors ${
              subTab === "video"
                ? "border-rose-400 text-rose-200 bg-slate-900/70"
                : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            <Youtube className="w-3.5 h-3.5" />
            Video Briefings
          </button>
        </div>
        <span className="text-[11px] text-slate-500 pb-2 hidden sm:inline">
          {subTab === "wire"
            ? "Curated wire feeds, defense OSINT, and conflict dispatches"
            : "Defense, geopolitical, and sovereign-risk video channels"}
        </span>
      </div>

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
          <button
            type="button"
            onClick={() => setShowManage((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition ${
              showManage
                ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800"
            }`}
          >
            <Rss className="w-3.5 h-3.5" />
            Manage Feeds ({data?.feeds.length ?? 0})
          </button>
          <RefreshControls refresh={refresh} fallbackUpdatedAt={data?.updated_at} />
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

      {/* Manage RSS Feeds Drawer */}
      {showManage && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold text-slate-200">Configured OSINT &amp; Wire RSS Feeds</div>
            <div className="flex items-center gap-2.5 text-[11px]">
              <span className="text-slate-400 tabular-nums">
                <span className="text-emerald-300 font-semibold">{feedHealthStats.okCount} healthy</span>
                {" · "}
                <span className={feedHealthStats.errCount > 0 ? "text-rose-300 font-semibold" : "text-slate-400"}>
                  {feedHealthStats.errCount} error{feedHealthStats.errCount === 1 ? "" : "s"}
                </span>
              </span>
              {feedHealthStats.enabledErrCount > 0 && (
                <button
                  type="button"
                  disabled={disablingFailing}
                  onClick={() => void handleDisableFailingFeeds()}
                  className="px-2.5 py-1 rounded-md bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/35 text-rose-200 font-medium disabled:opacity-50"
                >
                  {disablingFailing ? "Disabling..." : `Disable failing (${feedHealthStats.enabledErrCount})`}
                </button>
              )}
            </div>
          </div>
          <form onSubmit={handleAddFeed} className="grid grid-cols-1 sm:grid-cols-5 gap-2 text-xs">
            <input
              type="text"
              required
              placeholder="Publisher name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="url"
              required
              placeholder="https://example.com/feed.xml"
              value={newUrl}
              onChange={(e) => setNewUrl(e.target.value)}
              className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <select
              value={newTheater}
              onChange={(e) => setNewTheater(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
            >
              {Object.entries(THEATER_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <button
              type="submit"
              className="inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold"
            >
              <Plus className="w-3.5 h-3.5" />
              Add Feed
            </button>
          </form>

          {feedErr && <div className="text-xs text-rose-400">{feedErr}</div>}

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
            {(data?.feeds ?? []).map((f) => (
              <div
                key={f.id}
                className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-900/70 border border-slate-800 text-xs"
              >
                <label className="flex items-center gap-2 min-w-0 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={f.enabled}
                    onChange={() => void handleToggleFeed(f)}
                    className="rounded border-slate-700 bg-slate-950"
                  />
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="font-medium text-slate-200 truncate">{f.name}</span>
                      {f.last_status === "ok" && (
                        <span
                          title={`Healthy (${f.last_item_count ?? 0} conflict-matched items)`}
                          className="inline-flex items-center gap-1 text-[10px] text-emerald-400 shrink-0"
                        >
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                          {f.last_item_count ?? 0}
                        </span>
                      )}
                      {f.last_status === "error" && (
                        <span
                          title={f.last_error || "Feed fetch failed"}
                          className="inline-flex items-center gap-1 text-[10px] text-rose-400 shrink-0"
                        >
                          <span className="w-1.5 h-1.5 rounded-full bg-rose-400" />
                          Error
                        </span>
                      )}
                    </div>
                    <div className="text-[10px] text-slate-500 truncate">
                      {THEATER_LABELS[f.theater] || f.theater}
                    </div>
                  </div>
                </label>
                <button
                  type="button"
                  title="Delete feed"
                  onClick={() => void handleDeleteFeed(f.id)}
                  className="p-1 text-slate-500 hover:text-rose-400 transition"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Articles Feed */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl divide-y divide-slate-800/70">
        {clusteredArticles.map(({ lead: art, similar }) => {
          const isExpanded = !!expandedClusters[art.id];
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

                <a
                  href={art.link}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-cyan-300 shrink-0"
                >
                  Read
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
              </div>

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
    </div>
  );
};
