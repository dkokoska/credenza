import React, { useState } from "react";
import { Eye, Sparkles, Wand2 } from "lucide-react";
import { photoThumbUrl, photosApi } from "../api";
import type { PhotoItem } from "../types";

interface Props {
  item: PhotoItem | null;
  selectedIds: Set<number>;
  onUpdated: (item: PhotoItem) => void;
  onCreated: (item: PhotoItem) => void;
  onOpenLightbox: (id: number) => void;
}

const AI_PRESETS: { id: string; label: string; hint: string }[] = [
  { id: "cleanup_distractions", label: "Remove Distractions", hint: "Remove cords, trash cans, photobombers cleanly" },
  { id: "golden_hour", label: "Golden Hour", hint: "Warm late-afternoon sun & natural depth" },
  { id: "sky_rescue", label: "Sky Rescue", hint: "Replace blown-out sky with scattered clouds" },
  { id: "portrait_bokeh", label: "85mm f/1.4 Bokeh", hint: "Creamy optical background separation" },
  { id: "vintage_film", label: "35mm Portra 400", hint: "Organic analog film look & subtle grain" },
  { id: "watercolor_print", label: "Watercolor Print", hint: "Fine-art travel illustration style" },
];

export const PhotoAiLabView: React.FC<Props> = ({
  item,
  selectedIds,
  onUpdated,
  onCreated,
  onOpenLightbox,
}) => {
  const [model, setModel] = useState("gemini-nano-banana-2.1");
  const [preset, setPreset] = useState("cleanup_distractions");
  const [prompt, setPrompt] = useState("");
  const [aspectRatio, setAspectRatio] = useState("");
  const [refinePrev, setRefinePrev] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [latestCreation, setLatestCreation] = useState<PhotoItem | null>(null);
  const [visionProvider, setVisionProvider] = useState<"auto" | "local" | "gemini">("auto");
  const [tagging, setTagging] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!item) return;
    setGenerating(true);
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const target = refinePrev && latestCreation ? latestCreation : item;
      const res = await photosApi.runAiGenerate({
        photo_id: target.id,
        prompt: prompt.trim(),
        preset,
        model,
        aspect_ratio: aspectRatio || null,
        use_previous_interaction: Boolean(refinePrev && target.ai_interaction_id),
      });
      setLatestCreation(res.item);
      onCreated(res.item);
      setStatusMsg(`Generated '${res.item.filename}' via ${res.model} and saved to Creations!`);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "AI generation failed");
    } finally {
      setGenerating(false);
    }
  };

  const handleVisionRun = async () => {
    setTagging(true);
    setErrMsg(null);
    setStatusMsg(null);
    try {
      const ids = selectedIds.size > 0 ? Array.from(selectedIds) : item ? [item.id] : [];
      const res = await photosApi.runVision(ids, visionProvider);
      for (const it of res.items) onUpdated(it);
      setStatusMsg(
        `Analyzed ${res.analyzed} photo(s) into searchable AI captions, tags & OCR.` +
          (res.errors.length ? ` (${res.errors.length} skipped)` : "")
      );
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Vision tagging failed");
    } finally {
      setTagging(false);
    }
  };

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-1">
      {/* Vision & OCR Tagger Bar */}
      <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-xs font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
            <Eye className="w-4 h-4" />
            Hybrid Scene Search &amp; OCR Tagger
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            Indexes captions, searchable keywords, and sign/receipt OCR into SQLite FTS5. Uses Local Vision LLM by default or opt-in Gemini Vision.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <select
            value={visionProvider}
            onChange={(e) => setVisionProvider(e.target.value as "auto" | "local" | "gemini")}
            className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
          >
            <option value="auto">Auto (Local Vision First)</option>
            <option value="local">Local Vision LLM Only</option>
            <option value="gemini">Opt-in Gemini Vision</option>
          </select>
          <button
            type="button"
            onClick={() => void handleVisionRun()}
            disabled={tagging}
            className="px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold"
          >
            {tagging
              ? "Analyzing..."
              : selectedIds.size > 0
              ? `Analyze ${selectedIds.size} Selected`
              : item
              ? "Analyze Active Photo"
              : "Analyze Next 6"}
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 text-xs">
          {statusMsg}
        </div>
      )}
      {errMsg && (
        <div className="px-3 py-2 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-200 text-xs">
          {errMsg}
        </div>
      )}

      {/* Generative Nano Banana AI Lab */}
      {!item ? (
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-8 text-center space-y-2">
          <Sparkles className="w-8 h-8 text-fuchsia-400 mx-auto" />
          <div className="text-sm font-bold text-slate-100">
            Select a Photo from Timeline to Enter Generative AI Lab
          </div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Restyle, clean distractions, swap lighting, or chain multi-turn edits with Gemini Nano Banana 2.1. Every output saves safely into D:\credpic\Creations\ linked to its original.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <form
            onSubmit={handleGenerate}
            className="lg:col-span-5 rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3 text-xs"
          >
            <div className="flex items-center justify-between">
              <div className="font-bold uppercase tracking-wider text-fuchsia-300 flex items-center gap-1.5">
                <Wand2 className="w-4 h-4" />
                Gemini Image Lab
              </div>
              <span className="text-[11px] text-slate-400 truncate max-w-[160px]">
                {item.filename}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Model</span>
                <select
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                  className="w-full px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  <option value="gemini-nano-banana-2.1">Nano Banana 2.1</option>
                  <option value="gemini-3-pro-image">Nano Banana Pro</option>
                  <option value="gemini-3.1-flash-lite-image">Nano Banana 2 Lite</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Aspect Ratio</span>
                <select
                  value={aspectRatio}
                  onChange={(e) => setAspectRatio(e.target.value)}
                  className="w-full px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  <option value="">Match Original</option>
                  <option value="16:9">16:9 Widescreen</option>
                  <option value="4:3">4:3 Classic</option>
                  <option value="3:2">3:2 DSLR</option>
                  <option value="1:1">1:1 Square</option>
                  <option value="9:16">9:16 Portrait</option>
                </select>
              </label>
            </div>

            <div className="space-y-1.5">
              <span className="text-[11px] text-slate-400 block">1-Click Creative Presets</span>
              <div className="grid grid-cols-2 gap-1.5">
                {AI_PRESETS.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setPreset(preset === p.id ? "custom" : p.id)}
                    title={p.hint}
                    className={`px-2 py-1.5 rounded-lg border text-left transition ${
                      preset === p.id
                        ? "bg-fuchsia-500/20 border-fuchsia-400 text-fuchsia-200 font-semibold"
                        : "bg-slate-950 border-slate-800 text-slate-300"
                    }`}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
            </div>

            <label className="space-y-1 block">
              <span className="text-[11px] text-slate-400 block">
                Custom Instruction (combined with preset, or standalone)
              </span>
              <textarea
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                rows={3}
                placeholder="e.g., Remove the utility pole on the left and warm up the sunset glow..."
                className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-800 text-slate-100"
              />
            </label>

            {latestCreation && latestCreation.ai_interaction_id && (
              <label className="inline-flex items-center gap-2 text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={refinePrev}
                  onChange={(e) => setRefinePrev(e.target.checked)}
                />
                Multi-turn refine previous AI output
              </label>
            )}

            <button
              type="submit"
              disabled={generating}
              className="w-full py-2.5 rounded-lg bg-gradient-to-r from-fuchsia-500 to-rose-500 hover:brightness-110 text-slate-950 font-bold"
            >
              {generating ? "Generating Creation..." : "Generate Creation in D:\\credpic\\Creations"}
            </button>
          </form>

          {/* Before / After Preview */}
          <div className="lg:col-span-7 rounded-xl border border-slate-800 bg-[#0d1424] p-4 grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <div className="text-[11px] font-bold uppercase text-slate-400">Original</div>
              <div className="aspect-[4/3] rounded-lg bg-black/60 border border-slate-800 overflow-hidden flex items-center justify-center">
                <img
                  src={photoThumbUrl(item.id, "lg", item.thumb_version)}
                  alt={item.filename}
                  className="max-w-full max-h-full object-contain"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="text-[11px] font-bold uppercase text-fuchsia-300 flex items-center justify-between">
                <span>AI Creation</span>
                {latestCreation && (
                  <button
                    type="button"
                    onClick={() => onOpenLightbox(latestCreation.id)}
                    className="text-[10.5px] underline text-cyan-300"
                  >
                    Open in Lightbox
                  </button>
                )}
              </div>
              <div className="aspect-[4/3] rounded-lg bg-black/60 border border-slate-800 overflow-hidden flex items-center justify-center">
                {latestCreation ? (
                  <img
                    src={photoThumbUrl(latestCreation.id, "lg", latestCreation.thumb_version)}
                    alt={latestCreation.filename}
                    className="max-w-full max-h-full object-contain"
                  />
                ) : (
                  <span className="text-xs text-slate-500 px-4 text-center">
                    Click Generate to create a new derivative image without touching your original.
                  </span>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
