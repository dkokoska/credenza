import React, { useEffect, useState } from "react";
import {
  Camera,
  ChevronLeft,
  ChevronRight,
  Flag,
  Heart,
  MapPin,
  RotateCcw,
  Sliders,
  Sparkles,
  Star,
  Tag,
  Trash2,
  Tv,
  User,
  Users,
  X,
} from "lucide-react";
import { faceThumbUrl, photoMediaUrl, photoThumbUrl, photosApi } from "../api";
import type { PhotoFaceTag, PhotoItem } from "../types";

interface Props {
  item: PhotoItem;
  hasPrev: boolean;
  hasNext: boolean;
  onClose: () => void;
  onPrev: () => void;
  onNext: () => void;
  onUpdated: (item: PhotoItem) => void;
  onTrashed: (id: number) => void;
  onOpenStudio: (item: PhotoItem) => void;
  onOpenAiLab: (item: PhotoItem) => void;
  onCastPhoto?: (item: PhotoItem) => void;
  onFilterByPerson?: (personId: number, personName: string) => void;
}

export const PhotoLightboxModal: React.FC<Props> = ({
  item,
  hasPrev,
  hasNext,
  onClose,
  onPrev,
  onNext,
  onUpdated,
  onTrashed,
  onOpenStudio,
  onOpenAiLab,
  onCastPhoto,
  onFilterByPerson,
}) => {
  const [notes, setNotes] = useState(item.notes || "");
  const [tagInput, setTagInput] = useState("");
  const [dateInput, setDateInput] = useState((item.captured_at || item.captured_date || "").slice(0, 16));
  const [editingDate, setEditingDate] = useState(false);
  const [saving, setSaving] = useState(false);
  const [faces, setFaces] = useState<PhotoFaceTag[]>([]);
  const [namingFaceId, setNamingFaceId] = useState<number | null>(null);
  const [faceNameDraft, setFaceNameDraft] = useState("");
  const [brokenFaceThumbs, setBrokenFaceThumbs] = useState<Set<number>>(new Set());

  useEffect(() => {
    setNotes(item.notes || "");
    setDateInput((item.captured_at || item.captured_date || "").slice(0, 16));
    setEditingDate(false);
    setNamingFaceId(null);
    setFaceNameDraft("");
    let active = true;
    photosApi
      .getPhotoFaces(item.id)
      .then((res) => {
        if (active) setFaces(res.faces || []);
      })
      .catch(() => {
        if (active) setFaces([]);
      });
    return () => {
      active = false;
    };
  }, [item.id, item.notes, item.captured_at, item.captured_date]);

  const patch = async (fields: Parameters<typeof photosApi.patchItem>[1]) => {
    setSaving(true);
    try {
      const updated = await photosApi.patchItem(item.id, fields);
      onUpdated(updated);
    } finally {
      setSaving(false);
    }
  };

  const handleTrash = async () => {
    await photosApi.batchUpdate({ photo_ids: [item.id], action: "trash" });
    onTrashed(item.id);
  };

  const handleRestoreFromTrash = async () => {
    setSaving(true);
    try {
      await photosApi.batchUpdate({ photo_ids: [item.id], action: "restore" });
      onTrashed(item.id);
    } finally {
      setSaving(false);
    }
  };

  const handlePermanentDelete = async () => {
    setSaving(true);
    try {
      await photosApi.batchUpdate({ photo_ids: [item.id], action: "permanent_delete" });
      onTrashed(item.id);
    } finally {
      setSaving(false);
    }
  };

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      const tgt = ev.target as HTMLElement | null;
      if (tgt && (tgt.tagName === "INPUT" || tgt.tagName === "TEXTAREA")) {
        if (ev.key === "Escape") tgt.blur();
        return;
      }
      if (ev.key === "Escape") {
        ev.preventDefault();
        onClose();
      } else if (ev.key === "ArrowLeft" && hasPrev) {
        ev.preventDefault();
        onPrev();
      } else if (ev.key === "ArrowRight" && hasNext) {
        ev.preventDefault();
        onNext();
      } else if (/^[1-5]$/.test(ev.key)) {
        const val = Number(ev.key);
        void patch({ rating: item.rating === val ? 0 : val });
      } else if (ev.key.toLowerCase() === "f") {
        void patch({ favorite: !item.favorite });
      } else if (ev.key.toLowerCase() === "p") {
        void patch({ flag: item.flag === "pick" ? "unflagged" : "pick" });
      } else if (ev.key.toLowerCase() === "x") {
        void patch({ flag: item.flag === "reject" ? "unflagged" : "reject" });
      } else if (ev.key.toLowerCase() === "e" && item.media_type !== "video") {
        onOpenStudio(item);
      } else if (ev.key.toLowerCase() === "g" && item.media_type !== "video") {
        onOpenAiLab(item);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const handleAddTag = (e: React.FormEvent) => {
    e.preventDefault();
    const clean = tagInput.trim();
    if (!clean) return;
    setTagInput("");
    const next = Array.from(new Set([...(item.user_tags || []), clean]));
    void patch({ user_tags: next });
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/95 backdrop-blur-md flex flex-col lg:flex-row">
      {/* Main Stage */}
      <div className="flex-1 min-w-0 flex flex-col relative p-3 lg:p-5">
        <div className="flex items-center justify-between gap-2 pb-2 shrink-0">
          <div className="flex items-center gap-2 min-w-0 text-xs text-slate-300">
            <span className="font-bold text-slate-100 truncate">{item.filename}</span>
            <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] uppercase font-bold">
              {item.media_type}
            </span>
            <span className="text-slate-500">{item.captured_date}</span>
            {item.location_label && (
              <span className="inline-flex items-center gap-1 text-amber-300">
                <MapPin className="w-3 h-3" />
                {item.location_label}
              </span>
            )}
          </div>

          <div className="flex items-center gap-1.5">
            {onCastPhoto && (
              <button
                type="button"
                onClick={() => onCastPhoto(item)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 text-cyan-200 text-xs font-semibold hover:bg-cyan-500/25"
                title="Cast to Apple TV, Google TV Streamer, or Fire TV"
              >
                <Tv className="w-3.5 h-3.5" />
                Cast
              </button>
            )}
            {item.media_type !== "video" && (
              <>
                <button
                  type="button"
                  onClick={() => onOpenStudio(item)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 text-amber-200 text-xs font-semibold hover:bg-amber-500/25"
                  title="Edit in Darkroom Studio (E)"
                >
                  <Sliders className="w-3.5 h-3.5" />
                  Darkroom
                </button>
                <button
                  type="button"
                  onClick={() => onOpenAiLab(item)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-fuchsia-500/40 bg-fuchsia-500/15 text-fuchsia-200 text-xs font-semibold hover:bg-fuchsia-500/25"
                  title="Open Gemini AI Lab (G)"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  AI Lab
                </button>
              </>
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-300 hover:text-white"
              title="Close (Esc)"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Media Viewport */}
        <div className="flex-1 min-h-0 flex items-center justify-center relative rounded-xl bg-black/60 border border-slate-800/80 overflow-hidden">
          {hasPrev && (
            <button
              type="button"
              onClick={onPrev}
              className="absolute left-3 z-10 p-2 rounded-full bg-slate-950/80 border border-slate-700 text-slate-200 hover:text-white"
              title="Previous (←)"
            >
              <ChevronLeft className="w-5 h-5" />
            </button>
          )}
          {item.media_type === "video" ? (
            <video
              key={item.id}
              src={photoMediaUrl(item.id)}
              poster={photoThumbUrl(item.id, "lg", item.thumb_version)}
              controls
              autoPlay
              className="max-w-full max-h-full rounded-lg"
            />
          ) : (
            <img
              src={
                item.has_edits || item.media_type === "raw"
                  ? photoThumbUrl(item.id, "lg", item.thumb_version)
                  : photoMediaUrl(item.id)
              }
              alt={item.filename}
              className="max-w-full max-h-full object-contain select-none"
            />
          )}
          {hasNext && (
            <button
              type="button"
              onClick={onNext}
              className="absolute right-3 z-10 p-2 rounded-full bg-slate-950/80 border border-slate-700 text-slate-200 hover:text-white"
              title="Next (→)"
            >
              <ChevronRight className="w-5 h-5" />
            </button>
          )}
        </div>

        {/* Keyboard Quick-Cull Bar */}
        <div className="pt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs shrink-0">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void patch({ favorite: !item.favorite })}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold ${
                item.favorite
                  ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
                  : "bg-slate-900 border-slate-700 text-slate-300"
              }`}
            >
              <Heart className={`w-3.5 h-3.5 ${item.favorite ? "fill-rose-400" : ""}`} />
              Favorite (F)
            </button>

            <div className="flex items-center gap-0.5 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700">
              {[1, 2, 3, 4, 5].map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => void patch({ rating: item.rating === n ? 0 : n })}
                  className="p-0.5"
                  title={`Rate ${n} stars`}
                >
                  <Star
                    className={`w-4 h-4 ${
                      n <= item.rating ? "text-amber-400 fill-amber-400" : "text-slate-600"
                    }`}
                  />
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => void patch({ flag: item.flag === "pick" ? "unflagged" : "pick" })}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold ${
                item.flag === "pick"
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                  : "bg-slate-900 border-slate-700 text-slate-300"
              }`}
            >
              <Flag className="w-3.5 h-3.5" />
              Pick (P)
            </button>

            <button
              type="button"
              onClick={() => void patch({ flag: item.flag === "reject" ? "unflagged" : "reject" })}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border font-semibold ${
                item.flag === "reject"
                  ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
                  : "bg-slate-900 border-slate-700 text-slate-300"
              }`}
            >
              Reject (X)
            </button>
          </div>

          {item.trashed ? (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleRestoreFromTrash()}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-emerald-500/45 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25 font-semibold disabled:opacity-50"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                Restore
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handlePermanentDelete()}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-rose-500/45 bg-rose-500/15 text-rose-200 hover:bg-rose-500/25 font-semibold disabled:opacity-50"
              >
                <Trash2 className="w-3.5 h-3.5" />
                Delete Permanently
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => void handleTrash()}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-700 bg-slate-900 text-slate-300 hover:text-rose-300 hover:border-rose-500/40"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Move to Trash
            </button>
          )}
        </div>
      </div>

      {/* Right EXIF, Palette, AI OCR & Notes Inspector */}
      <aside className="w-full lg:w-80 shrink-0 border-t lg:border-t-0 lg:border-l border-slate-800 bg-[#0b1120] p-4 overflow-y-auto space-y-4 text-xs">
        <div className="space-y-1.5">
          <div className="font-bold uppercase tracking-wider text-[10.5px] text-slate-400 flex items-center gap-1.5">
            <Camera className="w-3.5 h-3.5 text-amber-400" />
            Capture &amp; EXIF
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 space-y-1 text-[11.5px]">
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-400">Captured</span>
              {editingDate ? (
                <div className="flex items-center gap-1">
                  <input
                    type="datetime-local"
                    value={dateInput}
                    onChange={(e) => setDateInput(e.target.value)}
                    className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[10.5px]"
                  />
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => {
                      void patch({ captured_at: dateInput }).then(() => setEditingDate(false));
                    }}
                    className="px-1.5 py-0.5 rounded bg-amber-400 text-slate-950 font-bold text-[10px]"
                  >
                    Save
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setEditingDate(true)}
                  title="Click to edit capture date/time"
                  className="text-amber-300 hover:underline font-medium tabular-nums"
                >
                  {item.captured_date}
                </button>
              )}
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Dimensions</span>
              <span className="text-slate-200 font-medium tabular-nums">
                {item.width} × {item.height}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Size</span>
              <span className="text-slate-200 tabular-nums">
                {(item.file_size / (1024 * 1024)).toFixed(2)} MB
              </span>
            </div>
            {item.camera_model && (
              <div className="flex justify-between gap-2">
                <span className="text-slate-400">Camera</span>
                <span className="text-slate-200 truncate">{item.camera_model}</span>
              </div>
            )}
            {item.lens_model && (
              <div className="flex justify-between gap-2">
                <span className="text-slate-400">Lens</span>
                <span className="text-slate-200 truncate">{item.lens_model}</span>
              </div>
            )}
            {(item.focal_length_mm || item.aperture || item.shutter_speed || item.iso) && (
              <div className="pt-1 border-t border-slate-800 text-amber-300 font-mono text-[11px]">
                {[
                  item.focal_length_mm ? `${item.focal_length_mm}mm` : "",
                  item.aperture ? `f/${item.aperture}` : "",
                  item.shutter_speed || "",
                  item.iso ? `ISO ${item.iso}` : "",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </div>
            )}
            <div className="pt-1 border-t border-slate-800 text-[10.5px] text-slate-500 break-all">
              {item.rel_path}
            </div>
          </div>
        </div>

        {/* 5-Color Swatch Palette */}
        {item.palette.length > 0 && (
          <div className="space-y-1.5">
            <div className="font-bold uppercase tracking-wider text-[10.5px] text-slate-400">
              Color Palette
            </div>
            <div className="flex gap-1.5">
              {item.palette.map((hex, i) => (
                <div
                  key={`${hex}-${i}`}
                  title={hex}
                  style={{ backgroundColor: hex }}
                  className="flex-1 h-7 rounded-lg border border-slate-700/80"
                />
              ))}
            </div>
          </div>
        )}

        {/* People in this Photo */}
        {faces.length > 0 && (
          <div className="space-y-2">
            <div className="font-bold uppercase tracking-wider text-[10.5px] text-slate-400 flex items-center gap-1.5">
              <Users className="w-3.5 h-3.5 text-amber-400" />
              People ({faces.length})
            </div>
            <div className="flex flex-wrap gap-2">
              {faces.map((f) => {
                const isNaming = namingFaceId === f.face_id;
                return (
                  <div
                    key={f.face_id}
                    className="flex items-center gap-2 rounded-full border border-slate-800 bg-slate-950/80 pl-1 pr-2.5 py-1 text-[11px]"
                  >
                    <div className="w-6 h-6 rounded-full overflow-hidden bg-slate-900 border border-slate-700 flex items-center justify-center shrink-0">
                      {!brokenFaceThumbs.has(f.face_id) ? (
                        <img
                          src={faceThumbUrl(f.face_id)}
                          alt={f.person_name || "Face"}
                          onError={() =>
                            setBrokenFaceThumbs((prev) => new Set(prev).add(f.face_id))
                          }
                          className="w-full h-full object-cover"
                        />
                      ) : (
                        <User className="w-3.5 h-3.5 text-slate-500" />
                      )}
                    </div>

                    {isNaming ? (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          const clean = faceNameDraft.trim();
                          if (!clean || f.person_id == null) return;
                          void photosApi.updatePerson(f.person_id, { name: clean }).then(() => {
                            setNamingFaceId(null);
                            setFaceNameDraft("");
                            return photosApi.getPhotoFaces(item.id).then((res) => setFaces(res.faces || []));
                          });
                        }}
                      >
                        <input
                          type="text"
                          autoFocus
                          value={faceNameDraft}
                          onChange={(e) => setFaceNameDraft(e.target.value)}
                          onBlur={() => setNamingFaceId(null)}
                          placeholder="Type name..."
                          className="w-24 bg-transparent text-slate-100 focus:outline-none text-[11px]"
                        />
                      </form>
                    ) : f.person_name && f.person_id != null ? (
                      <button
                        type="button"
                        onClick={() => {
                          if (onFilterByPerson) {
                            onFilterByPerson(f.person_id!, f.person_name);
                            onClose();
                          }
                        }}
                        title={`View all photos of ${f.person_name}`}
                        className="font-semibold text-amber-200 hover:text-amber-100"
                      >
                        {f.person_name}
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          setNamingFaceId(f.face_id);
                          setFaceNameDraft("");
                        }}
                        className="text-slate-400 hover:text-amber-300"
                      >
                        Name person...
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Tags */}
        <div className="space-y-1.5">
          <div className="font-bold uppercase tracking-wider text-[10.5px] text-slate-400 flex items-center gap-1.5">
            <Tag className="w-3.5 h-3.5 text-rose-400" />
            Tags &amp; AI Scene
          </div>
          <div className="flex flex-wrap gap-1.5">
            {item.ai_scene && (
              <span className="px-2 py-0.5 rounded-full bg-fuchsia-500/15 border border-fuchsia-500/35 text-fuchsia-200 text-[10.5px]">
                {item.ai_scene}
              </span>
            )}
            {item.ai_tags.map((t) => (
              <span
                key={`ai-${t}`}
                className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-slate-300 text-[10.5px]"
              >
                #{t}
              </span>
            ))}
            {item.user_tags.map((t) => (
              <button
                key={`u-${t}`}
                type="button"
                onClick={() =>
                  void patch({ user_tags: item.user_tags.filter((x) => x !== t) })
                }
                title="Click to remove tag"
                className="px-2 py-0.5 rounded-full bg-rose-500/15 border border-rose-500/35 text-rose-200 text-[10.5px] hover:bg-rose-500/25"
              >
                {t} ×
              </button>
            ))}
          </div>
          <form onSubmit={handleAddTag} className="flex gap-1.5">
            <input
              type="text"
              value={tagInput}
              onChange={(e) => setTagInput(e.target.value)}
              placeholder="Add tag..."
              className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-100"
            />
            <button
              type="submit"
              disabled={saving}
              className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold"
            >
              Add
            </button>
          </form>
        </div>

        {/* AI Caption / OCR */}
        {(item.ai_caption || item.ocr_text) && (
          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 space-y-2">
            {item.ai_caption && (
              <div>
                <div className="text-[10px] font-bold uppercase text-fuchsia-300">AI Caption</div>
                <p className="text-slate-200 text-[11.5px] mt-0.5">{item.ai_caption}</p>
              </div>
            )}
            {item.ocr_text && (
              <div>
                <div className="text-[10px] font-bold uppercase text-cyan-300">Extracted OCR Text</div>
                <p className="text-slate-300 text-[11px] font-mono mt-0.5 whitespace-pre-wrap">
                  {item.ocr_text}
                </p>
              </div>
            )}
          </div>
        )}

        {/* Notes */}
        <div className="space-y-1.5">
          <div className="font-bold uppercase tracking-wider text-[10.5px] text-slate-400">
            Caption / Notes
          </div>
          <textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={3}
            placeholder="Write a story or memory about this shot..."
            className="w-full px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-slate-100 resize-none"
          />
          <button
            type="button"
            onClick={() => void patch({ notes })}
            disabled={saving}
            className="w-full py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-200 font-semibold"
          >
            {saving ? "Saving..." : "Save Notes"}
          </button>
        </div>
      </aside>
    </div>
  );
};
