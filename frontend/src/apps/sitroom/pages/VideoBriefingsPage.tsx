import React, { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, Plus, RefreshCw, Sparkles, Trash2, Users, Youtube } from "lucide-react";
import { THEATER_LABELS, formatRelativeTime, sitroomApi } from "../api";
import type { SitRoomVideo, VideoAnalysisResponse, YouTubeFeedResponse } from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  activeTheater?: string;
  onChangeTheater?: (theaterId: string) => void;
  refresh?: SitRoomRefreshHandle;
}

export const VideoBriefingsPage: React.FC<Props> = ({ activeTheater, onChangeTheater, refresh }) => {
  const initialTheater = activeTheater && activeTheater !== "global" ? activeTheater : "all";
  const [theater, setTheater] = useState(initialTheater);
  const [data, setData] = useState<YouTubeFeedResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [showChannels, setShowChannels] = useState(false);

  const [newChannelQuery, setNewChannelQuery] = useState("");
  const [newFocus, setNewFocus] = useState("global");
  const [channelErr, setChannelErr] = useState<string | null>(null);

  const [customUrl, setCustomUrl] = useState("");
  const [analyzingId, setAnalyzingId] = useState<string | null>(null);
  const [activeAnalysis, setActiveAnalysis] = useState<VideoAnalysisResponse | null>(null);
  const [analyzeErr, setAnalyzeErr] = useState<string | null>(null);

  const loadFeed = useCallback(
    async (force = false) => {
      setLoading(true);
      try {
        const res = await sitroomApi.getYouTubeFeed(theater, force);
        setData(res);
      } finally {
        setLoading(false);
      }
    },
    [theater]
  );

  const prevRevisionRef = useRef(refresh?.revision ?? 0);

  useEffect(() => {
    if (!activeTheater) return;
    setTheater(activeTheater === "global" ? "all" : activeTheater);
  }, [activeTheater]);

  useEffect(() => {
    void loadFeed(false);
  }, [loadFeed]);

  useEffect(() => {
    if (!refresh) return;
    if (refresh.revision !== prevRevisionRef.current) {
      prevRevisionRef.current = refresh.revision;
      void loadFeed(false);
    }
  }, [refresh?.revision, loadFeed]);

  const handleAddChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    setChannelErr(null);
    try {
      await sitroomApi.addYouTubeChannel(newChannelQuery, newFocus);
      setNewChannelQuery("");
      await loadFeed(true);
    } catch (err) {
      setChannelErr(err instanceof Error ? err.message : "Could not resolve channel");
    }
  };

  const handleDeleteChannel = async (cid: string) => {
    await sitroomApi.deleteYouTubeChannel(cid);
    await loadFeed(true);
  };

  const handleAnalyzeVideo = async (v: SitRoomVideo, force = false) => {
    if (v.analysis && !force) {
      setActiveAnalysis(v.analysis);
      return;
    }
    setAnalyzingId(v.video_id);
    setAnalyzeErr(null);
    try {
      const res = await sitroomApi.analyzeVideo({
        url_or_id: v.video_url,
        title: v.title,
        channel_name: v.channel_name,
        force,
      });
      setActiveAnalysis(res);
      await loadFeed(false);
    } catch (err) {
      setAnalyzeErr(err instanceof Error ? err.message : "Video analysis failed");
    } finally {
      setAnalyzingId(null);
    }
  };

  const handleAnalyzeCustomUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customUrl.trim()) return;
    setAnalyzingId("custom");
    setAnalyzeErr(null);
    try {
      const res = await sitroomApi.analyzeVideo({ url_or_id: customUrl.trim(), force: false });
      setActiveAnalysis(res);
      setCustomUrl("");
    } catch (err) {
      setAnalyzeErr(err instanceof Error ? err.message : "Could not analyze YouTube URL");
    } finally {
      setAnalyzingId(null);
    }
  };

  return (
    <div className="space-y-4">
      {/* Header Controls */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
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

          <form onSubmit={handleAnalyzeCustomUrl} className="flex items-center gap-1.5">
            <input
              type="text"
              value={customUrl}
              onChange={(e) => setCustomUrl(e.target.value)}
              placeholder="Paste any YouTube briefing URL..."
              className="w-64 px-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500"
            />
            <button
              type="submit"
              disabled={analyzingId === "custom"}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-200 text-xs font-semibold disabled:opacity-50"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {analyzingId === "custom" ? "Analyzing..." : "Summarize URL"}
            </button>
          </form>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowChannels((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium ${
              showChannels
                ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800"
            }`}
          >
            <Users className="w-3.5 h-3.5" />
            Channels ({data?.channels.length ?? 0})
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadFeed(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-medium disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {analyzeErr && (
        <div className="px-3.5 py-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {analyzeErr}
        </div>
      )}

      {/* Manage Channels */}
      {showChannels && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="text-xs font-semibold text-slate-200">OSINT &amp; Defense Channels</div>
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
              value={newFocus}
              onChange={(e) => setNewFocus(e.target.value)}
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
            {(data?.channels ?? []).map((ch) => (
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
                  className="p-1 text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Active AI Video Briefing Drawer */}
      {activeAnalysis && (
        <div className="bg-[#0d1424] border border-rose-500/40 rounded-xl p-5 space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="text-[11px] uppercase tracking-wider text-rose-300 font-semibold">
                AI Video Intelligence Briefing · {activeAnalysis.channel_name}
              </div>
              <h3 className="text-sm font-semibold text-slate-100 mt-0.5">{activeAnalysis.title}</h3>
            </div>
            <button
              type="button"
              onClick={() => setActiveAnalysis(null)}
              className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-300"
            >
              Close
            </button>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">{activeAnalysis.executive_summary}</p>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-1.5">
              <div className="text-[11px] font-semibold uppercase text-cyan-300">Key Takeaways</div>
              <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                {activeAnalysis.key_takeaways.map((t, i) => (
                  <li key={i}>{t}</li>
                ))}
              </ul>
            </div>
            <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-1.5">
              <div className="text-[11px] font-semibold uppercase text-amber-300">Escalation Signals</div>
              <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                {activeAnalysis.escalation_signals.map((t, i) => (
                  <li key={i}>{t}</li>
                ))}
              </ul>
            </div>
            <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-1.5">
              <div className="text-[11px] font-semibold uppercase text-emerald-300">Market Angles</div>
              <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                {activeAnalysis.market_angles.length > 0 ? (
                  activeAnalysis.market_angles.map((t, i) => <li key={i}>{t}</li>)
                ) : (
                  <li className="text-slate-500">No direct market angle noted.</li>
                )}
              </ul>
            </div>
          </div>
        </div>
      )}

      {/* Video Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {(data?.videos ?? []).map((v) => (
          <div
            key={v.video_id}
            className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden flex flex-col justify-between"
          >
            <div>
              {v.thumbnail_url && (
                <a href={v.video_url} target="_blank" rel="noreferrer" className="block relative aspect-video bg-slate-950">
                  <img
                    src={v.thumbnail_url}
                    alt={v.title}
                    className="w-full h-full object-cover"
                    loading="lazy"
                  />
                  <span className="absolute top-2 left-2 px-2 py-0.5 rounded bg-slate-950/85 border border-slate-700 text-[10px] font-medium text-slate-200">
                    {THEATER_LABELS[v.theater] || v.theater}
                  </span>
                </a>
              )}
              <div className="p-3.5 space-y-1.5">
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span className="font-semibold text-slate-300">{v.channel_name}</span>
                  <span>{formatRelativeTime(v.published_at)}</span>
                </div>
                <div className="text-xs font-semibold text-slate-100 line-clamp-2 leading-snug">
                  {v.title}
                </div>
              </div>
            </div>

            <div className="px-3.5 pb-3.5 flex items-center gap-2">
              <button
                type="button"
                disabled={analyzingId === v.video_id}
                onClick={() => void handleAnalyzeVideo(v)}
                className={`flex-1 inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
                  v.analyzed
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200 hover:bg-emerald-500/25"
                    : "bg-rose-500/15 border-rose-500/40 text-rose-200 hover:bg-rose-500/25"
                } disabled:opacity-50`}
              >
                <Sparkles className="w-3.5 h-3.5" />
                {analyzingId === v.video_id
                  ? "Analyzing..."
                  : v.analyzed
                  ? "View AI Briefing"
                  : "AI Briefing"}
              </button>
              <a
                href={v.video_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-300"
              >
                <Youtube className="w-3.5 h-3.5 text-rose-400" />
                <ExternalLink className="w-3 h-3" />
              </a>
            </div>
          </div>
        ))}
      </div>

      {(data?.videos ?? []).length === 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
          {loading ? "Loading OSINT YouTube briefings..." : "No videos matched this theater filter."}
        </div>
      )}
    </div>
  );
};
