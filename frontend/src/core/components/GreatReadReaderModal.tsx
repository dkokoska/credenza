import React, { useEffect, useRef, useState } from "react";
import { Bookmark, BookOpen, Check, ExternalLink, Loader2, NotebookPen, RefreshCw, Sparkles, X } from "lucide-react";
import { coreApi } from "../api";
import { metisApi } from "../metis/api";
import type { GreatReadArticle, GreatReadReaderResponse, GreatReadTldr } from "../types";

type Props = {
  article: GreatReadArticle | null;
  onClose: () => void;
  isSaved?: boolean;
  onToggleBookmark?: (article: GreatReadArticle) => void;
  onMarkedRead?: (articleId: string) => void;
};

type FontScale = "sm" | "md" | "lg";

const FONT_SCALE_STORAGE_KEY = "credenza_great_read_font_scale";

function loadFontScale(): FontScale {
  try {
    const raw = localStorage.getItem(FONT_SCALE_STORAGE_KEY);
    if (raw === "sm" || raw === "md" || raw === "lg") return raw;
  } catch {
    // ignore storage failures
  }
  return "md";
}

const BODY_SCALE_CLASS: Record<FontScale, string> = {
  sm: "text-[15.5px] leading-[1.72]",
  md: "text-[17px] leading-[1.78]",
  lg: "text-[19px] leading-[1.82]",
};

export const GreatReadReaderModal: React.FC<Props> = ({
  article,
  onClose,
  isSaved,
  onToggleBookmark,
  onMarkedRead,
}) => {
  const [readerDoc, setReaderDoc] = useState<GreatReadReaderResponse | null>(null);
  const [tldr, setTldr] = useState<GreatReadTldr | null>(null);
  const [loading, setLoading] = useState(false);
  const [tldrBusy, setTldrBusy] = useState(false);
  const [savingPad, setSavingPad] = useState(false);
  const [savedPad, setSavedPad] = useState(false);
  const [imgFailed, setImgFailed] = useState(false);
  const [errMsg, setErrMsg] = useState("");
  const [tldrErr, setTldrErr] = useState("");
  const [fontScale, setFontScale] = useState<FontScale>(() => loadFontScale());
  const onMarkedReadRef = useRef(onMarkedRead);
  onMarkedReadRef.current = onMarkedRead;

  const articleUrl = article?.url || "";
  const articleId = article?.id || "";

  useEffect(() => {
    if (!articleUrl) {
      setReaderDoc(null);
      setTldr(null);
      setErrMsg("");
      setTldrErr("");
      setImgFailed(false);
      setSavedPad(false);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setErrMsg("");
    setTldrErr("");
    setImgFailed(false);
    setSavedPad(false);
    setReaderDoc(null);
    setTldr(null);

    coreApi
      .getGreatReadReader(articleUrl, false)
      .then((res) => {
        if (cancelled) return;
        setReaderDoc(res);
        setTldr(res.tldr ?? null);
        if (articleId) onMarkedReadRef.current?.(articleId);
      })
      .catch((err) => {
        if (cancelled) return;
        setErrMsg(err instanceof Error ? err.message : "Could not load in-app reader view.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [articleUrl, articleId]);

  useEffect(() => {
    if (!articleUrl) return;
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [articleUrl, onClose]);

  const updateFontScale = (next: FontScale) => {
    setFontScale(next);
    try {
      localStorage.setItem(FONT_SCALE_STORAGE_KEY, next);
    } catch {
      // ignore storage failures
    }
  };

  const stepFontScale = (delta: -1 | 1) => {
    const order: FontScale[] = ["sm", "md", "lg"];
    const idx = order.indexOf(fontScale);
    const nextIdx = Math.max(0, Math.min(order.length - 1, idx + delta));
    updateFontScale(order[nextIdx]);
  };

  const handleGenerateTldr = async (force = false) => {
    if (!article || tldrBusy) return;
    setTldrBusy(true);
    setTldrErr("");
    try {
      const res = await coreApi.generateGreatReadTldr({
        url: readerDoc?.url || article.url,
        title: readerDoc?.title || article.title,
        force,
      });
      setTldr(res);
    } catch (err) {
      setTldrErr(err instanceof Error ? err.message : "Failed to summarize essay.");
    } finally {
      setTldrBusy(false);
    }
  };

  const handleSendToDeskPad = async () => {
    if (!article || savingPad) return;
    setSavingPad(true);
    try {
      const displayTitle = readerDoc?.title || article.title;
      const displaySource = readerDoc?.source || article.source;
      const lines = [
        `### ${displayTitle} (${displaySource})`,
        `Link: ${readerDoc?.url || article.url}`,
      ];
      if (tldr?.headline_takeaway) {
        lines.push(`Takeaway: ${tldr.headline_takeaway}`);
      }
      if (tldr?.bullets?.length) {
        for (const b of tldr.bullets) {
          lines.push(`- ${b}`);
        }
      } else if (readerDoc?.deck || article.deck) {
        lines.push(readerDoc?.deck || article.deck);
      }
      await metisApi.manageDeskPad({
        action: "append",
        content: lines.join("\n"),
        updated_by: "user",
      });
      setSavedPad(true);
      window.setTimeout(() => setSavedPad(false), 2600);
    } catch (err) {
      setTldrErr(err instanceof Error ? err.message : "Could not append to Desk Pad.");
    } finally {
      setSavingPad(false);
    }
  };

  if (!article) return null;

  const displayTitle = readerDoc?.title || article.title;
  const displayDeck = readerDoc?.deck || article.deck;
  const displaySource = readerDoc?.source || article.source;
  const displayKicker = readerDoc?.kicker || article.kicker;
  const displayTopic = readerDoc?.topic || article.topic;
  const displayAuthor = readerDoc?.author || article.author;
  const displayMinutes = readerDoc?.read_minutes || article.read_minutes || 6;
  const displayImage = readerDoc?.lead_image || article.image_url;
  const displayUrl = readerDoc?.url || article.url;
  const blocks = readerDoc?.blocks || [];
  let dropcapApplied = false;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-2 sm:p-5"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-label={`Reader view: ${displayTitle}`}
    >
      <div className="w-full max-w-3xl max-h-[92vh] overflow-y-auto rounded-lg border border-slate-700/80 bg-[#0d1118] text-slate-100 shadow-2xl">
        {/* Sticky Reader Toolbar */}
        <div className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/90 bg-[#0d1118]/95 backdrop-blur px-4 sm:px-6 py-3">
          <div className="flex flex-wrap items-center gap-2 text-[10.5px] uppercase tracking-[0.16em] text-slate-400">
            <span className="inline-flex items-center gap-1.5 text-amber-300 font-semibold">
              <BookOpen className="w-3.5 h-3.5" />
              Reader Edition
            </span>
            <span className="text-slate-600">·</span>
            <span className="text-slate-200 font-semibold">{displaySource}</span>
            {displayTopic && (
              <>
                <span className="text-slate-600">·</span>
                <span className="px-1.5 py-0.5 rounded bg-slate-800/90 border border-slate-700/70 text-slate-300">
                  {displayTopic}
                </span>
              </>
            )}
            <span className="text-slate-600">·</span>
            <span>{displayMinutes} min</span>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <div className="inline-flex items-center rounded border border-slate-700/80 bg-slate-900/80 text-[11px] font-mono">
              <button
                type="button"
                onClick={() => stepFontScale(-1)}
                disabled={fontScale === "sm"}
                className="px-2 py-1 text-slate-300 hover:text-white disabled:opacity-35 transition-colors"
                title="Smaller body type"
              >
                A-
              </button>
              <span className="h-3.5 w-px bg-slate-700/80" />
              <button
                type="button"
                onClick={() => stepFontScale(1)}
                disabled={fontScale === "lg"}
                className="px-2 py-1 text-slate-300 hover:text-white disabled:opacity-35 transition-colors"
                title="Larger body type"
              >
                A+
              </button>
            </div>

            <button
              type="button"
              onClick={() => handleGenerateTldr(Boolean(tldr))}
              disabled={loading || tldrBusy || blocks.length === 0}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-amber-500/45 bg-amber-950/35 hover:bg-amber-900/45 text-[11px] font-semibold text-amber-200 disabled:opacity-45 transition-colors"
              title={tldr ? "Regenerate 3-Bullet TL;DR" : "Generate on-demand 3-Bullet TL;DR"}
            >
              {tldrBusy ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : tldr ? (
                <RefreshCw className="w-3.5 h-3.5" />
              ) : (
                <Sparkles className="w-3.5 h-3.5" />
              )}
              {tldr ? "Refresh TL;DR" : "3-Bullet TL;DR"}
            </button>

            <button
              type="button"
              onClick={handleSendToDeskPad}
              disabled={savingPad}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-cyan-500/40 bg-cyan-950/30 hover:bg-cyan-900/40 text-[11px] font-semibold text-cyan-200 disabled:opacity-50 transition-colors"
              title="Append takeaway & link to Metis Desk Pad"
            >
              {savedPad ? <Check className="w-3.5 h-3.5 text-emerald-300" /> : <NotebookPen className="w-3.5 h-3.5" />}
              {savedPad ? "Saved ✓" : "→ Desk Pad"}
            </button>

            {onToggleBookmark && (
              <button
                type="button"
                onClick={() => onToggleBookmark(article)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11px] font-semibold transition-colors ${
                  (isSaved ?? Boolean(article.saved))
                    ? "border-amber-400/60 bg-amber-500/20 text-amber-200"
                    : "border-slate-700 bg-slate-900/80 hover:border-amber-500/45 text-slate-200 hover:text-amber-200"
                }`}
                title={(isSaved ?? Boolean(article.saved)) ? "Remove from Saved Reads" : "Bookmark article to Saved Reads"}
              >
                <Bookmark
                  className={`w-3.5 h-3.5 ${(isSaved ?? Boolean(article.saved)) ? "fill-amber-300 text-amber-300" : ""}`}
                />
                {(isSaved ?? Boolean(article.saved)) ? "Saved" : "Save"}
              </button>
            )}

            <a
              href={displayUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-700 bg-slate-900/80 hover:border-slate-500 text-[11px] font-semibold text-slate-200 transition-colors"
            >
              Original <ExternalLink className="w-3 h-3" />
            </a>

            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded border border-slate-700/80 bg-slate-900/80 text-slate-400 hover:text-white hover:border-slate-500 transition-colors"
              aria-label="Close reader modal"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Essay Header & Body */}
        <article className="px-5 sm:px-10 py-6 sm:py-8">
          <div className="text-[10.5px] uppercase tracking-[0.2em] text-amber-300/90 font-semibold mb-2">
            {displayKicker || "The Great Read"}
          </div>

          <h2 className="font-broadsheet-display text-2xl sm:text-[32px] font-bold leading-[1.15] text-slate-50 tracking-[-0.015em]">
            {displayTitle}
          </h2>

          {displayDeck && (
            <p className="font-broadsheet-body italic text-[16px] sm:text-[17px] leading-[1.55] text-slate-300 mt-3 border-l-2 border-amber-500/40 pl-3.5">
              {displayDeck}
            </p>
          )}

          <div className="mt-4 pb-4 border-b border-slate-800 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px] text-slate-400">
            {displayAuthor && (
              <span>
                By <span className="text-slate-200 font-medium">{displayAuthor}</span>
              </span>
            )}
            {displayAuthor && readerDoc?.word_count ? <span className="text-slate-600">·</span> : null}
            {readerDoc?.word_count ? (
              <span>{readerDoc.word_count.toLocaleString()} words extracted</span>
            ) : null}
            {readerDoc?.cached && (
              <>
                <span className="text-slate-600">·</span>
                <span className="text-emerald-300/80">Local Reader Cache</span>
              </>
            )}
          </div>

          {tldrErr && (
            <div className="mt-4 rounded border border-rose-500/40 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-200">
              {tldrErr}
            </div>
          )}

          {tldr && (
            <section className="mt-5 rounded-md border border-amber-500/35 bg-[#131823] p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                <span className="inline-flex items-center gap-1.5 text-[10.5px] uppercase tracking-[0.18em] text-amber-300 font-bold">
                  <Sparkles className="w-3.5 h-3.5" /> 3-Bullet TL;DR
                </span>
                {(tldr.provider || tldr.model) && (
                  <span className="text-[10px] font-mono text-slate-400">
                    {tldr.provider ? `${tldr.provider}` : ""}
                    {tldr.model ? ` · ${tldr.model}` : ""}
                    {tldr.cached ? " · cached" : ""}
                  </span>
                )}
              </div>
              {tldr.headline_takeaway && (
                <p className="font-broadsheet-body font-semibold text-[15px] text-slate-100 leading-snug mb-2.5">
                  {tldr.headline_takeaway}
                </p>
              )}
              <ul className="space-y-2 text-[14px] text-slate-200 leading-relaxed">
                {tldr.bullets.map((bullet, idx) => (
                  <li key={idx} className="flex items-start gap-2.5">
                    <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0" />
                    <span>{bullet}</span>
                  </li>
                ))}
              </ul>
              {tldr.why_it_matters && (
                <p className="mt-3 pt-2.5 border-t border-slate-800/90 text-[13px] italic text-slate-300">
                  Why it matters: {tldr.why_it_matters}
                </p>
              )}
            </section>
          )}

          {displayImage && !imgFailed && (
            <figure className="mt-5 mb-6 overflow-hidden p-1.5 rounded border border-slate-600/80 bg-[#0f172a] ring-1 ring-inset ring-amber-400/20 shadow-[0_8px_24px_rgba(0,0,0,0.45)]">
              <img
                src={displayImage}
                alt={displayTitle}
                className="w-full max-h-[340px] object-cover border border-slate-700/80 rounded-sm"
                loading="lazy"
                onError={() => setImgFailed(true)}
              />
            </figure>
          )}

          {loading ? (
            <div className="py-12 flex flex-col items-center justify-center gap-3 text-slate-400 text-sm">
              <Loader2 className="w-6 h-6 animate-spin text-amber-300" />
              <span>Setting broadsheet galley from {displaySource}…</span>
            </div>
          ) : errMsg ? (
            <div className="mt-5 rounded-md border border-slate-700/80 bg-slate-900/60 p-5 text-sm text-slate-300 space-y-3">
              <p className="text-amber-200 font-medium">
                Clean reader extraction was unavailable for this piece: {errMsg}
              </p>
              <a
                href={displayUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-amber-500/45 bg-amber-950/35 text-xs font-semibold text-amber-200 hover:bg-amber-900/45"
              >
                Open Original Essay on {displaySource} <ExternalLink className="w-3.5 h-3.5" />
              </a>
            </div>
          ) : (
            <div className={`mt-5 space-y-4 font-broadsheet-body text-slate-200 ${BODY_SCALE_CLASS[fontScale]}`}>
              {blocks.map((block, idx) => {
                if (block.type === "h2") {
                  return (
                    <h3
                      key={idx}
                      className="font-broadsheet-display text-xl sm:text-[22px] font-bold text-slate-50 pt-3 pb-1 border-b border-slate-800/70"
                    >
                      {block.text}
                    </h3>
                  );
                }
                if (block.type === "h3") {
                  return (
                    <h4 key={idx} className="font-broadsheet-display text-lg font-bold text-slate-100 pt-2">
                      {block.text}
                    </h4>
                  );
                }
                if (block.type === "blockquote") {
                  return (
                    <blockquote
                      key={idx}
                      className="my-4 border-l-2 border-amber-400/60 pl-4 italic text-slate-300"
                    >
                      {block.text}
                    </blockquote>
                  );
                }
                const useDropcap = !dropcapApplied;
                if (useDropcap) dropcapApplied = true;
                return (
                  <p key={idx} className={useDropcap ? "broadsheet-dropcap" : ""}>
                    {block.text}
                  </p>
                );
              })}
            </div>
          )}
        </article>
      </div>
    </div>
  );
};
