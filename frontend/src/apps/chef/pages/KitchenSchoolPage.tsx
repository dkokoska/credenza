import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Bookmark,
  ChefHat,
  Clock,
  ExternalLink,
  Flame,
  GraduationCap,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Scale,
  Search,
  Sparkles,
  Star,
  Thermometer,
  Trash2,
  Video,
  X,
  Youtube,
} from "lucide-react";
import { chefApi } from "../api";
import { GuideDrawerModal } from "../components/GuideDrawerModal";
import {
  getHashQueryParam,
  setHashQueryParam,
  useBackClose,
} from "../../../core/navigation";
import type {
  ChefGuideItem,
  ChefReferenceData,
  ChefVideoItem,
  ChefYouTubeChannel,
} from "../types";
import { buildYouTubeEmbedUrl, extractYouTubeVideoId } from "../utils";

interface Props {
  hash?: string;
  onOpenCook: (recipeId: number) => void;
  onOpenRecipe: (recipeId: number) => void;
  onNavigateHash?: (hash: string) => void;
}

type SchoolSubTab = "videos" | "guides" | "reference";

const GUIDE_TRACKS = [
  "all",
  "Knife Skills",
  "Heat & Methods",
  "Sauces & Flavor",
  "Equipment Mastery",
  "Baking & Dough",
  "Food Science",
];

const CHANNEL_STYLE_SUGGESTIONS = [
  "Technique & Science",
  "Modern Weeknight",
  "Test Kitchen",
  "Everyday Classics",
  "Culinary School",
  "Italian",
  "Chinese & Wok",
  "Thai & SE Asian",
  "Japanese",
  "Mexican",
  "BBQ & Live Fire",
  "Baking & Pastry",
  "General",
];

export const KitchenSchoolPage: React.FC<Props> = ({
  hash,
  onOpenCook,
  onOpenRecipe,
  onNavigateHash,
}) => {
  const urlSubTab = useMemo(() => {
    const t = getHashQueryParam(hash ?? window.location.hash, "tab");
    return t === "guides" || t === "reference" ? t : "videos";
  }, [hash]);
  const [subTab, setSubTab] = useState<SchoolSubTab>(urlSubTab);

  useEffect(() => {
    setSubTab(urlSubTab);
  }, [urlSubTab]);

  const switchSubTab = (next: SchoolSubTab) => {
    setSubTab(next);
    onNavigateHash?.(
      next === "videos"
        ? "#/chef/school"
        : setHashQueryParam("#/chef/school", { tab: next })
    );
  };

  // Video Kitchen state
  const [channels, setChannels] = useState<ChefYouTubeChannel[]>([]);
  const [styles, setStyles] = useState<string[]>([]);
  const [videos, setVideos] = useState<ChefVideoItem[]>([]);
  const [savedCount, setSavedCount] = useState(0);
  const [videosLoading, setVideosLoading] = useState(false);
  const [videosError, setVideosError] = useState<string | null>(null);

  const [styleFilter, setStyleFilter] = useState("all");
  const [channelFilter, setChannelFilter] = useState("all");
  const [videoSearch, setVideoSearch] = useState("");
  const [savedOnly, setSavedOnly] = useState(false);

  const [activeVideo, setActiveVideo] = useState<ChefVideoItem | null>(null);
  const [adHocUrl, setAdHocUrl] = useState("");
  const [extractBusyId, setExtractBusyId] = useState<string | null>(null);
  const [extractNotice, setExtractNotice] = useState<{
    title: string;
    recipeId: number;
  } | null>(null);

  const [showChannelMgr, setShowChannelMgr] = useState(false);
  const [newChannelInput, setNewChannelInput] = useState("");
  const [newChannelStyle, setNewChannelStyle] = useState("Technique & Science");
  const [channelBusy, setChannelBusy] = useState(false);

  // Guides state
  const [guides, setGuides] = useState<ChefGuideItem[]>([]);
  const [guidesLoading, setGuidesLoading] = useState(false);
  const [guidesError, setGuidesError] = useState<string | null>(null);
  const [trackFilter, setTrackFilter] = useState("all");
  const [guideSearch, setGuideSearch] = useState("");
  const [guideFavOnly, setGuideFavOnly] = useState(false);
  const [selectedGuide, setSelectedGuide] = useState<ChefGuideItem | null>(null);

  useBackClose(Boolean(activeVideo), () => setActiveVideo(null), "chef-school-video");
  useBackClose(Boolean(selectedGuide), () => setSelectedGuide(null), "chef-school-guide");

  const [aiTopic, setAiTopic] = useState("");
  const [aiTrack, setAiTrack] = useState("Heat & Methods");
  const [aiVideoUrl, setAiVideoUrl] = useState("");
  const [aiGenerating, setAiGenerating] = useState(false);

  const [showNewGuideForm, setShowNewGuideForm] = useState(false);
  const [customTitle, setCustomTitle] = useState("");
  const [customTrack, setCustomTrack] = useState("Heat & Methods");
  const [customSummary, setCustomSummary] = useState("");
  const [customWhy, setCustomWhy] = useState("");
  const [customStepsText, setCustomStepsText] = useState("");
  const [customKeywords, setCustomKeywords] = useState("");
  const [customVideoUrl, setCustomVideoUrl] = useState("");
  const [savingCustomGuide, setSavingCustomGuide] = useState(false);

  // Reference state
  const [refData, setRefData] = useState<ChefReferenceData | null>(null);
  const [refLoading, setRefLoading] = useState(false);
  const [refSearch, setRefSearch] = useState("");

  const loadVideos = useCallback(
    async (forceRefresh = false) => {
      setVideosLoading(true);
      setVideosError(null);
      try {
        const res = await chefApi.getSchoolVideos({
          style: styleFilter,
          channel_id: channelFilter,
          q: videoSearch.trim(),
          saved_only: savedOnly,
          force_refresh: forceRefresh,
        });
        setChannels(res.channels);
        setStyles(res.styles);
        setVideos(res.videos);
        setSavedCount(res.saved_count);
      } catch (err) {
        setVideosError(err instanceof Error ? err.message : "Failed loading YouTube kitchen feeds");
      } finally {
        setVideosLoading(false);
      }
    },
    [styleFilter, channelFilter, videoSearch, savedOnly]
  );

  const loadGuides = useCallback(async () => {
    setGuidesLoading(true);
    setGuidesError(null);
    try {
      const items = await chefApi.listSchoolGuides({
        track: trackFilter,
        q: guideSearch.trim(),
        favorite_only: guideFavOnly,
      });
      setGuides(items);
    } catch (err) {
      setGuidesError(err instanceof Error ? err.message : "Failed loading technique guides");
    } finally {
      setGuidesLoading(false);
    }
  }, [trackFilter, guideSearch, guideFavOnly]);

  const loadReference = useCallback(async () => {
    if (refData) return;
    setRefLoading(true);
    try {
      const data = await chefApi.getSchoolReference();
      setRefData(data);
    } finally {
      setRefLoading(false);
    }
  }, [refData]);

  useEffect(() => {
    loadVideos(false);
  }, [styleFilter, channelFilter, savedOnly]);

  useEffect(() => {
    if (subTab === "guides") {
      loadGuides();
    } else if (subTab === "reference") {
      loadReference();
    }
  }, [subTab, trackFilter, guideFavOnly, loadGuides, loadReference]);

  const handleOpenAdHocVideo = (e: React.FormEvent) => {
    e.preventDefault();
    const vid = extractYouTubeVideoId(adHocUrl);
    if (!vid) {
      setVideosError("Please enter a valid YouTube URL or 11-character video ID.");
      return;
    }
    setVideosError(null);
    setActiveVideo({
      video_id: vid,
      title: `YouTube Video (${vid})`,
      channel_id: "",
      channel_name: "Custom Video",
      style: "Custom",
      thumbnail_url: `https://i.ytimg.com/vi/${vid}/hqdefault.jpg`,
      video_url: `https://www.youtube.com/watch?v=${vid}`,
      published_at: "",
      description: "",
      is_saved: false,
      linked_recipe_id: null,
    });
  };

  const handleToggleSaveVideo = async (v: ChefVideoItem) => {
    setVideosError(null);
    try {
      if (v.is_saved) {
        await chefApi.deleteSavedSchoolVideo(v.video_id);
        setVideos((prev) =>
          prev
            .map((item) => (item.video_id === v.video_id ? { ...item, is_saved: false } : item))
            .filter((item) => (savedOnly ? item.is_saved : true))
        );
        setSavedCount((c) => Math.max(0, c - 1));
        if (activeVideo?.video_id === v.video_id) {
          setActiveVideo({ ...activeVideo, is_saved: false });
        }
      } else {
        const saved = await chefApi.saveSchoolVideo({
          video_url: v.video_url,
          title: v.title,
          channel_name: v.channel_name,
          channel_id: v.channel_id,
          style: v.style,
          thumbnail_url: v.thumbnail_url,
          published_at: v.published_at,
          recipe_id: v.linked_recipe_id ?? null,
        });
        setVideos((prev) =>
          prev.map((item) => (item.video_id === v.video_id ? { ...item, ...saved, is_saved: true } : item))
        );
        setSavedCount((c) => c + 1);
        if (activeVideo?.video_id === v.video_id) {
          setActiveVideo({ ...activeVideo, ...saved, is_saved: true });
        }
      }
    } catch (err) {
      setVideosError(err instanceof Error ? err.message : "Failed updating video bookmark");
    }
  };

  const handleExtractRecipe = async (v: ChefVideoItem) => {
    setExtractBusyId(v.video_id);
    setVideosError(null);
    setExtractNotice(null);
    try {
      const res = await chefApi.extractRecipeFromVideo({
        video_url: v.video_url,
        auto_save: true,
        style: v.style || "General",
      });
      if (res.recipe) {
        const rid = res.recipe.id;
        setExtractNotice({ title: res.recipe.title, recipeId: rid });
        setVideos((prev) =>
          prev.map((item) =>
            item.video_id === v.video_id
              ? { ...item, is_saved: true, linked_recipe_id: rid }
              : item
          )
        );
        if (activeVideo?.video_id === v.video_id) {
          setActiveVideo({ ...activeVideo, is_saved: true, linked_recipe_id: rid });
        }
      }
    } catch (err) {
      setVideosError(
        err instanceof Error
          ? err.message
          : "Failed extracting recipe from YouTube transcript"
      );
    } finally {
      setExtractBusyId(null);
    }
  };

  const handleAddChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newChannelInput.trim()) return;
    setChannelBusy(true);
    setVideosError(null);
    try {
      await chefApi.addSchoolChannel({
        channel_input: newChannelInput.trim(),
        style: newChannelStyle,
      });
      setNewChannelInput("");
      await loadVideos(true);
    } catch (err) {
      setVideosError(err instanceof Error ? err.message : "Failed adding channel");
    } finally {
      setChannelBusy(false);
    }
  };

  const handleDeleteChannel = async (channelId: string) => {
    setChannelBusy(true);
    setVideosError(null);
    try {
      await chefApi.deleteSchoolChannel(channelId);
      if (channelFilter === channelId) setChannelFilter("all");
      await loadVideos(true);
    } catch (err) {
      setVideosError(err instanceof Error ? err.message : "Failed removing channel");
    } finally {
      setChannelBusy(false);
    }
  };

  const handleGenerateAiGuide = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!aiTopic.trim()) return;
    setAiGenerating(true);
    setGuidesError(null);
    try {
      const created = await chefApi.generateSchoolGuide({
        topic: aiTopic.trim(),
        track: aiTrack,
        video_url: aiVideoUrl.trim(),
      });
      setGuides((prev) => [created, ...prev]);
      setSelectedGuide(created);
      setAiTopic("");
      setAiVideoUrl("");
    } catch (err) {
      setGuidesError(err instanceof Error ? err.message : "Failed generating AI technique guide");
    } finally {
      setAiGenerating(false);
    }
  };

  const handleCreateCustomGuide = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customTitle.trim()) return;
    setSavingCustomGuide(true);
    setGuidesError(null);
    try {
      const parsedSteps = customStepsText
        .split(/\n+/)
        .map((s) => s.trim())
        .filter(Boolean)
        .map((line, i) => ({
          step_num: i + 1,
          title: `Step ${i + 1}`,
          detail: line,
          sensory_cue: "",
        }));
      const parsedKw = customKeywords
        .split(",")
        .map((k) => k.trim().toLowerCase())
        .filter(Boolean);
      const created = await chefApi.createSchoolGuide({
        title: customTitle.trim(),
        track: customTrack,
        summary: customSummary.trim(),
        why_it_works: customWhy.trim(),
        steps: parsedSteps,
        keywords: parsedKw,
        video_url: customVideoUrl.trim(),
      });
      setGuides((prev) => [created, ...prev]);
      setSelectedGuide(created);
      setCustomTitle("");
      setCustomSummary("");
      setCustomWhy("");
      setCustomStepsText("");
      setCustomKeywords("");
      setCustomVideoUrl("");
      setShowNewGuideForm(false);
    } catch (err) {
      setGuidesError(err instanceof Error ? err.message : "Failed saving custom guide");
    } finally {
      setSavingCustomGuide(false);
    }
  };

  const filteredRef = useMemo(() => {
    if (!refData) return null;
    const q = refSearch.trim().toLowerCase();
    if (!q) return refData;
    return {
      temperatures: refData.temperatures.filter((t) =>
        `${t.item} ${t.notes}`.toLowerCase().includes(q)
      ),
      substitutions: refData.substitutions.filter((s) =>
        `${s.missing} ${s.substitute} ${s.best_for}`.toLowerCase().includes(q)
      ),
      ratios: refData.ratios.filter((r) =>
        `${r.name} ${r.ratio} ${r.example} ${r.notes}`.toLowerCase().includes(q)
      ),
      conversions: refData.conversions.filter((c) =>
        `${c.measure} ${c.equivalent} ${c.grams} ${c.note}`.toLowerCase().includes(q)
      ),
      rescues: refData.rescues.filter((x) =>
        `${x.problem} ${x.diagnosis} ${x.immediate_fix}`.toLowerCase().includes(q)
      ),
    };
  }, [refData, refSearch]);

  return (
    <div className="space-y-5">
      {/* Header & Sub-tab Switcher */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 bg-[#0d1424] border border-slate-800 rounded-2xl p-4 sm:p-5">
        <div className="flex items-start gap-3">
          <div className="p-2.5 rounded-xl bg-gradient-to-br from-orange-500/20 to-amber-500/20 border border-orange-500/30 text-orange-300">
            <GraduationCap className="w-6 h-6" />
          </div>
          <div>
            <h1 className="text-xl sm:text-2xl font-bold text-slate-50">Kitchen School</h1>
            <p className="text-xs sm:text-sm text-slate-400">
              Watch 12 curated culinary YouTube channels inline, extract recipes directly into your Vault, and master core techniques &amp; kitchen charts.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5 bg-slate-900/90 border border-slate-800 rounded-xl p-1 self-start">
          <button
            type="button"
            onClick={() => switchSubTab("videos")}
            className={`px-3.5 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition ${
              subTab === "videos"
                ? "bg-orange-500 text-slate-950 font-bold"
                : "text-slate-300 hover:bg-slate-800"
            }`}
          >
            <Youtube className="w-4 h-4" /> Video Kitchen
          </button>
          <button
            type="button"
            onClick={() => switchSubTab("guides")}
            className={`px-3.5 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition ${
              subTab === "guides"
                ? "bg-orange-500 text-slate-950 font-bold"
                : "text-slate-300 hover:bg-slate-800"
            }`}
          >
            <BookOpen className="w-4 h-4" /> Technique Guides ({guides.length || 16})
          </button>
          <button
            type="button"
            onClick={() => switchSubTab("reference")}
            className={`px-3.5 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition ${
              subTab === "reference"
                ? "bg-orange-500 text-slate-950 font-bold"
                : "text-slate-300 hover:bg-slate-800"
            }`}
          >
            <Thermometer className="w-4 h-4" /> Kitchen Reference
          </button>
        </div>
      </div>

      {/* ================================================================= */}
      {/* TAB 1: VIDEO KITCHEN                                              */}
      {/* ================================================================= */}
      {subTab === "videos" && (
        <div className="space-y-4">
          {/* Active Inline Theater */}
          {activeVideo && (
            <div className="bg-[#0d1424] border border-orange-500/40 rounded-2xl p-4 sm:p-5 space-y-4 shadow-xl">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="px-2.5 py-0.5 rounded-full bg-orange-500/15 border border-orange-500/35 text-orange-300 font-semibold">
                      {activeVideo.channel_name}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
                      {activeVideo.style}
                    </span>
                  </div>
                  <h2 className="text-lg font-bold text-slate-50">{activeVideo.title}</h2>
                </div>
                <button
                  type="button"
                  onClick={() => setActiveVideo(null)}
                  className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                  title="Close player"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
                <div className="lg:col-span-8 aspect-video rounded-xl overflow-hidden bg-black border border-slate-800">
                  <iframe
                    src={buildYouTubeEmbedUrl(activeVideo.video_id)}
                    title={activeVideo.title}
                    className="w-full h-full"
                    allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                    allowFullScreen
                  />
                </div>
                <div className="lg:col-span-4 space-y-3 bg-slate-900/70 border border-slate-800 rounded-xl p-4">
                  {activeVideo.description && (
                    <p className="text-xs text-slate-300 leading-relaxed line-clamp-5">
                      {activeVideo.description}
                    </p>
                  )}

                  <div className="flex flex-col gap-2">
                    <button
                      type="button"
                      onClick={() => handleExtractRecipe(activeVideo)}
                      disabled={extractBusyId === activeVideo.video_id}
                      className="w-full px-4 py-2.5 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 disabled:opacity-60 text-slate-950 font-bold text-xs flex items-center justify-center gap-2 transition"
                    >
                      {extractBusyId === activeVideo.video_id ? (
                        <>
                          <Loader2 className="w-4 h-4 animate-spin" />
                          Extracting Timestamped Recipe...
                        </>
                      ) : (
                        <>
                          <ChefHat className="w-4 h-4" />
                          1-Click Extract &amp; Save Recipe
                        </>
                      )}
                    </button>

                    {activeVideo.linked_recipe_id && (
                      <div className="grid grid-cols-2 gap-2">
                        <button
                          type="button"
                          onClick={() => onOpenRecipe(activeVideo.linked_recipe_id!)}
                          className="px-3 py-2 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-200 text-xs font-semibold"
                        >
                          Open in Vault
                        </button>
                        <button
                          type="button"
                          onClick={() => onOpenCook(activeVideo.linked_recipe_id!)}
                          className="px-3 py-2 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-200 text-xs font-semibold flex items-center justify-center gap-1"
                        >
                          <Play className="w-3.5 h-3.5" /> Cook Mode
                        </button>
                      </div>
                    )}

                    <div className="grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        onClick={() => handleToggleSaveVideo(activeVideo)}
                        className={`px-3 py-2 rounded-xl border text-xs font-semibold flex items-center justify-center gap-1.5 transition ${
                          activeVideo.is_saved
                            ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                            : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                        }`}
                      >
                        <Bookmark
                          className={`w-3.5 h-3.5 ${activeVideo.is_saved ? "fill-amber-400 text-amber-400" : ""}`}
                        />
                        {activeVideo.is_saved ? "Saved" : "Save Video"}
                      </button>
                      <a
                        href={activeVideo.video_url}
                        target="_blank"
                        rel="noreferrer"
                        className="px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold flex items-center justify-center gap-1.5"
                      >
                        YouTube <ExternalLink className="w-3.5 h-3.5" />
                      </a>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}

          {extractNotice && (
            <div className="px-4 py-3 rounded-xl bg-emerald-500/10 border border-emerald-500/35 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="text-emerald-200 font-medium">
                Saved timestamped recipe <span className="font-bold">"{extractNotice.title}"</span> to your Vault!
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => onOpenRecipe(extractNotice.recipeId)}
                  className="px-3 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-100 font-semibold"
                >
                  Open Recipe
                </button>
                <button
                  type="button"
                  onClick={() => onOpenCook(extractNotice.recipeId)}
                  className="px-3 py-1 rounded-lg bg-orange-500 text-slate-950 font-bold flex items-center gap-1"
                >
                  <Play className="w-3 h-3" /> Start Cook Mode
                </button>
              </div>
            </div>
          )}

          {videosError && (
            <div className="px-4 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{videosError}</span>
            </div>
          )}

          {/* Quick Paste YouTube URL + Controls Bar */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3">
            <div className="flex flex-col lg:flex-row lg:items-center gap-2.5">
              <form onSubmit={handleOpenAdHocVideo} className="flex-1 flex gap-2">
                <input
                  type="text"
                  value={adHocUrl}
                  onChange={(e) => setAdHocUrl(e.target.value)}
                  placeholder="Paste any YouTube cooking video URL to watch inline or extract as a recipe..."
                  className="flex-1 px-3.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500"
                />
                <button
                  type="submit"
                  className="px-4 py-2 rounded-xl bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs flex items-center gap-1.5 shrink-0"
                >
                  <Play className="w-3.5 h-3.5" /> Watch
                </button>
              </form>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setSavedOnly((s) => !s)}
                  className={`px-3 py-2 rounded-xl border text-xs font-semibold flex items-center gap-1.5 transition ${
                    savedOnly
                      ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                      : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  <Bookmark className={`w-3.5 h-3.5 ${savedOnly ? "fill-amber-400 text-amber-400" : ""}`} />
                  Saved ({savedCount})
                </button>
                <button
                  type="button"
                  onClick={() => setShowChannelMgr((s) => !s)}
                  className="px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-slate-200 flex items-center gap-1.5"
                >
                  <Youtube className="w-3.5 h-3.5 text-rose-400" /> Channels ({channels.length})
                </button>
                <button
                  type="button"
                  onClick={() => loadVideos(true)}
                  disabled={videosLoading}
                  className="px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-slate-200 flex items-center gap-1.5"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${videosLoading ? "animate-spin" : ""}`} />
                  Refresh
                </button>
              </div>
            </div>

            {/* Channel Manager Drawer */}
            {showChannelMgr && (
              <div className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 space-y-3">
                <form onSubmit={handleAddChannel} className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                  <input
                    type="text"
                    value={newChannelInput}
                    onChange={(e) => setNewChannelInput(e.target.value)}
                    placeholder="Add YouTube channel (@handle, channel URL, or UC... ID)"
                    className="sm:col-span-6 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100 placeholder-slate-500"
                  />
                  <select
                    value={newChannelStyle}
                    onChange={(e) => setNewChannelStyle(e.target.value)}
                    className="sm:col-span-4 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                  >
                    {CHANNEL_STYLE_SUGGESTIONS.map((st) => (
                      <option key={st} value={st}>
                        {st}
                      </option>
                    ))}
                  </select>
                  <button
                    type="submit"
                    disabled={channelBusy || !newChannelInput.trim()}
                    className="sm:col-span-2 px-3 py-2 rounded-lg bg-orange-500 hover:bg-orange-400 disabled:opacity-50 text-slate-950 font-bold text-xs flex items-center justify-center gap-1"
                  >
                    {channelBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                    Add
                  </button>
                </form>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                  {channels.map((ch) => (
                    <div
                      key={ch.channel_id}
                      className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-900/90 border border-slate-800 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="font-semibold text-slate-100 truncate">{ch.name}</div>
                        <div className="text-[11px] text-slate-400 truncate">
                          {ch.style} {ch.handle ? `· ${ch.handle}` : ""}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteChannel(ch.channel_id)}
                        disabled={channelBusy}
                        className="p-1.5 rounded hover:bg-rose-500/20 text-slate-500 hover:text-rose-300 shrink-0"
                        title="Remove channel"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Style Pills + Channel Filter + Search */}
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="button"
                onClick={() => setStyleFilter("all")}
                className={`px-3 py-1 rounded-full text-xs font-semibold border transition ${
                  styleFilter === "all"
                    ? "bg-orange-500/20 border-orange-500/50 text-orange-200"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                All Styles
              </button>
              {styles.map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStyleFilter(st)}
                  className={`px-3 py-1 rounded-full text-xs font-semibold border transition ${
                    styleFilter === st
                      ? "bg-orange-500/20 border-orange-500/50 text-orange-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
              <div className="sm:col-span-4">
                <select
                  value={channelFilter}
                  onChange={(e) => setChannelFilter(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-200"
                >
                  <option value="all">All Channels ({channels.length})</option>
                  {channels.map((ch) => (
                    <option key={ch.channel_id} value={ch.channel_id}>
                      {ch.name} — {ch.style}
                    </option>
                  ))}
                </select>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  loadVideos(false);
                }}
                className="sm:col-span-8 flex gap-2"
              >
                <div className="relative flex-1">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={videoSearch}
                    onChange={(e) => setVideoSearch(e.target.value)}
                    placeholder="Filter video titles, techniques, or creators..."
                    className="w-full pl-8 pr-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500"
                  />
                </div>
                <button
                  type="submit"
                  className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200"
                >
                  Filter
                </button>
              </form>
            </div>
          </div>

          {/* Video Grid */}
          {videosLoading && videos.length === 0 ? (
            <div className="p-12 text-center text-slate-400 text-sm flex flex-col items-center gap-2 bg-[#0d1424] border border-slate-800 rounded-2xl">
              <Loader2 className="w-6 h-6 animate-spin text-orange-400" />
              <span>Fetching latest culinary videos across {channels.length || 12} channels...</span>
            </div>
          ) : videos.length === 0 ? (
            <div className="p-10 text-center text-slate-400 text-sm bg-[#0d1424] border border-slate-800 rounded-2xl">
              {savedOnly
                ? "No saved videos yet — bookmark any video card to build your watch-later queue."
                : "No videos matched your current filters."}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {videos.map((v) => (
                <div
                  key={v.video_id}
                  className="bg-[#0d1424] border border-slate-800 hover:border-orange-500/40 rounded-2xl overflow-hidden flex flex-col transition group"
                >
                  <button
                    type="button"
                    onClick={() => setActiveVideo(v)}
                    className="relative aspect-video w-full bg-slate-950 overflow-hidden text-left"
                  >
                    <img
                      src={v.thumbnail_url}
                      alt={v.title}
                      loading="lazy"
                      className="w-full h-full object-cover group-hover:scale-[1.02] transition duration-300"
                    />
                    <div className="absolute inset-0 bg-gradient-to-t from-slate-950/80 via-transparent to-transparent" />
                    <span className="absolute top-2.5 left-2.5 px-2 py-0.5 rounded-full bg-slate-950/85 border border-slate-700/80 text-[11px] font-semibold text-orange-200">
                      {v.style}
                    </span>
                    <span className="absolute inset-0 flex items-center justify-center opacity-85 group-hover:opacity-100 transition">
                      <span className="w-12 h-12 rounded-full bg-orange-500/90 text-slate-950 flex items-center justify-center shadow-lg">
                        <Play className="w-5 h-5 fill-slate-950 ml-0.5" />
                      </span>
                    </span>
                  </button>

                  <div className="p-4 flex-1 flex flex-col justify-between gap-3">
                    <div className="space-y-1.5">
                      <button
                        type="button"
                        onClick={() => setActiveVideo(v)}
                        className="text-left text-sm font-bold text-slate-100 hover:text-orange-300 leading-snug line-clamp-2"
                      >
                        {v.title}
                      </button>
                      <div className="flex items-center justify-between text-xs text-slate-400">
                        <span className="font-medium text-slate-300 truncate">{v.channel_name}</span>
                        {v.published_at && (
                          <span className="shrink-0">{v.published_at.slice(0, 10)}</span>
                        )}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80">
                      {v.linked_recipe_id ? (
                        <button
                          type="button"
                          onClick={() => onOpenRecipe(v.linked_recipe_id!)}
                          className="px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-emerald-300 text-[11px] font-semibold"
                        >
                          Recipe in Vault
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleExtractRecipe(v)}
                          disabled={extractBusyId === v.video_id}
                          className="px-2.5 py-1 rounded-lg bg-orange-500/15 hover:bg-orange-500/25 border border-orange-500/35 text-orange-200 text-[11px] font-semibold flex items-center gap-1"
                        >
                          {extractBusyId === v.video_id ? (
                            <Loader2 className="w-3 h-3 animate-spin" />
                          ) : (
                            <ChefHat className="w-3 h-3" />
                          )}
                          Extract Recipe
                        </button>
                      )}

                      <button
                        type="button"
                        onClick={() => handleToggleSaveVideo(v)}
                        className={`p-1.5 rounded-lg border transition ${
                          v.is_saved
                            ? "bg-amber-500/20 border-amber-500/45 text-amber-300"
                            : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                        }`}
                        title={v.is_saved ? "Remove bookmark" : "Save to Watch Later"}
                      >
                        <Bookmark className={`w-3.5 h-3.5 ${v.is_saved ? "fill-amber-400" : ""}`} />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* ================================================================= */}
      {/* TAB 2: TECHNIQUE & HOW-TO GUIDES                                  */}
      {/* ================================================================= */}
      {subTab === "guides" && (
        <div className="space-y-4">
          {guidesError && (
            <div className="px-4 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
              {guidesError}
            </div>
          )}

          {/* Track Filter + Search + AI Guide Builder */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3.5">
            <div className="flex flex-wrap items-center gap-2">
              {GUIDE_TRACKS.map((tr) => (
                <button
                  key={tr}
                  type="button"
                  onClick={() => setTrackFilter(tr)}
                  className={`px-3 py-1 rounded-full text-xs font-semibold border transition ${
                    trackFilter === tr
                      ? "bg-orange-500/20 border-orange-500/50 text-orange-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {tr === "all" ? "All Tracks" : tr}
                </button>
              ))}
            </div>

            <div className="flex flex-col sm:flex-row gap-2.5">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  loadGuides();
                }}
                className="flex-1 flex gap-2"
              >
                <div className="relative flex-1">
                  <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={guideSearch}
                    onChange={(e) => setGuideSearch(e.target.value)}
                    placeholder="Search guides (e.g. deglaze, cast iron, onion, roux, tempering)..."
                    className="w-full pl-8 pr-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500"
                  />
                </div>
                <button
                  type="submit"
                  className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200"
                >
                  Search
                </button>
              </form>

              <button
                type="button"
                onClick={() => setGuideFavOnly((f) => !f)}
                className={`px-3 py-2 rounded-xl border text-xs font-semibold flex items-center gap-1.5 ${
                  guideFavOnly
                    ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                    : "bg-slate-900 border-slate-800 text-slate-300"
                }`}
              >
                <Star className={`w-3.5 h-3.5 ${guideFavOnly ? "fill-amber-400 text-amber-400" : ""}`} />
                Starred
              </button>

              <button
                type="button"
                onClick={() => setShowNewGuideForm((s) => !s)}
                className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200 flex items-center gap-1.5"
              >
                <Plus className="w-3.5 h-3.5 text-orange-400" /> New Custom Guide
              </button>
            </div>

            {/* AI Guide Generator Bar */}
            <form
              onSubmit={handleGenerateAiGuide}
              className="grid grid-cols-1 md:grid-cols-12 gap-2 pt-2 border-t border-slate-800/80"
            >
              <input
                type="text"
                value={aiTopic}
                onChange={(e) => setAiTopic(e.target.value)}
                placeholder="Ask AI Chef for a new how-to guide (e.g. 'Making French Omelette', 'Curing Salmon Gravlax')..."
                className="md:col-span-5 px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500"
              />
              <select
                value={aiTrack}
                onChange={(e) => setAiTrack(e.target.value)}
                className="md:col-span-3 px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-200"
              >
                {GUIDE_TRACKS.filter((t) => t !== "all").map((tr) => (
                  <option key={tr} value={tr}>
                    {tr}
                  </option>
                ))}
              </select>
              <input
                type="text"
                value={aiVideoUrl}
                onChange={(e) => setAiVideoUrl(e.target.value)}
                placeholder="Optional YouTube demo URL"
                className="md:col-span-2 px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500"
              />
              <button
                type="submit"
                disabled={aiGenerating || !aiTopic.trim()}
                className="md:col-span-2 px-3.5 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-400 hover:to-amber-400 disabled:opacity-50 text-slate-950 font-bold text-xs flex items-center justify-center gap-1.5"
              >
                {aiGenerating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                {aiGenerating ? "Writing..." : "Generate Guide"}
              </button>
            </form>

            {/* Manual Custom Guide Form */}
            {showNewGuideForm && (
              <form
                onSubmit={handleCreateCustomGuide}
                className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 space-y-3"
              >
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
                  <input
                    type="text"
                    required
                    value={customTitle}
                    onChange={(e) => setCustomTitle(e.target.value)}
                    placeholder="Guide title"
                    className="sm:col-span-5 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                  />
                  <select
                    value={customTrack}
                    onChange={(e) => setCustomTrack(e.target.value)}
                    className="sm:col-span-3 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                  >
                    {GUIDE_TRACKS.filter((t) => t !== "all").map((tr) => (
                      <option key={tr} value={tr}>
                        {tr}
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    value={customVideoUrl}
                    onChange={(e) => setCustomVideoUrl(e.target.value)}
                    placeholder="Optional YouTube demo URL"
                    className="sm:col-span-4 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                  />
                </div>
                <input
                  type="text"
                  value={customSummary}
                  onChange={(e) => setCustomSummary(e.target.value)}
                  placeholder="1-sentence summary"
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
                <input
                  type="text"
                  value={customWhy}
                  onChange={(e) => setCustomWhy(e.target.value)}
                  placeholder="Why it works (food science note)"
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
                <textarea
                  rows={3}
                  value={customStepsText}
                  onChange={(e) => setCustomStepsText(e.target.value)}
                  placeholder="One step per line..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <input
                    type="text"
                    value={customKeywords}
                    onChange={(e) => setCustomKeywords(e.target.value)}
                    placeholder="Trigger keywords (comma separated, e.g. poach, simmering)"
                    className="flex-1 min-w-[220px] px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100"
                  />
                  <button
                    type="submit"
                    disabled={savingCustomGuide || !customTitle.trim()}
                    className="px-4 py-2 rounded-lg bg-orange-500 hover:bg-orange-400 text-slate-950 font-bold text-xs"
                  >
                    {savingCustomGuide ? "Saving..." : "Save Custom Guide"}
                  </button>
                </div>
              </form>
            )}
          </div>

          {/* Guides Cards */}
          {guidesLoading && guides.length === 0 ? (
            <div className="p-10 text-center text-slate-400 text-sm">Loading guides...</div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {guides.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  onClick={() => setSelectedGuide(g)}
                  className="text-left bg-[#0d1424] border border-slate-800 hover:border-orange-500/45 rounded-2xl p-4 sm:p-5 space-y-3 flex flex-col justify-between transition"
                >
                  <div className="space-y-2">
                    <div className="flex items-center justify-between gap-2 text-[11px]">
                      <span className="px-2.5 py-0.5 rounded-full bg-orange-500/15 border border-orange-500/30 text-orange-300 font-semibold">
                        {g.track}
                      </span>
                      <div className="flex items-center gap-1.5">
                        {extractYouTubeVideoId(g.video_url) && (
                          <span className="px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/35 text-cyan-300 inline-flex items-center gap-1">
                            <Video className="w-3 h-3" /> Video
                          </span>
                        )}
                        {g.favorite && <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />}
                      </div>
                    </div>
                    <h3 className="text-base font-bold text-slate-100">{g.title}</h3>
                    <p className="text-xs text-slate-400 line-clamp-3 leading-relaxed">
                      {g.summary || g.why_it_works}
                    </p>
                  </div>

                  <div className="flex items-center justify-between text-[11px] text-slate-400 pt-2 border-t border-slate-800/80">
                    <span>
                      {g.difficulty} · {g.steps.length} steps
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3 h-3" /> {g.read_minutes} min
                    </span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* ================================================================= */}
      {/* TAB 3: KITCHEN REFERENCE CHARTS                                   */}
      {/* ================================================================= */}
      {subTab === "reference" && (
        <div className="space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-slate-100">
                Fast Mid-Cook Lookup Charts
              </h2>
              <p className="text-xs text-slate-400">
                Temperatures, smart ingredient swaps, ratios, cup-to-gram weights, and flavor rescues.
              </p>
            </div>
            <div className="relative w-full sm:w-80">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={refSearch}
                onChange={(e) => setRefSearch(e.target.value)}
                placeholder="Search (e.g. salmon, buttermilk, salty, flour)..."
                className="w-full pl-8 pr-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500"
              />
            </div>
          </div>

          {refLoading || !filteredRef ? (
            <div className="p-10 text-center text-slate-400 text-sm">Loading kitchen charts...</div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {/* Temperatures */}
              <section className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 sm:p-5 space-y-3">
                <h3 className="text-sm font-bold text-orange-300 flex items-center gap-2">
                  <Thermometer className="w-4 h-4" /> Target Internal Temperatures
                </h3>
                <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
                  {filteredRef.temperatures.map((t, i) => (
                    <div
                      key={i}
                      className="p-2.5 rounded-xl bg-slate-950/60 border border-slate-800 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-slate-100">{t.item}</span>
                        <span className="font-mono text-orange-300 font-bold shrink-0">
                          {t.target_f}
                        </span>
                      </div>
                      <div className="text-slate-400">
                        Pull at <span className="text-emerald-300 font-medium">{t.pull_f}</span> — {t.notes}
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              {/* Kitchen ER / Flavor Rescues */}
              <section className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 sm:p-5 space-y-3">
                <h3 className="text-sm font-bold text-rose-300 flex items-center gap-2">
                  <Flame className="w-4 h-4" /> Kitchen ER: Flavor &amp; Texture Rescues
                </h3>
                <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
                  {filteredRef.rescues.map((r, i) => (
                    <div
                      key={i}
                      className="p-2.5 rounded-xl bg-slate-950/60 border border-slate-800 text-xs space-y-1"
                    >
                      <div className="font-bold text-rose-200">{r.problem}</div>
                      <div className="text-slate-400">{r.diagnosis}</div>
                      <div className="text-emerald-300 font-medium">Fix: {r.immediate_fix}</div>
                    </div>
                  ))}
                </div>
              </section>

              {/* Ingredient Substitutions */}
              <section className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 sm:p-5 space-y-3">
                <h3 className="text-sm font-bold text-amber-300 flex items-center gap-2">
                  <Sparkles className="w-4 h-4" /> Smart Ingredient Substitutions
                </h3>
                <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
                  {filteredRef.substitutions.map((s, i) => (
                    <div
                      key={i}
                      className="p-2.5 rounded-xl bg-slate-950/60 border border-slate-800 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-slate-100">{s.missing}</span>
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-amber-300 font-mono text-[10px]">
                          {s.ratio}
                        </span>
                      </div>
                      <div className="text-emerald-300">{s.substitute}</div>
                      <div className="text-[11px] text-slate-400">Best for: {s.best_for}</div>
                    </div>
                  ))}
                </div>
              </section>

              {/* Culinary Ratios & Conversions */}
              <section className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 sm:p-5 space-y-4">
                <div className="space-y-2.5">
                  <h3 className="text-sm font-bold text-cyan-300 flex items-center gap-2">
                    <Scale className="w-4 h-4" /> Classic Culinary Ratios
                  </h3>
                  <div className="space-y-2 max-h-[200px] overflow-y-auto pr-1">
                    {filteredRef.ratios.map((r, i) => (
                      <div
                        key={i}
                        className="p-2.5 rounded-xl bg-slate-950/60 border border-slate-800 text-xs space-y-0.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-slate-100">{r.name}</span>
                          <span className="text-cyan-300 font-semibold">{r.ratio}</span>
                        </div>
                        <div className="text-slate-300">{r.example}</div>
                        {r.notes && <div className="text-[11px] text-slate-400">{r.notes}</div>}
                      </div>
                    ))}
                  </div>
                </div>

                <div className="space-y-2.5 pt-2 border-t border-slate-800">
                  <h3 className="text-sm font-bold text-emerald-300">
                    Weights, Conversions &amp; Salt Warning
                  </h3>
                  <div className="space-y-1.5 max-h-[200px] overflow-y-auto pr-1">
                    {filteredRef.conversions.map((c, i) => (
                      <div
                        key={i}
                        className="p-2 rounded-lg bg-slate-950/60 border border-slate-800 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-slate-100">{c.measure}</span>
                          <span className="font-mono text-emerald-300">{c.grams}</span>
                        </div>
                        <div className="text-slate-300">{c.equivalent}</div>
                        {c.note && <div className="text-[11px] text-amber-300">{c.note}</div>}
                      </div>
                    ))}
                  </div>
                </div>
              </section>
            </div>
          )}
        </div>
      )}

      {/* Guide Drawer Modal */}
      <GuideDrawerModal
        guide={selectedGuide}
        onClose={() => setSelectedGuide(null)}
        onUpdated={(updated) => {
          setSelectedGuide(updated);
          setGuides((prev) => prev.map((g) => (g.id === updated.id ? updated : g)));
        }}
        onDeleted={(gid) => {
          setGuides((prev) => prev.filter((g) => g.id !== gid));
        }}
      />
    </div>
  );
};
