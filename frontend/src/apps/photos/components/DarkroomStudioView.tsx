import React, { useEffect, useMemo, useRef, useState } from "react";
import { Download, FlipHorizontal, RotateCw, Save, Sliders, Sparkles, Undo2 } from "lucide-react";
import { DEFAULT_RECIPE, photoMediaUrl, photoThumbUrl, photosApi } from "../api";
import type { PhotoEditRecipe, PhotoItem } from "../types";

interface Props {
  item: PhotoItem | null;
  onUpdated: (item: PhotoItem) => void;
  onCreatedDerivative: (item: PhotoItem) => void;
  onOpenAiLab: (item: PhotoItem) => void;
}

const FILM_PRESETS: { id: string; label: string; overrides: Partial<PhotoEditRecipe> }[] = [
  { id: "original", label: "Original", overrides: {} },
  { id: "kodak_gold", label: "Kodak Gold", overrides: { exposure: 0.12, contrast: 10, warmth: 22, vibrance: 14, vignette: 16 } },
  { id: "ilford_hp5", label: "Ilford HP5 B&W", overrides: { contrast: 26, saturation: -100, sharpness: 18, vignette: 28 } },
  { id: "fuji_velvia", label: "Fuji Velvia", overrides: { contrast: 18, vibrance: 28, saturation: 16, shadows: -10, vignette: 12 } },
  { id: "cinematic_teal", label: "Cinematic Teal", overrides: { contrast: 14, warmth: -10, tint: -8, highlights: -15, vignette: 26 } },
  { id: "matte_fade", label: "Matte Fade", overrides: { exposure: 0.08, contrast: -14, shadows: 24, saturation: -12 } },
];

const CROP_RATIOS: { id: string; label: string; ratio: number | null }[] = [
  { id: "full", label: "Full", ratio: null },
  { id: "16:9", label: "16:9", ratio: 16 / 9 },
  { id: "3:2", label: "3:2", ratio: 3 / 2 },
  { id: "4:3", label: "4:3", ratio: 4 / 3 },
  { id: "1:1", label: "1:1", ratio: 1 },
  { id: "9:16", label: "9:16", ratio: 9 / 16 },
];

export const DarkroomStudioView: React.FC<Props> = ({
  item,
  onUpdated,
  onCreatedDerivative,
  onOpenAiLab,
}) => {
  const [recipe, setRecipe] = useState<PhotoEditRecipe>({ ...DEFAULT_RECIPE });
  const [splitCompare, setSplitCompare] = useState(false);
  const [splitPct, setSplitPct] = useState(50);
  const [histBins, setHistBins] = useState<number[]>([]);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const [imgLoadedNonce, setImgLoadedNonce] = useState(0);

  useEffect(() => {
    if (!item) return;
    setNotice(null);
    setRecipe({
      ...DEFAULT_RECIPE,
      ...(item.edit_recipe || {}),
    });

    const img = new Image();
    img.crossOrigin = "anonymous";
    // Load unedited base preview when original exists, otherwise lg thumb
    img.src =
      item.media_type === "raw"
        ? photoThumbUrl(item.id, "lg", 1)
        : photoMediaUrl(item.id);
    img.onload = () => {
      imgRef.current = img;
      setImgLoadedNonce((n) => n + 1);
    };
  }, [item?.id]);

  // 60fps Canvas tone/color develop renderer + live luminance histogram
  useEffect(() => {
    const img = imgRef.current;
    const canvas = canvasRef.current;
    if (!img || !canvas || !img.complete || img.naturalWidth === 0) return;

    const maxDim = 960;
    const scale = Math.min(1, maxDim / Math.max(img.naturalWidth, img.naturalHeight));
    const sw = Math.max(2, Math.round(img.naturalWidth * scale));
    const sh = Math.max(2, Math.round(img.naturalHeight * scale));

    const rot90 = ((recipe.rotate_deg % 360) + 360) % 360;
    const swapped = rot90 === 90 || rot90 === 270;
    const dw = swapped ? sh : sw;
    const dh = swapped ? sw : sh;

    // Crop target box
    const c = recipe.crop;
    const cx = c ? Math.round(c.x * dw) : 0;
    const cy = c ? Math.round(c.y * dh) : 0;
    const cw = c ? Math.max(4, Math.round(c.w * dw)) : dw;
    const ch = c ? Math.max(4, Math.round(c.h * dh)) : dh;

    const off = document.createElement("canvas");
    off.width = dw;
    off.height = dh;
    const octx = off.getContext("2d");
    if (!octx) return;

    octx.save();
    octx.translate(dw / 2, dh / 2);
    octx.rotate(((rot90 + recipe.straighten_deg) * Math.PI) / 180);
    if (recipe.flip_h) octx.scale(-1, 1);
    octx.drawImage(img, -sw / 2, -sh / 2, sw, sh);
    octx.restore();

    canvas.width = cw;
    canvas.height = ch;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return;

    ctx.drawImage(off, cx, cy, cw, ch, 0, 0, cw, ch);
    const origData = ctx.getImageData(0, 0, cw, ch);
    const outData = ctx.createImageData(cw, ch);
    const src = origData.data;
    const dst = outData.data;

    const expGain = Math.pow(2, recipe.exposure);
    const cFactor = Math.max(0.2, 1 + (recipe.contrast / 100) * 0.85);
    const hiShift = (recipe.highlights / 100) * 0.35 * 255;
    const shShift = (recipe.shadows / 100) * 0.38 * 255;
    const warm = recipe.warmth / 100;
    const tint = recipe.tint / 100;
    const satFactor = Math.max(0, 1 + (recipe.saturation + recipe.vibrance * 0.6) / 100);
    const vig = recipe.vignette / 100;
    const splitX = splitCompare ? Math.round((splitPct / 100) * cw) : cw + 1;

    const bins = new Array<number>(32).fill(0);

    for (let y = 0; y < ch; y++) {
      const ny = (y / ch) * 2 - 1;
      for (let x = 0; x < cw; x++) {
        const i = (y * cw + x) * 4;
        if (x >= splitX) {
          dst[i] = src[i];
          dst[i + 1] = src[i + 1];
          dst[i + 2] = src[i + 2];
          dst[i + 3] = 255;
          continue;
        }

        let r = src[i] * expGain;
        let g = src[i + 1] * expGain;
        let b = src[i + 2] * expGain;

        const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
        if (recipe.highlights !== 0) {
          const hm = Math.max(0, Math.min(1, (lum / 255 - 0.5) * 2));
          r += hm * hiShift;
          g += hm * hiShift;
          b += hm * hiShift;
        }
        if (recipe.shadows !== 0) {
          const sm = Math.max(0, Math.min(1, (0.5 - lum / 255) * 2));
          r += sm * shShift;
          g += sm * shShift;
          b += sm * shShift;
        }

        if (warm !== 0 || tint !== 0) {
          r *= 1 + warm * 0.22 + tint * 0.08;
          g *= 1 - tint * 0.14;
          b *= 1 - warm * 0.22 + tint * 0.08;
        }

        // Contrast around 128
        r = (r - 128) * cFactor + 128;
        g = (g - 128) * cFactor + 128;
        b = (b - 128) * cFactor + 128;

        // Saturation
        if (satFactor !== 1) {
          const l2 = 0.2126 * r + 0.7152 * g + 0.0722 * b;
          r = l2 + (r - l2) * satFactor;
          g = l2 + (g - l2) * satFactor;
          b = l2 + (b - l2) * satFactor;
        }

        if (vig > 0.005) {
          const nx = (x / cw) * 2 - 1;
          const dist2 = Math.min(1.5, (nx * nx + ny * ny) * 0.5);
          const vm = Math.max(0.15, 1 - dist2 * vig * 0.75);
          r *= vm;
          g *= vm;
          b *= vm;
        }

        const rr = Math.max(0, Math.min(255, r));
        const gg = Math.max(0, Math.min(255, g));
        const bb = Math.max(0, Math.min(255, b));
        dst[i] = rr;
        dst[i + 1] = gg;
        dst[i + 2] = bb;
        dst[i + 3] = 255;

        const bIdx = Math.min(31, Math.floor((0.299 * rr + 0.587 * gg + 0.114 * bb) / 8));
        bins[bIdx] += 1;
      }
    }

    ctx.putImageData(outData, 0, 0);
    if (splitCompare) {
      ctx.fillStyle = "rgba(251, 191, 36, 0.9)";
      ctx.fillRect(splitX - 1, 0, 2, ch);
    }

    const maxBin = Math.max(1, ...bins);
    setHistBins(bins.map((v) => Math.round((v / maxBin) * 100)));
  }, [recipe, splitCompare, splitPct, imgLoadedNonce]);

  const applyPreset = (presetId: string) => {
    const found = FILM_PRESETS.find((p) => p.id === presetId);
    if (!found) return;
    setRecipe((prev) => ({
      ...DEFAULT_RECIPE,
      rotate_deg: prev.rotate_deg,
      straighten_deg: prev.straighten_deg,
      flip_h: prev.flip_h,
      crop: prev.crop,
      preset: presetId,
      ...found.overrides,
    }));
  };

  const applyCropRatio = (targetRatio: number | null) => {
    if (targetRatio === null || !imgRef.current) {
      setRecipe((r) => ({ ...r, crop: null }));
      return;
    }
    const baseRatio = imgRef.current.naturalWidth / Math.max(1, imgRef.current.naturalHeight);
    if (targetRatio > baseRatio) {
      const h = Math.max(0.1, Math.min(1, baseRatio / targetRatio));
      setRecipe((r) => ({ ...r, crop: { x: 0, y: (1 - h) / 2, w: 1, h } }));
    } else {
      const w = Math.max(0.1, Math.min(1, targetRatio / baseRatio));
      setRecipe((r) => ({ ...r, crop: { x: (1 - w) / 2, y: 0, w, h: 1 } }));
    }
  };

  const handleSave = async () => {
    if (!item) return;
    setSaving(true);
    setNotice(null);
    try {
      const updated = await photosApi.saveRecipe(item.id, recipe);
      onUpdated(updated);
      setNotice("Saved non-destructive recipe & updated WebP thumbnails (original untouched).");
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to save recipe");
    } finally {
      setSaving(false);
    }
  };

  const handleExport = async () => {
    if (!item) return;
    setExporting(true);
    setNotice(null);
    try {
      await photosApi.saveRecipe(item.id, recipe);
      const res = await photosApi.exportItem(item.id, {
        format: "jpeg",
        quality: 94,
        save_to_creations: true,
      });
      onCreatedDerivative(res.item);
      setNotice(`Exported derivative '${res.item.filename}' to Creations folder!`);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to export derivative");
    } finally {
      setExporting(false);
    }
  };

  const sliders: { key: keyof PhotoEditRecipe; label: string; min: number; max: number; step: number }[] = useMemo(
    () => [
      { key: "exposure", label: "Exposure", min: -2, max: 2, step: 0.05 },
      { key: "contrast", label: "Contrast", min: -100, max: 100, step: 1 },
      { key: "highlights", label: "Highlights", min: -100, max: 100, step: 1 },
      { key: "shadows", label: "Shadows", min: -100, max: 100, step: 1 },
      { key: "warmth", label: "Warmth", min: -100, max: 100, step: 1 },
      { key: "tint", label: "Tint", min: -100, max: 100, step: 1 },
      { key: "vibrance", label: "Vibrance", min: -100, max: 100, step: 1 },
      { key: "saturation", label: "Saturation", min: -100, max: 100, step: 1 },
      { key: "sharpness", label: "Sharpness", min: 0, max: 100, step: 1 },
      { key: "vignette", label: "Vignette", min: 0, max: 100, step: 1 },
    ],
    []
  );

  if (!item) {
    return (
      <div className="flex-1 rounded-xl border border-slate-800 bg-[#0d1424] flex flex-col items-center justify-center p-8 text-center space-y-2">
        <Sliders className="w-8 h-8 text-amber-400 opacity-80" />
        <h3 className="text-sm font-bold text-slate-100">Select a Photo to Open in Darkroom Studio</h3>
        <p className="text-xs text-slate-400 max-w-md">
          Open any photo from the Timeline and click <strong>Darkroom (E)</strong> for non-destructive sliders, film presets, live RGB histogram, and crop/straighten.
        </p>
      </div>
    );
  }

  return (
    <div className="flex-1 min-h-0 flex flex-col lg:flex-row gap-3">
      {/* Left Canvas Stage */}
      <div className="flex-1 min-w-0 flex flex-col rounded-xl border border-slate-800 bg-[#080d18] p-3 gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2 min-w-0">
            <span className="font-bold text-slate-100 truncate">{item.filename}</span>
            <span className="text-[11px] text-amber-300 font-semibold">Non-Destructive Canvas</span>
          </div>
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={splitCompare}
                onChange={(e) => setSplitCompare(e.target.checked)}
              />
              Before/After Split
            </label>
            {splitCompare && (
              <input
                type="range"
                min={5}
                max={95}
                value={splitPct}
                onChange={(e) => setSplitPct(Number(e.target.value))}
                className="w-24 accent-amber-400"
              />
            )}
            <button
              type="button"
              onClick={() => onOpenAiLab(item)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-fuchsia-500/40 bg-fuchsia-500/15 text-fuchsia-200 font-semibold"
            >
              <Sparkles className="w-3.5 h-3.5" />
              AI Lab
            </button>
          </div>
        </div>

        <div className="flex-1 min-h-0 flex items-center justify-center bg-black/50 rounded-lg border border-slate-800/80 overflow-hidden p-2">
          <canvas ref={canvasRef} className="max-w-full max-h-full object-contain rounded" />
        </div>

        {notice && (
          <div className="px-3 py-1.5 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 text-xs">
            {notice}
          </div>
        )}
      </div>

      {/* Right Darkroom Controls */}
      <aside className="w-full lg:w-80 shrink-0 rounded-xl border border-slate-800 bg-[#0d1424] p-3.5 overflow-y-auto space-y-3.5 text-xs">
        {/* Live Histogram */}
        <div className="space-y-1">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Live Luminance Histogram
          </div>
          <div className="h-14 rounded-lg bg-slate-950 border border-slate-800 px-1.5 py-1 flex items-end gap-[2px]">
            {histBins.map((h, i) => (
              <div
                key={i}
                style={{ height: `${Math.max(4, h)}%` }}
                className="flex-1 bg-gradient-to-t from-amber-500/60 to-rose-400/90 rounded-t-[1px]"
              />
            ))}
          </div>
        </div>

        {/* Film Presets */}
        <div className="space-y-1.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Film Presets
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            {FILM_PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => applyPreset(p.id)}
                className={`px-2 py-1.5 rounded-lg border text-[11px] font-semibold transition ${
                  recipe.preset === p.id
                    ? "bg-amber-500/20 border-amber-400 text-amber-200"
                    : "bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-600"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        {/* Transform & Crop */}
        <div className="space-y-1.5 pt-1 border-t border-slate-800">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              Transform &amp; Crop
            </span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setRecipe((r) => ({ ...r, rotate_deg: (r.rotate_deg + 90) % 360 }))}
                className="p-1.5 rounded bg-slate-950 border border-slate-800 text-slate-200 hover:border-amber-500/50"
                title="Rotate 90°"
              >
                <RotateCw className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setRecipe((r) => ({ ...r, flip_h: !r.flip_h }))}
                className={`p-1.5 rounded border ${
                  recipe.flip_h
                    ? "bg-amber-500/20 border-amber-500/40 text-amber-200"
                    : "bg-slate-950 border-slate-800 text-slate-200"
                }`}
                title="Flip Horizontal"
              >
                <FlipHorizontal className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
          <div className="flex flex-wrap gap-1">
            {CROP_RATIOS.map((cr) => (
              <button
                key={cr.id}
                type="button"
                onClick={() => applyCropRatio(cr.ratio)}
                className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10.5px] text-slate-300 hover:border-amber-500/40"
              >
                {cr.label}
              </button>
            ))}
          </div>
          <div className="space-y-0.5">
            <div className="flex justify-between text-[11px] text-slate-400">
              <span>Straighten</span>
              <span className="tabular-nums text-slate-200">{recipe.straighten_deg.toFixed(1)}°</span>
            </div>
            <input
              type="range"
              min={-15}
              max={15}
              step={0.5}
              value={recipe.straighten_deg}
              onChange={(e) => setRecipe((r) => ({ ...r, straighten_deg: Number(e.target.value) }))}
              className="w-full accent-amber-400"
            />
          </div>
        </div>

        {/* Sliders */}
        <div className="space-y-2 pt-1 border-t border-slate-800">
          {sliders.map((s) => {
            const val = Number(recipe[s.key] ?? 0);
            return (
              <div key={s.key} className="space-y-0.5">
                <div className="flex justify-between text-[11px]">
                  <span className="text-slate-300">{s.label}</span>
                  <span className="tabular-nums font-mono text-amber-300">
                    {s.step < 1 ? val.toFixed(2) : val}
                  </span>
                </div>
                <input
                  type="range"
                  min={s.min}
                  max={s.max}
                  step={s.step}
                  value={val}
                  onChange={(e) =>
                    setRecipe((r) => ({ ...r, [s.key]: Number(e.target.value) }))
                  }
                  className="w-full accent-rose-400"
                />
              </div>
            );
          })}
        </div>

        {/* Action Buttons */}
        <div className="pt-2 border-t border-slate-800 space-y-2">
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setRecipe({ ...DEFAULT_RECIPE })}
              className="inline-flex items-center justify-center gap-1.5 py-2 rounded-lg border border-slate-700 bg-slate-900 text-slate-300 hover:text-white font-semibold"
            >
              <Undo2 className="w-3.5 h-3.5" />
              Reset
            </button>
            <button
              type="button"
              onClick={() => void handleSave()}
              disabled={saving}
              className="inline-flex items-center justify-center gap-1.5 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold"
            >
              <Save className="w-3.5 h-3.5" />
              {saving ? "Saving..." : "Save Recipe"}
            </button>
          </div>
          <button
            type="button"
            onClick={() => void handleExport()}
            disabled={exporting}
            className="w-full inline-flex items-center justify-center gap-1.5 py-2 rounded-lg border border-emerald-500/40 bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-200 font-bold"
          >
            <Download className="w-3.5 h-3.5" />
            {exporting ? "Exporting..." : "Export Derivative to Creations"}
          </button>
        </div>
      </aside>
    </div>
  );
};
