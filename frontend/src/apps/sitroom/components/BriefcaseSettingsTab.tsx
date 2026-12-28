import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Bell, Download, MapPin, Plus, Radar, Rss, Trash2, Upload, Youtube } from "lucide-react";
import { THEATER_LABELS, sitroomApi } from "../api";
import { downloadTextFile } from "../exportBriefs";
import { AcledConfigDrawer } from "./AcledConfigDrawer";
import type {
  RssFeedItem,
  TheaterSummary,
  WatchAlertsResponse,
  WatchRuleItem,
  YouTubeChannelItem,
} from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  refresh: SitRoomRefreshHandle;
  onTheatersChanged?: () => void;
}

export const BriefcaseSettingsTab: React.FC<Props> = ({ refresh, onTheatersChanged }) => {
  // Watch rules state
  const [watches, setWatches] = useState<WatchAlertsResponse | null>(null);
  const [keyword, setKeyword] = useState("");
  const [watchTheater, setWatchTheater] = useState("all");
  const [minSev, setMinSev] = useState("high");
  const [watchErr, setWatchErr] = useState<string | null>(null);

  // Theaters state
  const [theaters, setTheaters] = useState<TheaterSummary[]>([]);
  const [customBusy, setCustomBusy] = useState<string | null>(null);
  const [theaterNotice, setTheaterNotice] = useState<string | null>(null);

  // RSS feeds state
  const [feeds, setFeeds] = useState<RssFeedItem[]>([]);
  const [newFeedName, setNewFeedName] = useState("");
  const [newFeedUrl, setNewFeedUrl] = useState("");
  const [newFeedTheater, setNewFeedTheater] = useState("global");
  const [feedErr, setFeedErr] = useState<string | null>(null);
  const [feedNotice, setFeedNotice] = useState<string | null>(null);
  const [disablingFailing, setDisablingFailing] = useState(false);
  const [opmlBusy, setOpmlBusy] = useState(false);
  const opmlInputRef = useRef<HTMLInputElement | null>(null);

  // YouTube channels state
  const [channels, setChannels] = useState<YouTubeChannelItem[]>([]);
  const [newChannelQuery, setNewChannelQuery] = useState("");
  const [newChannelFocus, setNewChannelFocus] = useState("global");
  const [channelErr, setChannelErr] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    const [wRes, thRes, fRes, ytRes] = await Promise.all([
      sitroomApi.getWatches(false).catch(() => null),
      sitroomApi.getTheaters(false).catch(() => []),
      sitroomApi.getRssFeeds().catch(() => []),
      sitroomApi.getYouTubeFeed("all", false).catch(() => null),
    ]);
    if (wRes) setWatches(wRes);
    setTheaters(thRes);
    setFeeds(fRes);
    if (ytRes) setChannels(ytRes.channels ?? []);
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll, refresh.revision]);

  const theaterOptions = useMemo(() => {
    if (theaters.length > 0) {
      return theaters.map((t) => ({ id: t.id, name: t.name }));
    }
    return Object.entries(THEATER_LABELS).map(([id, name]) => ({ id, name }));
  }, [theaters]);

  const theaterNameMap = useMemo(() => {
    const map: Record<string, string> = { ...THEATER_LABELS };
    for (const t of theaters) map[t.id] = t.name;
    return map;
  }, [theaters]);

  const customTheaters = useMemo(() => theaters.filter((t) => t.is_custom), [theaters]);

  const feedHealthStats = useMemo(() => {
    const okCount = feeds.filter((f) => f.last_status === "ok").length;
    const errFeeds = feeds.filter((f) => f.last_status === "error");
    const enabledErrCount = errFeeds.filter((f) => f.enabled).length;
    return { okCount, errCount: errFeeds.length, enabledErrCount, errFeeds };
  }, [feeds]);

  const notifyWatchesChanged = () => {
    if (typeof window !== "undefined") {
      window.dispatchEvent(new Event("sitroom:watches-changed"));
    }
  };

  const handleAddRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setWatchErr(null);
    try {
      await sitroomApi.addWatchRule({ keyword, theater: watchTheater, min_severity: minSev });
      setKeyword("");
      const updated = await sitroomApi.getWatches(false);
      setWatches(updated);
      notifyWatchesChanged();
    } catch (err) {
      setWatchErr(err instanceof Error ? err.message : "Could not add watch rule");
    }
  };

  const handleToggleRule = async (rule: WatchRuleItem) => {
    await sitroomApi.toggleWatchRule(rule.id, !rule.enabled);
    const updated = await sitroomApi.getWatches(false);
    setWatches(updated);
    notifyWatchesChanged();
  };

  const handleDeleteRule = async (id: number) => {
    await sitroomApi.deleteWatchRule(id);
    const updated = await sitroomApi.getWatches(false);
    setWatches(updated);
    notifyWatchesChanged();
  };

  const handleDeleteCustomTheater = async (theaterId: string, name: string) => {
    setCustomBusy(theaterId);
    setTheaterNotice(null);
    try {
      await sitroomApi.deleteCustomTheater(theaterId);
      setTheaterNotice(`Removed custom theater "${name}".`);
      const thRes = await sitroomApi.getTheaters(false).catch(() => []);
      setTheaters(thRes);
      onTheatersChanged?.();
    } finally {
      setCustomBusy(null);
    }
  };

  const reloadFeeds = async () => {
    const next = await sitroomApi.getRssFeeds().catch(() => []);
    setFeeds(next);
  };

  const handleAddFeed = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedErr(null);
    try {
      await sitroomApi.addRssFeed({
        name: newFeedName,
        url: newFeedUrl,
        theater: newFeedTheater,
        category: "osint",
      });
      setNewFeedName("");
      setNewFeedUrl("");
      await reloadFeeds();
      void refresh.triggerRefresh({ includeGdelt: false, includeMarket: false });
    } catch (err) {
      setFeedErr(err instanceof Error ? err.message : "Could not add feed");
    }
  };

  const handleToggleFeed = async (feed: RssFeedItem) => {
    await sitroomApi.toggleRssFeed(feed.id, !feed.enabled);
    await reloadFeeds();
    void refresh.triggerRefresh({ includeGdelt: false, includeMarket: false });
  };

  const handleDeleteFeed = async (feedId: number) => {
    await sitroomApi.deleteRssFeed(feedId);
    await reloadFeeds();
    void refresh.triggerRefresh({ includeGdelt: false, includeMarket: false });
  };

  const handleDisableFailingFeeds = async () => {
    const targets = feedHealthStats.errFeeds.filter((f) => f.enabled);
    if (targets.length === 0) return;
    setDisablingFailing(true);
    try {
      await Promise.all(targets.map((f) => sitroomApi.toggleRssFeed(f.id, false)));
      await reloadFeeds();
    } finally {
      setDisablingFailing(false);
    }
  };

  const handleExportOpml = async () => {
    setFeedErr(null);
    setFeedNotice(null);
    setOpmlBusy(true);
    try {
      const xml = await sitroomApi.exportRssOpml();
      downloadTextFile("briefcase-feeds.opml", xml, "application/xml;charset=utf-8");
      setFeedNotice(`Exported ${feeds.length} feed(s) to briefcase-feeds.opml`);
    } catch (err) {
      setFeedErr(err instanceof Error ? err.message : "Could not export OPML");
    } finally {
      setOpmlBusy(false);
    }
  };

  const handleImportOpmlFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setFeedErr(null);
    setFeedNotice(null);
    setOpmlBusy(true);
    try {
      const text = await file.text();
      const res = await sitroomApi.importRssOpml(text, newFeedTheater || "global");
      setFeedNotice(
        `OPML import: ${res.added} added, ${res.skipped} duplicate(s) skipped${
          res.rejected > 0 ? `, ${res.rejected} rejected` : ""
        }.`
      );
      if (res.errors?.length) {
        setFeedErr(res.errors.slice(0, 2).join(" · "));
      }
      await reloadFeeds();
      if (res.added > 0) {
        void refresh.triggerRefresh({ includeGdelt: false, includeMarket: false });
      }
    } catch (err) {
      setFeedErr(err instanceof Error ? err.message : "Could not import OPML file");
    } finally {
      setOpmlBusy(false);
    }
  };

  const handleAddChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    setChannelErr(null);
    try {
      await sitroomApi.addYouTubeChannel(newChannelQuery, newChannelFocus);
      setNewChannelQuery("");
      const ytRes = await sitroomApi.getYouTubeFeed("all", true);
      setChannels(ytRes.channels ?? []);
    } catch (err) {
      setChannelErr(err instanceof Error ? err.message : "Could not resolve channel");
    }
  };

  const handleDeleteChannel = async (channelId: string) => {
    await sitroomApi.deleteYouTubeChannel(channelId);
    const ytRes = await sitroomApi.getYouTubeFeed("all", true);
    setChannels(ytRes.channels ?? []);
  };

  return (
    <div className="space-y-4">
      {/* Row 1: Keyword Watch Rules + Custom Theaters */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* Keyword Watch Rules */}
        <section className="xl:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex items-center justify-between gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
              <Bell className="w-4 h-4 text-rose-400" />
              Keyword Watch Rules
            </span>
            <span className="text-[11px] text-slate-500 tabular-nums">
              {(watches?.rules ?? []).filter((r) => r.enabled).length} active / {watches?.rules.length ?? 0} total
            </span>
          </div>

          <form onSubmit={handleAddRule} className="grid grid-cols-1 sm:grid-cols-12 gap-2 text-xs">
            <input
              type="text"
              required
              placeholder="Keyword (e.g. Hormuz)"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              className="sm:col-span-4 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <select
              value={watchTheater}
              onChange={(e) => setWatchTheater(e.target.value)}
              className="sm:col-span-4 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
            >
              <option value="all">Theater Scope: All Theaters</option>
              {theaterOptions.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
            <select
              value={minSev}
              onChange={(e) => setMinSev(e.target.value)}
              className="sm:col-span-2 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
            >
              <option value="moderate">Moderate+</option>
              <option value="elevated">Elevated+</option>
              <option value="high">High+</option>
              <option value="critical">Critical</option>
            </select>
            <button
              type="submit"
              className="sm:col-span-2 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold"
            >
              <Plus className="w-3.5 h-3.5" />
              Add
            </button>
          </form>

          {watchErr && <div className="text-xs text-rose-400">{watchErr}</div>}

          <div className="max-h-60 overflow-y-auto space-y-1.5 pr-0.5">
            {(watches?.rules ?? []).length === 0 ? (
              <div className="text-xs text-slate-500 py-3 text-center">
                No keyword watch rules configured yet.
              </div>
            ) : (
              (watches?.rules ?? []).map((r) => (
                <div
                  key={r.id}
                  className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-900/70 border border-slate-800 text-xs"
                >
                  <label className="flex items-center gap-2 min-w-0 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={r.enabled}
                      onChange={() => void handleToggleRule(r)}
                      className="rounded border-slate-700 bg-slate-950"
                    />
                    <span className="font-medium text-slate-200 truncate">{r.keyword}</span>
                    <span className="text-[10.5px] text-slate-400 shrink-0">
                      {r.theater === "all" ? "All Theaters" : theaterNameMap[r.theater] || r.theater} · {r.min_severity}+
                    </span>
                  </label>
                  <button
                    type="button"
                    title="Delete rule"
                    onClick={() => void handleDeleteRule(r.id)}
                    className="p-1 text-slate-500 hover:text-rose-400 transition shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </section>

        {/* Custom Theaters */}
        <section className="xl:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex items-center justify-between gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
              <Radar className="w-4 h-4 text-cyan-400" />
              Custom Tracked Theaters
            </span>
            <span className="text-[11px] text-slate-500 tabular-nums">
              {customTheaters.length} custom
            </span>
          </div>

          {theaterNotice && (
            <div className="px-3 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-xs text-emerald-200">
              {theaterNotice}
            </div>
          )}

          {customTheaters.length === 0 ? (
            <div className="rounded-lg border border-slate-800/80 bg-slate-950/40 px-3.5 py-5 text-center text-xs text-slate-400 space-y-1">
              <div>No custom theaters currently active.</div>
              <div className="text-[11px] text-slate-500">
                When local Gemma 4 triage spots an emerging flashpoint on Threats &amp; Odds, click Track as Theater to add it here.
              </div>
            </div>
          ) : (
            <div className="max-h-60 overflow-y-auto space-y-2 pr-0.5">
              {customTheaters.map((t) => (
                <div
                  key={t.id}
                  className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 flex items-start justify-between gap-3 text-xs"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-semibold text-slate-100 truncate">{t.name}</span>
                      <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9.5px] font-bold text-cyan-300 uppercase">
                        Custom
                      </span>
                    </div>
                    {t.description && (
                      <p className="text-[11px] text-slate-400 line-clamp-2">{t.description}</p>
                    )}
                    <div className="inline-flex items-center gap-1 text-[10px] text-slate-500 tabular-nums">
                      <MapPin className="w-3 h-3" />
                      <span>
                        {t.center_lat.toFixed(1)}, {t.center_lng.toFixed(1)}
                      </span>
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={customBusy !== null}
                    onClick={() => void handleDeleteCustomTheater(t.id, t.name)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-950 hover:bg-rose-500/20 border border-slate-700 hover:border-rose-500/40 text-slate-300 hover:text-rose-200 text-[11px] font-medium disabled:opacity-50 shrink-0 transition"
                  >
                    <Trash2 className="w-3 h-3" />
                    Remove
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Row 2: ACLED Sync & Import */}
      <AcledConfigDrawer
        onUpdated={() => void refresh.triggerRefresh({ includeGdelt: false, includeMarket: false })}
      />

      {/* Row 3: OSINT & Wire RSS Feeds */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="inline-flex items-center gap-2 font-semibold text-slate-100">
            <Rss className="w-4 h-4 text-emerald-400" />
            <span>OSINT &amp; Wire RSS Feeds ({feeds.length})</span>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span className="text-slate-400 tabular-nums">
              <span className="text-emerald-300 font-semibold">{feedHealthStats.okCount} healthy</span>
              {" · "}
              <span className={feedHealthStats.errCount > 0 ? "text-rose-300 font-semibold" : "text-slate-400"}>
                {feedHealthStats.errCount} error{feedHealthStats.errCount === 1 ? "" : "s"}
              </span>
            </span>
            <input
              ref={opmlInputRef}
              type="file"
              accept=".opml,.xml,application/xml,text/xml"
              className="hidden"
              onChange={(e) => void handleImportOpmlFile(e)}
            />
            <button
              type="button"
              disabled={opmlBusy}
              onClick={() => opmlInputRef.current?.click()}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-medium disabled:opacity-50"
            >
              <Upload className="w-3 h-3" /> Import OPML
            </button>
            <button
              type="button"
              disabled={opmlBusy || feeds.length === 0}
              onClick={() => void handleExportOpml()}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-medium disabled:opacity-50"
            >
              <Download className="w-3 h-3" /> Export OPML
            </button>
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
            value={newFeedName}
            onChange={(e) => setNewFeedName(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />
          <input
            type="url"
            required
            placeholder="https://example.com/feed.xml"
            value={newFeedUrl}
            onChange={(e) => setNewFeedUrl(e.target.value)}
            className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />
          <select
            value={newFeedTheater}
            onChange={(e) => setNewFeedTheater(e.target.value)}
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

        {feedNotice && <div className="text-xs text-emerald-300">{feedNotice}</div>}
        {feedErr && <div className="text-xs text-rose-400">{feedErr}</div>}

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
          {feeds.map((f) => (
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
                className="p-1 text-slate-500 hover:text-rose-400 transition shrink-0"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* Row 4: YouTube Defense & OSINT Channels */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex items-center justify-between gap-2 text-xs">
          <div className="inline-flex items-center gap-2 font-semibold text-slate-100">
            <Youtube className="w-4 h-4 text-rose-400" />
            <span>OSINT &amp; Defense YouTube Channels ({channels.length})</span>
          </div>
          <span className="hidden sm:inline text-[11px] text-slate-500">
            Used by Video Briefings &amp; local hourly AI video summaries
          </span>
        </div>

        <form onSubmit={handleAddChannel} className="flex flex-wrap gap-2 text-xs">
          <input
            type="text"
            required
            placeholder="@handle, channel URL, or UC... ID"
            value={newChannelQuery}
            onChange={(e) => setNewChannelQuery(e.target.value)}
            className="flex-1 min-w-[220px] px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />
          <select
            value={newChannelFocus}
            onChange={(e) => setNewChannelFocus(e.target.value)}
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
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold"
          >
            <Plus className="w-3.5 h-3.5" />
            Add Channel
          </button>
        </form>

        {channelErr && <div className="text-xs text-rose-400">{channelErr}</div>}

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
          {channels.map((ch) => (
            <div
              key={ch.channel_id}
              className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-900/70 border border-slate-800 text-xs"
            >
              <div className="min-w-0">
                <div className="font-medium text-slate-200 truncate">{ch.name}</div>
                <div className="text-[10px] text-slate-500 truncate">
                  {ch.handle || ch.channel_id} · {THEATER_LABELS[ch.focus] || ch.focus}
                </div>
              </div>
              <button
                type="button"
                title="Remove channel"
                onClick={() => void handleDeleteChannel(ch.channel_id)}
                className="p-1 text-slate-500 hover:text-rose-400 shrink-0"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
