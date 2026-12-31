import React, { useEffect, useRef, useState } from "react";
import {
  Check,
  ExternalLink,
  FileSpreadsheet,
  GitCompare,
  Mic,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Youtube,
} from "lucide-react";
import { api } from "../api";
import type {
  EarningsCallAnalysisResponse,
  EarningsCallSearchResponse,
  EarningsCallSearchResult,
  FilingBriefResponse,
  OfficialYouTubeChannelResponse,
  SecFilingDiffResponse,
  SecFilingItem,
  SecFilingsResponse,
} from "../types";

interface Props {
  symbol: string;
  companyWebsite?: string | null;
  officialYoutube: OfficialYouTubeChannelResponse | null;
  onOfficialYoutubeUpdated: (next: OfficialYouTubeChannelResponse) => void;
}

function tonePill(tone?: string): string {
  switch (tone) {
    case "Bullish":
    case "Confident":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Constructive":
      return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
    case "Cautious":
    case "Defensive":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    default:
      return "bg-slate-800 border-slate-700 text-slate-300";
  }
}

function formBadge(form: string, isEarnings: boolean): string {
  if (isEarnings) return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (form === "10-Q") return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
  if (form === "10-K") return "bg-violet-500/15 border-violet-500/40 text-violet-300";
  return "bg-slate-800 border-slate-700 text-slate-300";
}

export const SecFilingsAndCallCard: React.FC<Props> = ({
  symbol,
  companyWebsite,
  officialYoutube,
  onOfficialYoutubeUpdated,
}) => {
  const mountedRef = useRef(true);
  const symbolRef = useRef(symbol);
  symbolRef.current = symbol;
  const callCardRef = useRef<HTMLDivElement | null>(null);

  const [filingsRes, setFilingsRes] = useState<SecFilingsResponse | null>(null);
  const [filingsLoading, setFilingsLoading] = useState(false);
  const [filingsError, setFilingsError] = useState<string | null>(null);

  const [activeBrief, setActiveBrief] = useState<FilingBriefResponse | null>(null);
  const [summarizingAcc, setSummarizingAcc] = useState<string | null>(null);
  const [briefError, setBriefError] = useState<string | null>(null);

  const [callBrief, setCallBrief] = useState<EarningsCallAnalysisResponse | null>(null);
  const [callInputOpen, setCallInputOpen] = useState(false);
  const [callMode, setCallMode] = useState<"youtube" | "transcript">("youtube");
  const [youtubeUrl, setYoutubeUrl] = useState("");
  const [transcriptText, setTranscriptText] = useState("");
  const [quarterLabel, setQuarterLabel] = useState("");
  const [callLoading, setCallLoading] = useState(false);
  const [callError, setCallError] = useState<string | null>(null);

  const [callSearchOpen, setCallSearchOpen] = useState(false);
  const [callSearchQuery, setCallSearchQuery] = useState("");
  const [callSearchLoading, setCallSearchLoading] = useState(false);
  const [callSearchError, setCallSearchError] = useState<string | null>(null);
  const [callSearchRes, setCallSearchRes] = useState<EarningsCallSearchResponse | null>(null);
  const [analyzingVideoId, setAnalyzingVideoId] = useState<string | null>(null);
  const [brokenThumbs, setBrokenThumbs] = useState<Record<string, boolean>>({});

  const [followingYt, setFollowingYt] = useState(false);
  const [ytRefreshLoading, setYtRefreshLoading] = useState(false);
  const [ytError, setYtError] = useState<string | null>(null);

  const [filingDiff, setFilingDiff] = useState<SecFilingDiffResponse | null>(null);
  const [diffLoadingForm, setDiffLoadingForm] = useState<"10-Q" | "10-K" | null>(null);
  const [diffError, setDiffError] = useState<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    setFilingsRes(null);
    setFilingsError(null);
    setActiveBrief(null);
    setSummarizingAcc(null);
    setBriefError(null);
    setCallBrief(null);
    setCallInputOpen(false);
    setYoutubeUrl("");
    setTranscriptText("");
    setQuarterLabel("");
    setCallError(null);
    setCallSearchOpen(false);
    setCallSearchQuery("");
    setCallSearchLoading(false);
    setCallSearchError(null);
    setCallSearchRes(null);
    setAnalyzingVideoId(null);
    setBrokenThumbs({});
    setYtError(null);
    setFilingDiff(null);
    setDiffLoadingForm(null);
    setDiffError(null);

    api
      .getCachedEarningsCall(symbol)
      .then((res) => {
        if (active && res) setCallBrief(res);
      })
      .catch(() => {});

    api
      .getCachedSecFilingDiff(symbol)
      .then((res) => {
        if (active && res) setFilingDiff(res);
      })
      .catch(() => {});

    return () => {
      active = false;
    };
  }, [symbol]);

  const loadFilings = async (forceRefresh = false) => {
    const reqSymbol = symbol;
    setFilingsLoading(true);
    setFilingsError(null);
    try {
      const res = await api.getSecFilings(reqSymbol, forceRefresh);
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setFilingsRes(res);
      if (res.latest_brief && !activeBrief) {
        setActiveBrief(res.latest_brief);
      }
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setFilingsError(err instanceof Error ? err.message : "Failed to load SEC filings");
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setFilingsLoading(false);
      }
    }
  };

  const handleSummarizeFiling = async (item: SecFilingItem, forceRefresh = false) => {
    const reqSymbol = symbol;
    setSummarizingAcc(item.accession_number);
    setBriefError(null);
    try {
      const brief = await api.summarizeSecFiling(reqSymbol, {
        accession_number: item.accession_number,
        form: item.form,
        primary_document: item.primary_document,
        filing_url: item.filing_url,
        filing_date: item.filing_date,
        force_refresh: forceRefresh,
      });
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setActiveBrief(brief);
      setFilingsRes((prev) => {
        if (!prev) return prev;
        const prevDate = prev.latest_brief?.filing_date;
        const nextLatest =
          !prev.latest_brief || !prevDate || !item.filing_date || item.filing_date >= prevDate
            ? brief
            : prev.latest_brief;
        return {
          ...prev,
          latest_brief: nextLatest,
          filings: prev.filings.map((f) =>
            f.accession_number === item.accession_number ? { ...f, has_summary: true } : f
          ),
        };
      });
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setBriefError(err instanceof Error ? err.message : "Failed to summarize filing");
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setSummarizingAcc(null);
      }
    }
  };

  const handleSearchCalls = async (customQuery?: string, scrollIntoView = false) => {
    const reqSymbol = symbol;
    setCallSearchOpen(true);
    setCallSearchLoading(true);
    setCallSearchError(null);
    setCallError(null);
    if (scrollIntoView) {
      window.setTimeout(() => {
        callCardRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 40);
    }
    try {
      const res = await api.searchEarningsCalls(reqSymbol, customQuery, 8);
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setCallSearchRes(res);
      setCallSearchQuery(res.query);
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setCallSearchError(err instanceof Error ? err.message : "Failed to search YouTube calls");
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setCallSearchLoading(false);
      }
    }
  };

  const handleAnalyzeSearchResult = async (item: EarningsCallSearchResult) => {
    const reqSymbol = symbol;
    setAnalyzingVideoId(item.video_id);
    setCallLoading(true);
    setCallError(null);
    try {
      const res = await api.analyzeEarningsCall(reqSymbol, {
        youtube_url: item.video_url,
        quarter_label: item.inferred_quarter || undefined,
        force_refresh: true,
      });
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setCallBrief(res);
      setCallSearchOpen(false);
      setCallInputOpen(false);
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setCallError(
        err instanceof Error
          ? `${err.message} — try another result or paste a transcript.`
          : "Failed to analyze selected earnings call"
      );
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setAnalyzingVideoId(null);
        setCallLoading(false);
      }
    }
  };

  const handleAnalyzeCall = async (e: React.FormEvent) => {
    e.preventDefault();
    const reqSymbol = symbol;
    setCallLoading(true);
    setCallError(null);
    try {
      const res = await api.analyzeEarningsCall(reqSymbol, {
        youtube_url: callMode === "youtube" ? youtubeUrl.trim() : undefined,
        transcript_text: callMode === "transcript" ? transcriptText.trim() : undefined,
        quarter_label: quarterLabel.trim() || undefined,
        force_refresh: true,
      });
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setCallBrief(res);
      setCallInputOpen(false);
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setCallError(err instanceof Error ? err.message : "Failed to analyze earnings call");
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setCallLoading(false);
      }
    }
  };

  const handleFollowYouTube = async () => {
    const channelUrl = officialYoutube?.channel_url;
    if (!channelUrl || !officialYoutube) return;
    const reqSymbol = symbol;
    const ytSnapshot = officialYoutube;
    setFollowingYt(true);
    setYtError(null);
    try {
      await api.addYouTubeChannel(channelUrl, "Company IR");
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      onOfficialYoutubeUpdated({ ...ytSnapshot, is_followed: true });
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setYtError(err instanceof Error ? err.message : "Failed to follow channel");
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setFollowingYt(false);
      }
    }
  };

  const handleRefreshYouTube = async () => {
    const reqSymbol = symbol;
    setYtRefreshLoading(true);
    setYtError(null);
    try {
      const res = await api.getOfficialYouTube(reqSymbol, companyWebsite, true);
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      onOfficialYoutubeUpdated(res);
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setYtError(err instanceof Error ? err.message : "Failed to refresh channel lookup");
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setYtRefreshLoading(false);
      }
    }
  };

  const handleDiffFilings = async (form: "10-Q" | "10-K", forceRefresh = false) => {
    const reqSymbol = symbol;
    setDiffLoadingForm(form);
    setDiffError(null);
    try {
      const res = await api.diffSecFilings(reqSymbol, { form, force_refresh: forceRefresh });
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setFilingDiff(res);
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setDiffError(err instanceof Error ? err.message : `Failed to diff YoY ${form} filings`);
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setDiffLoadingForm(null);
      }
    }
  };

  return (
    <div className="space-y-5">
      {/* Official Company YouTube Channel Bar */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Youtube className="w-4 h-4 text-rose-400 shrink-0" />
          <div>
            <div className="text-xs font-semibold text-slate-100">
              Official YouTube &amp; Investor Relations Video
            </div>
            <div className="text-[11px] text-slate-400">
              {officialYoutube?.channel_url ? (
                <span>
                  Discovered channel:{" "}
                  <a
                    href={officialYoutube.channel_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-rose-300 hover:text-rose-200 underline decoration-dotted"
                  >
                    {officialYoutube.channel_handle || officialYoutube.channel_url}
                  </a>
                </span>
              ) : (
                "No official channel link embedded on the company homepage"
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {ytError && <span className="text-rose-400">{ytError}</span>}
          {officialYoutube?.channel_url && (
            <>
              <a
                href={officialYoutube.channel_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 font-semibold transition"
              >
                Open Channel <ExternalLink className="w-3 h-3" />
              </a>
              <button
                type="button"
                disabled={followingYt || officialYoutube.is_followed}
                onClick={() => void handleFollowYouTube()}
                className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
                  officialYoutube.is_followed
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                    : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-cyan-300"
                }`}
                title="Add this company's YouTube channel to Analyst Video Zone"
              >
                {officialYoutube.is_followed ? (
                  <>
                    <Check className="w-3.5 h-3.5" /> Followed in Video Zone
                  </>
                ) : (
                  <>
                    <Plus className="w-3.5 h-3.5" />
                    {followingYt ? "Adding..." : "Follow in Video Zone"}
                  </>
                )}
              </button>
            </>
          )}
          <button
            type="button"
            disabled={callSearchLoading}
            onClick={() => void handleSearchCalls(undefined, true)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 font-semibold transition disabled:opacity-50"
            title="Search YouTube for earnings calls and analyze inline"
          >
            <Search className={`w-3 h-3 ${callSearchLoading ? "animate-pulse" : ""}`} />
            {callSearchLoading ? "Searching..." : "Search Calls"}
          </button>
          {officialYoutube?.search_url && (
            <a
              href={officialYoutube.search_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 font-medium transition"
              title="Open YouTube search in a new tab"
            >
              YouTube <ExternalLink className="w-3 h-3" />
            </a>
          )}
          <button
            type="button"
            disabled={ytRefreshLoading}
            onClick={() => void handleRefreshYouTube()}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 disabled:opacity-50"
            title="Re-scan company homepage for official YouTube channel"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${ytRefreshLoading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* SEC Quarterly & Annual Filings + Earnings Call Analyzer Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        {/* Left: SEC 10-Q / 10-K / 8-K Filings & Gemini Filing Brief */}
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <FileSpreadsheet className="w-4 h-4 text-cyan-400 shrink-0" />
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  SEC Quarterly &amp; Annual Reports (10-Q / 10-K / 8-K)
                </h3>
                <p className="text-[11px] text-slate-400">
                  Direct EDGAR filings &amp; on-demand Gemini summaries (Exhibit 99.1 &amp; MD&amp;A)
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                disabled={diffLoadingForm !== null}
                onClick={() => void handleDiffFilings("10-Q", false)}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition disabled:opacity-50"
                title="Compare latest 10-Q MD&A and Risk Factors vs prior year with Gemini"
              >
                <GitCompare className={`w-3.5 h-3.5 text-amber-300 ${diffLoadingForm === "10-Q" ? "animate-spin" : ""}`} />
                {diffLoadingForm === "10-Q" ? "Diffing..." : "Diff YoY 10-Q"}
              </button>

              <button
                type="button"
                disabled={diffLoadingForm !== null}
                onClick={() => void handleDiffFilings("10-K", false)}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition disabled:opacity-50"
                title="Compare latest 10-K MD&A and Risk Factors vs prior year with Gemini"
              >
                <GitCompare className={`w-3.5 h-3.5 text-indigo-300 ${diffLoadingForm === "10-K" ? "animate-spin" : ""}`} />
                {diffLoadingForm === "10-K" ? "Diffing..." : "Diff YoY 10-K"}
              </button>

              <button
                type="button"
                disabled={filingsLoading}
                onClick={() => void loadFilings(filingsRes !== null)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold transition disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${filingsLoading ? "animate-spin" : ""}`} />
                {filingsLoading
                  ? "Loading..."
                  : filingsRes === null
                  ? "Load SEC Filings"
                  : "Refresh"}
              </button>
            </div>
          </div>

          {filingsError && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {filingsError}
            </div>
          )}
          {briefError && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {briefError}
            </div>
          )}
          {diffError && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {diffError}
            </div>
          )}

          {filingsRes === null && !filingsLoading && (
            <div className="py-6 px-4 text-center text-xs text-slate-400 border border-dashed border-slate-800 rounded-lg">
              Click <span className="text-cyan-300 font-semibold">Load SEC Filings</span> to fetch
              official 10-Q quarterly reports, 10-K annual reports, and 8-K earnings releases for{" "}
              {symbol}.
            </div>
          )}

          {filingsRes !== null && filingsRes.filings.length === 0 && (
            <div className="py-6 px-4 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-lg">
              No SEC EDGAR 10-Q / 10-K / 8-K filings found for {symbol} (foreign ADR, ETF, or crypto).
            </div>
          )}

          {filingsRes !== null && filingsRes.filings.length > 0 && (
            <div className="divide-y divide-slate-800/70 max-h-72 overflow-y-auto pr-1">
              {filingsRes.filings.map((f) => {
                const isBusy = summarizingAcc === f.accession_number;
                const isSelected = activeBrief?.accession_number === f.accession_number;
                return (
                  <div
                    key={f.accession_number}
                    className={`py-2.5 px-2 rounded flex flex-wrap items-center justify-between gap-2 text-xs ${
                      isSelected ? "bg-cyan-500/10" : "hover:bg-slate-800/35"
                    }`}
                  >
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${formBadge(
                            f.form,
                            f.is_earnings_release
                          )}`}
                        >
                          {f.is_earnings_release ? "8-K Earnings" : f.form}
                        </span>
                        <span className="tabular-nums font-semibold text-slate-200">
                          {f.filing_date}
                        </span>
                        {f.report_date && (
                          <span className="text-[11px] text-slate-500 tabular-nums">
                            Period: {f.report_date}
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-400 truncate max-w-[300px]">
                        {f.description}
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <a
                        href={f.filing_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200"
                      >
                        SEC <ExternalLink className="w-3 h-3" />
                      </a>
                      <button
                        type="button"
                        disabled={Boolean(summarizingAcc)}
                        onClick={() => void handleSummarizeFiling(f, false)}
                        className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border text-[11px] font-semibold transition disabled:opacity-50 ${
                          f.has_summary
                            ? "bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/40 text-emerald-300"
                            : "bg-cyan-500/15 hover:bg-cyan-500/25 border-cyan-500/40 text-cyan-300"
                        }`}
                      >
                        <Sparkles className={`w-3 h-3 ${isBusy ? "animate-spin" : ""}`} />
                        {isBusy ? "Reading..." : f.has_summary ? "View Brief" : "Summarize"}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {activeBrief && (
            <div className="p-3.5 rounded-lg bg-[#0d1424] border border-cyan-500/35 space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-cyan-300">
                    {activeBrief.form} AI Brief
                  </span>
                  <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${tonePill(activeBrief.tone)}`}>
                    {activeBrief.tone}
                  </span>
                </div>
                <span className="text-[10px] text-slate-500">
                  {new Date(activeBrief.generated_at).toLocaleDateString()}
                </span>
              </div>
              <div className="font-semibold text-slate-100">{activeBrief.headline}</div>
              <p className="text-slate-300 leading-relaxed">{activeBrief.executive_summary}</p>

              {activeBrief.key_metrics.length > 0 && (
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-400 mb-1">
                    Key Reported Metrics
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {activeBrief.key_metrics.map((m, i) => (
                      <li key={i}>{m}</li>
                    ))}
                  </ul>
                </div>
              )}

              {activeBrief.guidance_updates.length > 0 && (
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-400 mb-1">
                    Guidance &amp; Outlook
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {activeBrief.guidance_updates.map((g, i) => (
                      <li key={i}>{g}</li>
                    ))}
                  </ul>
                </div>
              )}

              {activeBrief.risk_flags.length > 0 && (
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-rose-400 mb-1">
                    Filing Risk Flags
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {activeBrief.risk_flags.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {filingDiff && (
            <div className="p-3.5 rounded-lg bg-[#0d1424] border border-amber-500/35 space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-amber-300">
                    YoY {filingDiff.form} Filing Diff
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded border text-[10px] font-bold ${
                      filingDiff.risk_drift === "Escalating"
                        ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                        : filingDiff.risk_drift === "Improving"
                        ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                        : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                    }`}
                  >
                    Risk Drift: {filingDiff.risk_drift}
                  </span>
                  <span className="text-[10px] text-slate-400 tabular-nums">
                    {filingDiff.current_filing_date} vs {filingDiff.prior_filing_date}
                  </span>
                </div>
                <button
                  type="button"
                  disabled={diffLoadingForm !== null}
                  onClick={() => void handleDiffFilings(filingDiff.form === "10-K" ? "10-K" : "10-Q", true)}
                  className="text-[10px] text-cyan-400 hover:text-cyan-300 underline"
                >
                  Re-run
                </button>
              </div>

              <div className="font-semibold text-slate-100">{filingDiff.headline}</div>
              <p className="text-slate-300 leading-relaxed">{filingDiff.executive_summary}</p>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
                {filingDiff.demand_and_backlog_shifts.length > 0 && (
                  <div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-400 mb-1">
                      Demand &amp; Backlog Shifts
                    </div>
                    <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                      {filingDiff.demand_and_backlog_shifts.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {filingDiff.margin_and_pricing_shifts.length > 0 && (
                  <div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-amber-300 mb-1">
                      Margin &amp; Pricing Shifts
                    </div>
                    <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                      {filingDiff.margin_and_pricing_shifts.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {filingDiff.new_risk_factors.length > 0 && (
                  <div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-rose-400 mb-1">
                      New / Escalated Risk Factors
                    </div>
                    <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                      {filingDiff.new_risk_factors.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {filingDiff.customer_concentration_changes.length > 0 && (
                  <div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-violet-300 mb-1">
                      Customer Concentration Shifts
                    </div>
                    <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                      {filingDiff.customer_concentration_changes.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              {filingDiff.removed_or_eased_risks.length > 0 && (
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-400 mb-1">
                    Eased / Removed Risks
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {filingDiff.removed_or_eased_risks.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Right: Earnings Call Transcript / YouTube Call Analyzer */}
        <div ref={callCardRef} className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3.5 scroll-mt-24">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Mic className="w-4 h-4 text-amber-400 shrink-0" />
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  Earnings Call Transcript &amp; Q&amp;A Analyzer
                </h3>
                <p className="text-[11px] text-slate-400">
                  Find a YouTube earnings call in 1 click or paste a link / transcript for Gemini
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                disabled={callSearchLoading}
                onClick={() => {
                  if (callSearchOpen && callSearchRes) {
                    setCallSearchOpen(false);
                  } else {
                    void handleSearchCalls(callSearchQuery || undefined, false);
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold transition disabled:opacity-50"
              >
                <Search className={`w-3.5 h-3.5 ${callSearchLoading ? "animate-pulse" : ""}`} />
                {callSearchLoading ? "Searching..." : callSearchOpen ? "Hide Search" : "Find Calls"}
              </button>

              <button
                type="button"
                onClick={() => setCallInputOpen((v) => !v)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-xs font-semibold transition"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {callInputOpen ? "Hide Form" : callBrief ? "Paste URL / Text" : "Analyze Call"}
              </button>
            </div>
          </div>

          {callError && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {callError}
            </div>
          )}

          {callSearchOpen && (
            <div className="p-3 rounded-lg bg-slate-950/85 border border-cyan-500/30 space-y-3 text-xs">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleSearchCalls(callSearchQuery, false);
                }}
                className="flex flex-wrap items-center gap-2"
              >
                <div className="relative flex-1 min-w-[180px]">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    value={callSearchQuery}
                    onChange={(e) => setCallSearchQuery(e.target.value)}
                    placeholder={`${symbol} earnings call...`}
                    className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                  />
                </div>
                <button
                  type="submit"
                  disabled={callSearchLoading}
                  className="px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 font-semibold disabled:opacity-50"
                >
                  {callSearchLoading ? "Searching..." : "Search"}
                </button>
                {(callSearchRes?.search_url || officialYoutube?.search_url) && (
                  <a
                    href={callSearchRes?.search_url || officialYoutube?.search_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 font-medium"
                  >
                    YouTube <ExternalLink className="w-3 h-3" />
                  </a>
                )}
              </form>

              {callSearchError && (
                <div className="p-2 rounded bg-rose-500/10 border border-rose-500/35 text-rose-300">
                  {callSearchError}
                </div>
              )}

              {callSearchLoading && !callSearchRes && (
                <div className="py-5 text-center text-slate-400">
                  Searching YouTube for {symbol} earnings calls...
                </div>
              )}

              {!callSearchLoading && callSearchRes && callSearchRes.results.length === 0 && (
                <div className="py-4 text-center text-slate-500 border border-dashed border-slate-800 rounded-lg">
                  No matching videos found. Try refining the query above or paste a URL manually.
                </div>
              )}

              {callSearchRes && callSearchRes.results.length > 0 && (
                <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
                  {callSearchRes.results.map((item) => {
                    const isAnalyzingThis = analyzingVideoId === item.video_id;
                    const thumbBroken = Boolean(brokenThumbs[item.video_id]);
                    return (
                      <div
                        key={item.video_id}
                        className="flex flex-col sm:flex-row sm:items-center gap-2.5 p-2 rounded-lg bg-slate-900/90 border border-slate-800 hover:border-slate-700 transition"
                      >
                        <div className="relative w-full sm:w-28 h-24 sm:h-16 rounded overflow-hidden bg-slate-950 shrink-0 flex items-center justify-center border border-slate-800">
                          {thumbBroken ? (
                            <Youtube className="w-5 h-5 text-slate-600" />
                          ) : (
                            <img
                              src={item.thumbnail_url}
                              alt=""
                              loading="lazy"
                              onError={() =>
                                setBrokenThumbs((prev) => ({ ...prev, [item.video_id]: true }))
                              }
                              className="w-full h-full object-cover"
                            />
                          )}
                          {item.duration_text && (
                            <span className="absolute bottom-1 right-1 px-1 py-0.5 rounded bg-black/80 text-[10px] font-semibold text-slate-100 tabular-nums leading-none">
                              {item.duration_text}
                            </span>
                          )}
                        </div>

                        <div className="flex-1 min-w-0 space-y-1">
                          <div className="font-medium text-slate-100 leading-snug line-clamp-2">
                            {item.title}
                          </div>
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[10.5px] text-slate-400">
                            {item.channel_name && <span>{item.channel_name}</span>}
                            {item.published_text && <span>• {item.published_text}</span>}
                            {item.view_count_text && <span>• {item.view_count_text}</span>}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            {item.is_likely_call && (
                              <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-[10px] font-bold">
                                Likely Call
                              </span>
                            )}
                            {item.inferred_quarter && (
                              <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 text-cyan-300 text-[10px] font-semibold tabular-nums">
                                {item.inferred_quarter}
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="flex sm:flex-col items-center sm:items-end gap-1.5 shrink-0">
                          <button
                            type="button"
                            disabled={callLoading}
                            onClick={() => void handleAnalyzeSearchResult(item)}
                            className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold text-[11px] disabled:opacity-50 transition whitespace-nowrap"
                          >
                            <Sparkles className={`w-3 h-3 ${isAnalyzingThis ? "animate-spin" : ""}`} />
                            {isAnalyzingThis ? "Analyzing..." : "Analyze"}
                          </button>
                          <a
                            href={item.video_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 text-[10.5px] font-medium whitespace-nowrap"
                          >
                            Watch <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {callInputOpen && (
            <form
              onSubmit={(e) => void handleAnalyzeCall(e)}
              className="p-3.5 rounded-lg bg-slate-950/80 border border-slate-800 space-y-3 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="inline-flex rounded-lg bg-slate-900 border border-slate-800 p-0.5">
                  <button
                    type="button"
                    onClick={() => setCallMode("youtube")}
                    className={`px-2.5 py-1 rounded-md font-semibold transition ${
                      callMode === "youtube"
                        ? "bg-cyan-500/20 text-cyan-300"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    YouTube Call URL
                  </button>
                  <button
                    type="button"
                    onClick={() => setCallMode("transcript")}
                    className={`px-2.5 py-1 rounded-md font-semibold transition ${
                      callMode === "transcript"
                        ? "bg-cyan-500/20 text-cyan-300"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Paste Transcript
                  </button>
                </div>

                <input
                  type="text"
                  value={quarterLabel}
                  onChange={(e) => setQuarterLabel(e.target.value)}
                  placeholder="Quarter (e.g. Q4 2026)"
                  className="w-36 px-2.5 py-1 rounded-md bg-slate-900 border border-slate-700 text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                />
              </div>

              {callMode === "youtube" ? (
                <input
                  type="text"
                  required
                  value={youtubeUrl}
                  onChange={(e) => setYoutubeUrl(e.target.value)}
                  placeholder="Paste YouTube earnings call or webcast URL..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                />
              ) : (
                <textarea
                  rows={5}
                  required
                  value={transcriptText}
                  onChange={(e) => setTranscriptText(e.target.value)}
                  placeholder={`Paste ${symbol} earnings call transcript text (prepared remarks & Q&A)...`}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                />
              )}

              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setCallInputOpen(false)}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 font-medium"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={callLoading}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold disabled:opacity-50"
                >
                  <Sparkles className={`w-3.5 h-3.5 ${callLoading ? "animate-spin" : ""}`} />
                  {callLoading ? "Analyzing Call..." : "Analyze Call with Gemini"}
                </button>
              </div>
            </form>
          )}

          {!callBrief && !callInputOpen && (
            <div className="py-6 px-4 text-center text-xs text-slate-400 border border-dashed border-slate-800 rounded-lg">
              No earnings call brief saved for {symbol}. Click{" "}
              <span className="text-amber-300 font-semibold">Analyze Call</span> to break down a
              YouTube webcast link or pasted call transcript for guidance, Q&amp;A pushback, and
              management tone.
            </div>
          )}

          {callBrief && (
            <div className="p-3.5 rounded-lg bg-[#0d1424] border border-amber-500/30 space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-amber-300">
                    {callBrief.quarter_label || "Earnings Call"} Brief
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded border text-[10px] font-bold ${tonePill(
                      callBrief.management_tone
                    )}`}
                  >
                    Tone: {callBrief.management_tone}
                  </span>
                  {callBrief.source_url && (
                    <a
                      href={callBrief.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[10px] text-cyan-400 hover:text-cyan-300"
                    >
                      Source <ExternalLink className="w-2.5 h-2.5" />
                    </a>
                  )}
                </div>
                <span className="text-[10px] text-slate-500">
                  {new Date(callBrief.generated_at).toLocaleDateString()}
                </span>
              </div>

              <div className="font-semibold text-slate-100">{callBrief.headline}</div>
              <p className="text-slate-300 leading-relaxed">{callBrief.executive_summary}</p>

              {callBrief.guidance_highlights.length > 0 && (
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-400 mb-1">
                    Guidance &amp; Outlook Commentary
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {callBrief.guidance_highlights.map((g, i) => (
                      <li key={i}>{g}</li>
                    ))}
                  </ul>
                </div>
              )}

              {callBrief.qa_pushback.length > 0 && (
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-400 mb-1">
                    Analyst Q&amp;A Pushback
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {callBrief.qa_pushback.map((q, i) => (
                      <li key={i}>{q}</li>
                    ))}
                  </ul>
                </div>
              )}

              {callBrief.key_quotes.length > 0 && (
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-amber-400 mb-1">
                    Notable Management Quotes
                  </div>
                  <ul className="space-y-1 text-slate-300 italic">
                    {callBrief.key_quotes.map((qt, i) => (
                      <li key={i} className="border-l-2 border-amber-500/40 pl-2">
                        &ldquo;{qt}&rdquo;
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {callBrief.red_flags.length > 0 && (
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-rose-400 mb-1">
                    Red Flags &amp; Headwinds
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {callBrief.red_flags.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
