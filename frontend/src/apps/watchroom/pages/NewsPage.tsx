import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Bookmark, ExternalLink, Plus, RefreshCw, Rss, Search, Trash2 } from "lucide-react";
import { formatRelativeTime, serviceBadgeCls, serviceLabel, watchroomApi } from "../api";
import type { EntertainmentNewsResponse, NewsFeedItem, SubscriptionItem } from "../types";

interface Props {
  subscriptions: SubscriptionItem[];
}

export const NewsPage: React.FC<Props> = ({ subscriptions }) => {
  const [service, setService] = useState("all");
  const [queueOnly, setQueueOnly] = useState(false);
  const [query, setQuery] = useState("");
  const [data, setData] = useState<EntertainmentNewsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [showManage, setShowManage] = useState(false);

  const [newName, setNewName] = useState("");
  const [newUrl, setNewUrl] = useState("");
  const [feedErr, setFeedErr] = useState<string | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);

  const loadNews = useCallback(
    async (force = false) => {
      setLoading(true);
      setLoadErr(null);
      try {
        const res = await watchroomApi.getNews({ service, queue_only: queueOnly, force });
        setData(res);
      } catch (e) {
        setLoadErr(e instanceof Error ? e.message : "Failed to load entertainment news");
      } finally {
        setLoading(false);
      }
    },
    [service, queueOnly]
  );

  useEffect(() => {
    void loadNews(false);
  }, [loadNews]);

  const filtered = useMemo(() => {
    const raw = data?.articles ?? [];
    const q = query.trim().toLowerCase();
    if (!q) return raw;
    return raw.filter((a) =>
      `${a.title} ${a.summary ?? ""} ${a.publisher}`.toLowerCase().includes(q)
    );
  }, [data?.articles, query]);

  const handleAddFeed = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedErr(null);
    try {
      await watchroomApi.addNewsFeed({ name: newName, url: newUrl, category: "entertainment" });
      setNewName("");
      setNewUrl("");
      await loadNews(true);
    } catch (e2) {
      setFeedErr(e2 instanceof Error ? e2.message : "Could not add news feed");
    }
  };

  const handleToggleFeed = async (feed: NewsFeedItem) => {
    await watchroomApi.toggleNewsFeed(feed.id, !feed.enabled);
    await loadNews(true);
  };

  const handleDeleteFeed = async (id: number) => {
    await watchroomApi.deleteNewsFeed(id);
    await loadNews(true);
  };

  return (
    <div className="space-y-4">
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search entertainment news..."
              className="w-60 pl-9 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500"
            />
          </div>

          <select
            value={service}
            onChange={(e) => setService(e.target.value)}
            className="px-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
          >
            <option value="all">All Platforms</option>
            {subscriptions.map((s) => (
              <option key={s.service_id} value={s.service_id}>
                {s.name}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => setQueueOnly((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition ${
              queueOnly
                ? "bg-violet-500/20 border-violet-500/50 text-violet-200"
                : "bg-slate-900 border-slate-700 text-slate-300"
            }`}
          >
            <Bookmark className="w-3.5 h-3.5" />
            My Queue Only
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowManage((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200"
          >
            <Rss className="w-3.5 h-3.5" />
            Feeds ({data?.feeds.length ?? 0})
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadNews(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {showManage && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="text-xs font-semibold text-slate-200">Configured Entertainment RSS Feeds</div>
          <form onSubmit={handleAddFeed} className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
            <input
              type="text"
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Publication name"
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="url"
              required
              value={newUrl}
              onChange={(e) => setNewUrl(e.target.value)}
              placeholder="https://example.com/feed.xml"
              className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <button
              type="submit"
              className="inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-violet-500 hover:bg-violet-400 text-slate-950 font-semibold"
            >
              <Plus className="w-3.5 h-3.5" />
              Add Feed
            </button>
          </form>
          {feedErr && <div className="text-xs text-rose-400">{feedErr}</div>}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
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
                  <span className="truncate text-slate-200">{f.name}</span>
                </label>
                <button
                  type="button"
                  onClick={() => void handleDeleteFeed(f.id)}
                  title="Delete feed"
                  className="p-1 text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {loadErr && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {loadErr}
        </div>
      )}

      <div className="bg-[#0d1424] border border-slate-800 rounded-xl divide-y divide-slate-800/70">
        {filtered.map((art) => (
          <div key={art.id} className="p-4 flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1.5 flex-1 min-w-[260px]">
              <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                <span className="text-slate-300 font-semibold">{art.publisher}</span>
                <span className="text-slate-500">· {formatRelativeTime(art.published_at)}</span>
                {art.services.map((sid) => (
                  <span key={sid} className={`px-1.5 py-0.2 rounded border ${serviceBadgeCls(sid)}`}>
                    {serviceLabel(sid)}
                  </span>
                ))}
                {art.watchlist_matches.map((title) => (
                  <span
                    key={title}
                    className="px-1.5 py-0.2 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 font-semibold"
                  >
                    Queue: {title}
                  </span>
                ))}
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
        ))}
        {filtered.length === 0 && (
          <div className="p-8 text-center text-xs text-slate-500">
            {loading ? "Loading entertainment dispatches..." : "No matching entertainment articles."}
          </div>
        )}
      </div>
    </div>
  );
};
