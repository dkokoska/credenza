import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Clock,
  ExternalLink,
  Link2,
  Loader2,
  Sparkles,
  Star,
  Trash2,
  Video,
  X,
} from "lucide-react";
import { chefApi } from "../api";
import type { ChefGuideItem } from "../types";
import { buildYouTubeEmbedUrl, extractYouTubeVideoId } from "../utils";

interface Props {
  guide: ChefGuideItem | null;
  onClose: () => void;
  onUpdated?: (updated: ChefGuideItem) => void;
  onDeleted?: (guideId: number) => void;
}

const TRACK_BADGE_CLS: Record<string, string> = {
  "Knife Skills": "bg-cyan-500/15 text-cyan-300 border-cyan-500/35",
  "Heat & Methods": "bg-orange-500/15 text-orange-300 border-orange-500/35",
  "Sauces & Flavor": "bg-amber-500/15 text-amber-300 border-amber-500/35",
  "Equipment Mastery": "bg-slate-500/20 text-slate-200 border-slate-500/40",
  "Baking & Dough": "bg-rose-500/15 text-rose-300 border-rose-500/35",
  "Food Science": "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
};

export const GuideDrawerModal: React.FC<Props> = ({
  guide,
  onClose,
  onUpdated,
  onDeleted,
}) => {
  const [editingVideo, setEditingVideo] = useState(false);
  const [videoUrlInput, setVideoUrlInput] = useState("");
  const [videoTitleInput, setVideoTitleInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!guide) return;
    setVideoUrlInput(guide.video_url || "");
    setVideoTitleInput(guide.video_title || "");
    setEditingVideo(false);
    setError(null);
  }, [guide?.id]);

  if (!guide) return null;

  const videoId = extractYouTubeVideoId(guide.video_url);
  const trackCls =
    TRACK_BADGE_CLS[guide.track] || "bg-orange-500/15 text-orange-300 border-orange-500/35";

  const handleToggleFavorite = async () => {
    setBusy(true);
    setError(null);
    try {
      const updated = await chefApi.updateSchoolGuide(guide.id, { favorite: !guide.favorite });
      onUpdated?.(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed updating favorite");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveVideo = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const updated = await chefApi.updateSchoolGuide(guide.id, {
        video_url: videoUrlInput.trim(),
        video_title: videoTitleInput.trim(),
      });
      onUpdated?.(updated);
      setEditingVideo(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid YouTube URL");
    } finally {
      setBusy(false);
    }
  };

  const handleClearVideo = async () => {
    setBusy(true);
    setError(null);
    try {
      const updated = await chefApi.updateSchoolGuide(guide.id, {
        video_url: "",
        video_title: "",
      });
      setVideoUrlInput("");
      setVideoTitleInput("");
      onUpdated?.(updated);
      setEditingVideo(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed removing video");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async () => {
    if (!guide.is_custom) return;
    setBusy(true);
    try {
      await chefApi.deleteSchoolGuide(guide.id);
      onDeleted?.(guide.id);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed deleting guide");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5"
      onClick={onClose}
    >
      <div
        className="w-full max-w-3xl max-h-[90vh] overflow-y-auto bg-[#0d1424] border border-slate-700/80 rounded-2xl shadow-2xl p-5 sm:p-6 space-y-5"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className={`px-2.5 py-0.5 rounded-full border font-semibold ${trackCls}`}>
                {guide.track}
              </span>
              <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-slate-300">
                {guide.difficulty}
              </span>
              <span className="inline-flex items-center gap-1 text-slate-400">
                <Clock className="w-3.5 h-3.5" /> {guide.read_minutes} min read
              </span>
              {guide.is_custom && (
                <span className="px-2 py-0.5 rounded-full bg-purple-500/15 border border-purple-500/35 text-purple-300">
                  Custom Guide
                </span>
              )}
            </div>
            <h2 className="text-xl sm:text-2xl font-bold text-slate-50">{guide.title}</h2>
            {guide.summary && <p className="text-sm text-slate-300">{guide.summary}</p>}
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={handleToggleFavorite}
              disabled={busy}
              className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition"
              title={guide.favorite ? "Remove bookmark" : "Bookmark guide"}
            >
              <Star
                className={`w-4 h-4 ${guide.favorite ? "fill-amber-400 text-amber-400" : ""}`}
              />
            </button>
            {guide.is_custom && (
              <button
                type="button"
                onClick={handleDelete}
                disabled={busy}
                className="p-2 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 transition"
                title="Delete custom guide"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition"
              title="Close"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {error && (
          <div className="px-3 py-2 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {error}
          </div>
        )}

        {/* Video Demo Section */}
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-orange-300">
              <Video className="w-4 h-4" />
              <span>{videoId ? guide.video_title || "YouTube Technique Demo" : "YouTube Video Demo"}</span>
            </div>
            <div className="flex items-center gap-2">
              {guide.video_url && (
                <a
                  href={guide.video_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-xs text-slate-400 hover:text-orange-300 inline-flex items-center gap-1"
                >
                  Open YouTube <ExternalLink className="w-3 h-3" />
                </a>
              )}
              <button
                type="button"
                onClick={() => setEditingVideo((v) => !v)}
                className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 inline-flex items-center gap-1"
              >
                <Link2 className="w-3.5 h-3.5 text-orange-400" />
                {videoId ? "Change Video" : "Pin YouTube Demo"}
              </button>
            </div>
          </div>

          {videoId && (
            <div className="aspect-video w-full rounded-xl overflow-hidden bg-black border border-slate-800">
              <iframe
                src={buildYouTubeEmbedUrl(videoId)}
                title={guide.video_title || guide.title}
                className="w-full h-full"
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                allowFullScreen
              />
            </div>
          )}

          {editingVideo && (
            <form onSubmit={handleSaveVideo} className="grid grid-cols-1 sm:grid-cols-12 gap-2 pt-1">
              <input
                type="text"
                value={videoUrlInput}
                onChange={(e) => setVideoUrlInput(e.target.value)}
                placeholder="Paste YouTube URL or 11-char ID (e.g. https://youtu.be/...)"
                className="sm:col-span-6 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder-slate-500"
              />
              <input
                type="text"
                value={videoTitleInput}
                onChange={(e) => setVideoTitleInput(e.target.value)}
                placeholder="Optional demo label"
                className="sm:col-span-3 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder-slate-500"
              />
              <div className="sm:col-span-3 flex items-center gap-1.5">
                <button
                  type="submit"
                  disabled={busy}
                  className="flex-1 px-3 py-2 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center justify-center gap-1"
                >
                  {busy && <Loader2 className="w-3 h-3 animate-spin" />}
                  Save
                </button>
                {guide.video_url && (
                  <button
                    type="button"
                    onClick={handleClearVideo}
                    disabled={busy}
                    className="px-2.5 py-2 rounded-lg bg-slate-800 hover:bg-rose-500/20 text-xs text-rose-300"
                  >
                    Clear
                  </button>
                )}
              </div>
            </form>
          )}
        </div>

        {/* Why It Works */}
        {guide.why_it_works && (
          <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/25 space-y-1">
            <div className="text-xs font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5" /> Why It Works
            </div>
            <p className="text-sm text-slate-200 leading-relaxed">{guide.why_it_works}</p>
          </div>
        )}

        {/* Step-by-Step Cues */}
        {guide.steps.length > 0 && (
          <div className="space-y-2.5">
            <h3 className="text-xs font-bold uppercase tracking-wider text-orange-300 flex items-center gap-1.5">
              <BookOpen className="w-3.5 h-3.5" /> Step-by-Step Cues
            </h3>
            <ol className="space-y-2.5">
              {guide.steps.map((st) => (
                <li
                  key={st.step_num}
                  className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 space-y-1.5"
                >
                  <div className="text-xs font-bold text-orange-300">
                    {st.step_num}. {st.title || `Step ${st.step_num}`}
                  </div>
                  <p className="text-sm text-slate-200 leading-relaxed">{st.detail}</p>
                  {st.sensory_cue && (
                    <div className="text-xs text-amber-200/90 bg-amber-500/10 border border-amber-500/20 rounded-lg px-2.5 py-1.5 inline-flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                      <span>
                        <span className="font-semibold">Sensory cue:</span> {st.sensory_cue}
                      </span>
                    </div>
                  )}
                </li>
              ))}
            </ol>
          </div>
        )}

        {/* Common Mistakes & Fixes */}
        {guide.mistakes.length > 0 && (
          <div className="space-y-2.5">
            <h3 className="text-xs font-bold uppercase tracking-wider text-rose-300 flex items-center gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5" /> Common Mistakes &amp; Quick Fixes
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {guide.mistakes.map((m, idx) => (
                <div
                  key={idx}
                  className="p-3 rounded-xl bg-slate-900/70 border border-slate-800 space-y-1.5 text-xs"
                >
                  <div className="text-rose-300 font-semibold">Mistake: {m.mistake}</div>
                  <div className="text-emerald-300">Fix: {m.fix}</div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Auto-link keywords */}
        {guide.keywords.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[11px] text-slate-400">
            <span className="uppercase tracking-wider font-semibold mr-1">Auto-linked triggers:</span>
            {guide.keywords.map((kw) => (
              <span
                key={kw}
                className="px-2 py-0.5 rounded-md bg-slate-900 border border-slate-800 text-slate-300"
              >
                {kw}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
