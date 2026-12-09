import React, { useEffect, useRef, useState } from "react";
import { Camera, Loader2, Sparkles, Upload, X } from "lucide-react";
import { gamesApi } from "../api";
import type { GameType } from "../types";

export type CrosswordSizeKey = "mini" | "midi" | "quick" | "standard" | "sunday";

interface Props {
  open: boolean;
  geminiConfigured: boolean;
  initialGameType?: "crossword" | "connections" | "trivia" | "spectrum";
  initialIncludePicture?: boolean;
  onClose: () => void;
  onLaunchCustomPuzzle: (gameType: GameType, puzzleId: number, size?: string) => void;
}

export const ThemeGeneratorModal: React.FC<Props> = ({
  open,
  geminiConfigured,
  initialGameType = "connections",
  initialIncludePicture = false,
  onClose,
  onLaunchCustomPuzzle,
}) => {
  const [gameType, setGameType] = useState<"crossword" | "connections" | "trivia" | "spectrum">(
    initialGameType
  );
  const [theme, setTheme] = useState("");
  const [size, setSize] = useState<CrosswordSizeKey>("quick");
  const [difficulty, setDifficulty] = useState<"easy" | "medium" | "hard">("medium");
  const [includePicture, setIncludePicture] = useState(initialIncludePicture);
  const [pictureQuery, setPictureQuery] = useState("");
  const [hideCaption, setHideCaption] = useState(true);
  const [imageBase64, setImageBase64] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const isOpenRef = useRef(open);
  isOpenRef.current = open;

  useEffect(() => {
    if (open) {
      setGameType(initialGameType);
      setIncludePicture(initialIncludePicture);
      setTheme("");
      setPictureQuery("");
      setImageBase64(null);
      setErr(null);
    }
  }, [open, initialGameType, initialIncludePicture]);

  if (!open) return null;

  const handlePhotoUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 6 * 1024 * 1024) {
      setErr("Photo must be 6 MB or smaller.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setImageBase64(reader.result);
        setIncludePicture(true);
        setErr(null);
      }
    };
    reader.readAsDataURL(file);
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!theme.trim()) return;
    setLoading(true);
    setErr(null);
    try {
      const res = await gamesApi.generateTheme({
        game_type: gameType,
        theme: theme.trim(),
        size,
        difficulty,
        include_picture: includePicture,
        picture_query: pictureQuery.trim(),
        hide_caption: hideCaption,
        image_base64: includePicture ? imageBase64 : null,
      });
      if (!isOpenRef.current) return;
      onLaunchCustomPuzzle(gameType, res.custom_puzzle.id, gameType === "crossword" ? size : undefined);
      onClose();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "Failed to generate custom theme.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm">
      <div className="w-full max-w-md max-h-[90vh] flex flex-col bg-[#0d1424] border border-slate-700 rounded-2xl shadow-2xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-emerald-400" />
            <h3 className="text-sm font-bold text-slate-100">Custom Theme Studio (Gemini)</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleGenerate} className="p-4 space-y-4 overflow-y-auto flex-1">
          {!geminiConfigured && (
            <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200">
              No Gemini API key configured yet — add one in System Settings to generate live custom themes. Built-in offline puzzles always work without a key.
            </div>
          )}

          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-slate-300">Game Type</label>
            <div className="grid grid-cols-2 gap-2">
              {(
                [
                  { id: "connections", label: "4×4 Connections" },
                  { id: "crossword", label: "Crossword" },
                  { id: "trivia", label: "Trivia Duel" },
                  { id: "spectrum", label: "Spectrum Scales" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setGameType(opt.id)}
                  className={`px-3 py-2 rounded-lg text-xs font-semibold border transition ${
                    gameType === opt.id
                      ? "bg-emerald-500/20 border-emerald-500 text-emerald-200"
                      : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          {gameType === "crossword" && (
            <div className="space-y-3">
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-slate-300">Crossword Size</label>
                <div className="grid grid-cols-5 gap-1.5">
                  {(
                    [
                      { id: "mini", label: "Mini", sub: "5–7" },
                      { id: "midi", label: "Midi", sub: "9×9" },
                      { id: "quick", label: "Quick", sub: "11×11" },
                      { id: "standard", label: "Standard", sub: "13×13" },
                      { id: "sunday", label: "Sunday", sub: "15×15" },
                    ] as const
                  ).map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => setSize(s.id)}
                      className={`px-2 py-1.5 rounded-lg text-center border ${
                        size === s.id
                          ? "bg-cyan-500/20 border-cyan-500 text-cyan-200"
                          : "bg-slate-900 border-slate-700 text-slate-400"
                      }`}
                    >
                      <div className="text-[11px] font-bold">{s.label}</div>
                      <div className="text-[10px] opacity-75">{s.sub}</div>
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-slate-300">Difficulty</label>
                <div className="grid grid-cols-3 gap-1.5">
                  {(["easy", "medium", "hard"] as const).map((d) => (
                    <button
                      key={d}
                      type="button"
                      onClick={() => setDifficulty(d)}
                      className={`py-1.5 rounded-lg text-xs font-semibold border capitalize ${
                        difficulty === d
                          ? "bg-emerald-500/20 border-emerald-500 text-emerald-200"
                          : "bg-slate-900 border-slate-700 text-slate-400"
                      }`}
                    >
                      {d}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-slate-300">Subject / Theme</label>
            <input
              type="text"
              value={theme}
              onChange={(e) => setTheme(e.target.value)}
              placeholder="e.g. Science, 90s Rom-Coms, Pittsburgh Pirates..."
              className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
              autoFocus
            />
          </div>

          {/* Picture in Game Options */}
          <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3 space-y-2.5">
            <label className="flex items-center justify-between gap-2 cursor-pointer">
              <span className="flex items-center gap-2 text-xs font-semibold text-cyan-200">
                <Camera className="w-3.5 h-3.5 text-cyan-400" />
                <span>Include a Picture as Part of the Game</span>
              </span>
              <input
                type="checkbox"
                checked={includePicture}
                onChange={(e) => {
                  setIncludePicture(e.target.checked);
                  if (!e.target.checked) setImageBase64(null);
                }}
                className="rounded border-slate-600 bg-slate-900"
              />
            </label>

            {includePicture && (
              <div className="space-y-2 pt-1">
                <div className="space-y-1">
                  <label className="text-[11px] text-slate-400">
                    Picture Subject (auto-fetched photo, or leave blank to use Theme)
                  </label>
                  <input
                    type="text"
                    value={pictureQuery}
                    onChange={(e) => setPictureQuery(e.target.value)}
                    disabled={!!imageBase64}
                    placeholder="e.g. Albert Einstein, Eiffel Tower, James Webb Telescope..."
                    className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 disabled:opacity-50"
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-medium text-slate-200 cursor-pointer">
                    <Upload className="w-3.5 h-3.5 text-emerald-400" />
                    <span>{imageBase64 ? "Replace Uploaded Photo" : "Or Upload Your Own Photo"}</span>
                    <input
                      type="file"
                      accept="image/*"
                      onChange={handlePhotoUpload}
                      className="hidden"
                    />
                  </label>
                  {imageBase64 && (
                    <button
                      type="button"
                      onClick={() => setImageBase64(null)}
                      className="text-[11px] text-rose-300 hover:underline"
                    >
                      Remove Photo
                    </button>
                  )}
                </div>

                {imageBase64 && (
                  <img
                    src={imageBase64}
                    alt="Uploaded preview"
                    className="max-h-28 rounded-lg border border-slate-700 mx-auto object-contain"
                  />
                )}

                <label className="flex items-center gap-2 text-[11px] text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={hideCaption}
                    onChange={(e) => setHideCaption(e.target.checked)}
                    className="rounded border-slate-600 bg-slate-900"
                  />
                  <span>Hide photo caption until puzzle is solved (great for guessing!)</span>
                </label>
              </div>
            )}
          </div>

          {err && (
            <div className="p-2.5 rounded-lg bg-rose-500/15 border border-rose-500/40 text-xs text-rose-200">
              {err}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading || !theme.trim() || !geminiConfigured}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-xs font-bold transition"
            >
              {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
              <span>{loading ? "Creating Puzzle..." : "Generate & Play"}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
