import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  BookmarkPlus,
  Briefcase,
  ChefHat,
  ChevronDown,
  FolderPlus,
  Gamepad2,
  Loader2,
  Plus,
  Scale,
  Send,
  ShieldAlert,
  TrendingUp,
} from "lucide-react";
import { request } from "../../../core/http";

export interface ReelSendTargetVideo {
  videoId: string;
  title: string;
  channelId?: string | null;
  channelTitle?: string;
  thumbnailUrl?: string | null;
  publishedAt?: string | null;
  folderName?: string | null;
  credenzaApps?: string[] | null;
  briefSummary?: string | null;
  briefTakeaways?: string[] | null;
}

export interface ReelSendResult {
  appLabel: string;
  message: string;
  targetHash: string;
}

interface CaseSummary {
  id: number;
  title: string;
  theater?: string;
}

interface Props {
  video: ReelSendTargetVideo;
  variant?: "icon" | "button";
  align?: "left" | "right";
  label?: string;
  onSent?: (result: ReelSendResult) => void;
  onError?: (err: string) => void;
}

type SuggestedApp = "alpha" | "briefcase" | "sidequest" | "chef" | null;

function inferSuggestedApp(video: ReelSendTargetVideo): SuggestedApp {
  const tokens = [
    ...(video.credenzaApps || []),
    video.folderName || "",
  ]
    .join(" ")
    .toLowerCase();

  if (/(alpha|market|finance|stock|invest)/.test(tokens)) return "alpha";
  if (/(news|geopolitic|intel|world|homeland|briefcase)/.test(tokens)) return "briefcase";
  if (/(sidequest|gaming|game)/.test(tokens)) return "sidequest";
  if (/(food|cook|recipe|chef|kitchen)/.test(tokens)) return "chef";
  return null;
}

function formatTickers(raw: unknown): string {
  if (!raw || typeof raw !== "object") return "";
  const obj = raw as Record<string, unknown>;
  const list = obj.tickers_mentioned ?? obj.mentioned_tickers;
  if (!Array.isArray(list) || list.length === 0) return "";
  const labels = list
    .map((item) => {
      if (typeof item === "string") return item.trim();
      if (item && typeof item === "object") {
        const rec = item as Record<string, unknown>;
        return String(rec.symbol || rec.ticker || "").trim();
      }
      return "";
    })
    .filter(Boolean)
    .slice(0, 5);
  return labels.join(", ");
}

function buildCaseNote(video: ReelSendTargetVideo): string {
  const summary = (video.briefSummary || "").trim();
  const takeaways = (video.briefTakeaways || []).map((t) => t.trim()).filter(Boolean);
  if (!summary && takeaways.length === 0) return "Pinned from Reel.";
  const lines: string[] = [];
  if (summary) lines.push(summary);
  if (takeaways.length > 0) {
    if (lines.length > 0) lines.push("");
    lines.push("Key Takeaways:");
    for (const t of takeaways.slice(0, 6)) {
      lines.push(`- ${t}`);
    }
  }
  return lines.join("\n");
}

export const SendToAppMenu: React.FC<Props> = ({
  video,
  variant = "button",
  align = "right",
  label = "Send to",
  onSent,
  onError,
}) => {
  const [open, setOpen] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [showCases, setShowCases] = useState(false);
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [casesLoading, setCasesLoading] = useState(false);
  const [newCaseTitle, setNewCaseTitle] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);

  const suggested = useMemo(() => inferSuggestedApp(video), [video]);
  const ytUrl = `https://www.youtube.com/watch?v=${video.videoId}`;
  const thumbUrl = video.thumbnailUrl || `https://i.ytimg.com/vi/${video.videoId}/hqdefault.jpg`;

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(ev.target as Node)) {
        setOpen(false);
        setShowCases(false);
        setLocalError(null);
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setOpen(false);
        setShowCases(false);
        setLocalError(null);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const loadCases = async () => {
    setCasesLoading(true);
    setLocalError(null);
    try {
      const list = await request<CaseSummary[]>("/api/sitroom/cases", { noCache: true });
      setCases(Array.isArray(list) ? list : []);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Could not load Briefcase cases.";
      setLocalError(msg);
    } finally {
      setCasesLoading(false);
    }
  };

  const handleToggleOpen = (e: React.MouseEvent) => {
    e.stopPropagation();
    setLocalError(null);
    setOpen((prev) => {
      const next = !prev;
      if (!next) setShowCases(false);
      return next;
    });
  };

  const finishSuccess = (result: ReelSendResult) => {
    setOpen(false);
    setShowCases(false);
    setNewCaseTitle("");
    setLocalError(null);
    onSent?.(result);
  };

  const finishError = (err: unknown, fallback: string) => {
    const msg = err instanceof Error ? err.message : fallback;
    setLocalError(msg);
    onError?.(msg);
  };

  const sendToAlpha = async () => {
    setBusyAction("alpha");
    setLocalError(null);
    try {
      const res = await request<Record<string, unknown>>("/api/youtube/analyze", {
        method: "POST",
        body: JSON.stringify({ url: ytUrl, force_refresh: false, local_only: false }),
        timeoutMs: 120000,
      });
      const tickers = formatTickers(res);
      finishSuccess({
        appLabel: "Alpha",
        message: tickers
          ? `Analyzed & saved to Alpha (${tickers})`
          : "Analyzed & saved to Alpha",
        targetHash: "#/youtube",
      });
    } catch (err) {
      finishError(err, "Alpha analysis failed.");
    } finally {
      setBusyAction(null);
    }
  };

  const sendToBriefcaseIntel = async () => {
    setBusyAction("briefcase_intel");
    setLocalError(null);
    try {
      await request("/api/sitroom/youtube/analyze", {
        method: "POST",
        body: JSON.stringify({
          url_or_id: video.videoId,
          title: video.title,
          channel_name: video.channelTitle || "YouTube",
          force: false,
        }),
        timeoutMs: 120000,
      });
      finishSuccess({
        appLabel: "Briefcase",
        message: "Analyzed & saved to Briefcase Video Intel",
        targetHash: "#/sitroom/video",
      });
    } catch (err) {
      finishError(err, "Briefcase video intel failed.");
    } finally {
      setBusyAction(null);
    }
  };

  const pinToCase = async (caseId: number, caseTitle: string) => {
    setBusyAction(`case_${caseId}`);
    setLocalError(null);
    try {
      await request(`/api/sitroom/cases/${caseId}/items`, {
        method: "POST",
        body: JSON.stringify({
          item_type: "video",
          title: video.title,
          subtitle: video.channelTitle || "YouTube",
          url: ytUrl,
          source: video.channelTitle || "Reel",
          theater: "global",
          severity: "moderate",
          occurred_at: video.publishedAt || "",
          metadata: {
            video_id: video.videoId,
            channel_id: video.channelId || "",
            from: "reel",
          },
          analyst_note: buildCaseNote(video),
        }),
      });
      finishSuccess({
        appLabel: "Briefcase",
        message: `Pinned to Case "${caseTitle}"`,
        targetHash: "#/sitroom/cases",
      });
    } catch (err) {
      finishError(err, "Could not pin to Briefcase case.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleCreateAndPinCase = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = newCaseTitle.trim();
    if (!clean) return;
    setBusyAction("new_case");
    setLocalError(null);
    try {
      const created = await request<CaseSummary>("/api/sitroom/cases", {
        method: "POST",
        body: JSON.stringify({ title: clean, theater: "global", summary: "", notes: "" }),
      });
      await pinToCase(created.id, created.title);
    } catch (err) {
      finishError(err, "Could not create Briefcase case.");
      setBusyAction(null);
    }
  };

  const sendToSidequest = async () => {
    setBusyAction("sidequest");
    setLocalError(null);
    try {
      await request("/api/sidequest/videos/watch-later", {
        method: "POST",
        body: JSON.stringify({
          video_key: `yt:${video.videoId}`,
          source: "youtube",
          title: video.title,
          channel_name: video.channelTitle || "YouTube",
          thumbnail_url: thumbUrl,
          watch_url: ytUrl,
          embed_kind: "youtube",
          embed_target: video.videoId,
          published_at: video.publishedAt || "",
        }),
      });
      finishSuccess({
        appLabel: "Sidequest",
        message: "Saved to Sidequest Watch Later",
        targetHash: "#/sidequest/videos",
      });
    } catch (err) {
      finishError(err, "Could not save to Sidequest.");
    } finally {
      setBusyAction(null);
    }
  };

  const sendToZettel = async () => {
    setBusyAction("metis_zettel");
    setLocalError(null);
    try {
      const res = await request<{ ok: boolean; title: string; target_hash?: string }>(
        `/api/reel/videos/${encodeURIComponent(video.videoId)}/save-zettel`,
        {
          method: "POST",
          body: JSON.stringify({ generate_brief: true }),
          timeoutMs: 180000,
        }
      );
      finishSuccess({
        appLabel: "Zettelkasten",
        message: `Saved "${res.title}" to Metis Zettelkasten`,
        targetHash: res.target_hash || "#/metis?tab=zettel",
      });
    } catch (err) {
      finishError(err, "Could not save to Metis Zettelkasten.");
    } finally {
      setBusyAction(null);
    }
  };

  const openDebateWithMetis = () => {
    const ch = video.channelTitle || "YouTube";
    const summarySnippet = (video.briefSummary || "").trim().slice(0, 140);
    const topic = summarySnippet ? `${video.title} (${ch}) — ${summarySnippet}` : `${video.title} (${ch})`;
    const targetHash = `#/metis?tab=debate&mode=open&topic=${encodeURIComponent(topic.slice(0, 260))}&foil=contrarian`;
    finishSuccess({
      appLabel: "Debate Desk",
      message: "Opening Debate Desk for this video",
      targetHash,
    });
    window.location.hash = targetHash;
  };

  const sendToChefExtract = async () => {
    setBusyAction("chef_extract");
    setLocalError(null);
    try {
      await request("/api/chef/import/youtube", {
        method: "POST",
        body: JSON.stringify({ url: ytUrl }),
        timeoutMs: 120000,
      });
      finishSuccess({
        appLabel: "Chef",
        message: "Recipe extracted & saved to Chef Vault",
        targetHash: "#/chef/vault",
      });
    } catch (err) {
      finishError(err, "Chef recipe extraction failed.");
    } finally {
      setBusyAction(null);
    }
  };

  const sendToChefSaveVideo = async () => {
    setBusyAction("chef_video");
    setLocalError(null);
    try {
      await request("/api/chef/school/videos/save", {
        method: "POST",
        body: JSON.stringify({
          video_url: ytUrl,
          title: video.title,
          channel_name: video.channelTitle || "YouTube",
          channel_id: video.channelId || "",
          style: "General",
          thumbnail_url: thumbUrl,
          published_at: video.publishedAt || "",
          notes: video.briefSummary || "",
        }),
      });
      finishSuccess({
        appLabel: "Chef",
        message: "Saved to Chef Kitchen School",
        targetHash: "#/chef/school",
      });
    } catch (err) {
      finishError(err, "Could not save to Chef Kitchen School.");
    } finally {
      setBusyAction(null);
    }
  };

  const isBusy = busyAction !== null;

  const badge = (key: SuggestedApp) =>
    suggested === key ? (
      <span className="ml-auto px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9px] font-bold uppercase tracking-wide text-cyan-300">
        Suggested
      </span>
    ) : null;

  return (
    <div ref={rootRef} className="relative inline-flex shrink-0" onClick={(e) => e.stopPropagation()}>
      {variant === "icon" ? (
        <button
          type="button"
          onClick={handleToggleOpen}
          title="Send to Alpha, Briefcase, Sidequest, or Chef"
          className={`p-1 rounded-md border transition ${
            open
              ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
              : "bg-slate-950 hover:bg-cyan-500/15 border-slate-800 hover:border-cyan-500/40 text-slate-400 hover:text-cyan-300"
          }`}
        >
          {isBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
        </button>
      ) : (
        <button
          type="button"
          onClick={handleToggleOpen}
          disabled={isBusy}
          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${
            open
              ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
              : "bg-slate-950 hover:bg-slate-800 border-slate-800 hover:border-cyan-500/40 text-slate-200"
          }`}
        >
          {isBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Send className="w-3 h-3 text-cyan-300" />}
          <span>{label}</span>
          <ChevronDown className="w-3 h-3 opacity-75" />
        </button>
      )}

      {open && (
        <div
          className={`absolute top-full mt-1.5 z-50 w-64 rounded-xl bg-[#0d1424] border border-slate-700/90 shadow-2xl p-1.5 text-xs ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
            Send Video To…
          </div>

          <button
            type="button"
            disabled={isBusy}
            onClick={() => void sendToAlpha()}
            className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/90 disabled:opacity-50 flex items-center gap-2 text-slate-200 transition"
          >
            {busyAction === "alpha" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-emerald-300 shrink-0" />
            ) : (
              <TrendingUp className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
            )}
            <div className="min-w-0 flex-1">
              <div className="font-semibold leading-tight">Alpha</div>
              <div className="text-[10px] text-slate-400 leading-tight">Analyze tickers &amp; sentiment</div>
            </div>
            {badge("alpha")}
          </button>

          <button
            type="button"
            disabled={isBusy}
            onClick={() => void sendToBriefcaseIntel()}
            className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/90 disabled:opacity-50 flex items-center gap-2 text-slate-200 transition"
          >
            {busyAction === "briefcase_intel" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-300 shrink-0" />
            ) : (
              <ShieldAlert className="w-3.5 h-3.5 text-amber-400 shrink-0" />
            )}
            <div className="min-w-0 flex-1">
              <div className="font-semibold leading-tight">Briefcase Intel</div>
              <div className="text-[10px] text-slate-400 leading-tight">Run geopolitics video analysis</div>
            </div>
            {badge("briefcase")}
          </button>

          <button
            type="button"
            disabled={isBusy}
            onClick={() => {
              const next = !showCases;
              setShowCases(next);
              if (next && cases.length === 0) void loadCases();
            }}
            className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/90 disabled:opacity-50 flex items-center gap-2 text-slate-200 transition"
          >
            <Briefcase className="w-3.5 h-3.5 text-amber-300 shrink-0" />
            <div className="min-w-0 flex-1">
              <div className="font-semibold leading-tight">Briefcase Case…</div>
              <div className="text-[10px] text-slate-400 leading-tight">
                {video.briefSummary ? "Pin video + AI Brief note" : "Pin video to dossier"}
              </div>
            </div>
            <ChevronDown className={`w-3 h-3 text-slate-500 transition ${showCases ? "rotate-180" : ""}`} />
          </button>

          {showCases && (
            <div className="mx-1 my-1 p-2 rounded-lg bg-slate-950/90 border border-slate-800 space-y-1.5">
              {casesLoading ? (
                <div className="text-[11px] text-slate-400 flex items-center gap-1.5 py-1">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  Loading cases…
                </div>
              ) : cases.length > 0 ? (
                <div className="max-h-32 overflow-y-auto space-y-0.5 pr-0.5">
                  {cases.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      disabled={isBusy}
                      onClick={() => void pinToCase(c.id, c.title)}
                      className="w-full text-left px-2 py-1 rounded hover:bg-slate-800 text-[11px] text-slate-200 flex items-center gap-1.5 truncate disabled:opacity-50"
                    >
                      {busyAction === `case_${c.id}` ? (
                        <Loader2 className="w-3 h-3 animate-spin shrink-0 text-amber-300" />
                      ) : (
                        <FolderPlus className="w-3 h-3 shrink-0 text-amber-400/80" />
                      )}
                      <span className="truncate">{c.title}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="text-[10.5px] text-slate-500">No cases yet — create one below.</div>
              )}

              <form onSubmit={(e) => void handleCreateAndPinCase(e)} className="flex gap-1 pt-1 border-t border-slate-800/80">
                <input
                  type="text"
                  value={newCaseTitle}
                  onChange={(e) => setNewCaseTitle(e.target.value)}
                  placeholder="+ New case title…"
                  className="flex-1 min-w-0 px-2 py-1 rounded bg-slate-900 border border-slate-700/80 text-[11px] text-slate-100 placeholder-slate-500 focus:outline-none focus:border-amber-500/60"
                />
                <button
                  type="submit"
                  disabled={!newCaseTitle.trim() || isBusy}
                  className="px-2 py-1 rounded bg-amber-500 hover:bg-amber-400 disabled:opacity-40 text-slate-950 text-[10.5px] font-bold inline-flex items-center gap-0.5 shrink-0"
                >
                  {busyAction === "new_case" ? <Loader2 className="w-3 h-3 animate-spin" /> : <Plus className="w-3 h-3" />}
                  Pin
                </button>
              </form>
            </div>
          )}

          <div className="my-1 border-t border-slate-800/80" />

          <div className="my-1 border-t border-slate-800/80" />

          <button
            type="button"
            disabled={isBusy}
            onClick={() => void sendToZettel()}
            className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/90 disabled:opacity-50 flex items-center gap-2 text-slate-200 transition"
          >
            {busyAction === "metis_zettel" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-300 shrink-0" />
            ) : (
              <BookmarkPlus className="w-3.5 h-3.5 text-amber-400 shrink-0" />
            )}
            <div className="min-w-0 flex-1">
              <div className="font-semibold leading-tight">Metis · Save to Zettelkasten</div>
              <div className="text-[10px] text-slate-400 leading-tight">Distill into linked memory slip</div>
            </div>
          </button>

          <button
            type="button"
            disabled={isBusy}
            onClick={openDebateWithMetis}
            className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/90 disabled:opacity-50 flex items-center gap-2 text-slate-200 transition"
          >
            <Scale className="w-3.5 h-3.5 text-violet-400 shrink-0" />
            <div className="min-w-0 flex-1">
              <div className="font-semibold leading-tight">Metis · Debate Video</div>
              <div className="text-[10px] text-slate-400 leading-tight">Open Debate Desk on thesis</div>
            </div>
          </button>

          <button
            type="button"
            disabled={isBusy}
            onClick={() => void sendToSidequest()}
            className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/90 disabled:opacity-50 flex items-center gap-2 text-slate-200 transition"
          >
            {busyAction === "sidequest" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-violet-300 shrink-0" />
            ) : (
              <Gamepad2 className="w-3.5 h-3.5 text-violet-400 shrink-0" />
            )}
            <div className="min-w-0 flex-1">
              <div className="font-semibold leading-tight">Sidequest</div>
              <div className="text-[10px] text-slate-400 leading-tight">Save to Watch Later</div>
            </div>
            {badge("sidequest")}
          </button>

          <button
            type="button"
            disabled={isBusy}
            onClick={() => void sendToChefExtract()}
            className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/90 disabled:opacity-50 flex items-center gap-2 text-slate-200 transition"
          >
            {busyAction === "chef_extract" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-orange-300 shrink-0" />
            ) : (
              <ChefHat className="w-3.5 h-3.5 text-orange-400 shrink-0" />
            )}
            <div className="min-w-0 flex-1">
              <div className="font-semibold leading-tight">Chef · Extract Recipe</div>
              <div className="text-[10px] text-slate-400 leading-tight">AI parse recipe into Vault</div>
            </div>
            {badge("chef")}
          </button>

          <button
            type="button"
            disabled={isBusy}
            onClick={() => void sendToChefSaveVideo()}
            className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/90 disabled:opacity-50 flex items-center gap-2 text-slate-200 transition"
          >
            {busyAction === "chef_video" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-orange-300 shrink-0" />
            ) : (
              <ChefHat className="w-3.5 h-3.5 text-orange-300/80 shrink-0" />
            )}
            <div className="min-w-0 flex-1">
              <div className="font-semibold leading-tight">Chef · Save Video</div>
              <div className="text-[10px] text-slate-400 leading-tight">Bookmark in Kitchen School</div>
            </div>
          </button>

          {localError && (
            <div className="mt-1 px-2 py-1.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-[10.5px] text-rose-200 leading-snug">
              {localError}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
