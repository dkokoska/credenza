import React, { useEffect, useMemo, useState } from "react";
import {
  Camera,
  Check,
  ChevronLeft,
  ChevronRight,
  Flag,
  Heart,
  Info,
  MapPin,
  RotateCcw,
  ScanFace,
  ScanSearch,
  Sliders,
  Star,
  Tag,
  Trash2,
  Tv,
  User,
  Users,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { faceThumbUrl, photoMediaUrl, photoThumbUrl, photosApi } from "../api";
import type { PhotoFaceTag, PhotoItem, PhotoPerson } from "../types";

const LIGHTBOX_INFO_KEY = "credenza.darkroom.lightboxInfoOpen";
const LIGHTBOX_FACES_KEY = "credenza.darkroom.lightboxFacesOpen";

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
  onFindSimilar?: (item: PhotoItem) => void;
  onFacesChanged?: () => void;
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
  onFindSimilar,
  onFacesChanged,
}) => {
  const [notes, setNotes] = useState(item.notes || "");
  const [tagInput, setTagInput] = useState("");
  const [dateInput, setDateInput] = useState((item.captured_at || item.captured_date || "").slice(0, 16));
  const [editingDate, setEditingDate] = useState(false);
  const [saving, setSaving] = useState(false);
  const [faces, setFaces] = useState<PhotoFaceTag[]>([]);
  const [knownPeople, setKnownPeople] = useState<PhotoPerson[]>([]);
  const [namingFaceId, setNamingFaceId] = useState<number | null>(null);
  const [faceNameDraft, setFaceNameDraft] = useState("");
  const [brokenFaceThumbs, setBrokenFaceThumbs] = useState<Set<number>>(new Set());
  const [infoOpen, setInfoOpen] = useState<boolean>(() => {
    try {
      return localStorage.getItem(LIGHTBOX_INFO_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [zoomed, setZoomed] = useState(false);
  const [stageHovered, setStageHovered] = useState(false);
  const [showFacesOverlay, setShowFacesOverlay] = useState<boolean>(() => {
    try {
      return localStorage.getItem(LIGHTBOX_FACES_KEY) !== "0";
    } catch {
      return true;
    }
  });
  const [activeFaceId, setActiveFaceId] = useState<number | null>(null);
  const [overlayFaceDraft, setOverlayFaceDraft] = useState("");
  const [savingFaceOverlay, setSavingFaceOverlay] = useState(false);

  const toggleFacesOverlay = () => {
    setShowFacesOverlay((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(LIGHTBOX_FACES_KEY, next ? "1" : "0");
      } catch {
        // ignore
      }
      return next;
    });
  };

  const toggleInfoOpen = () => {
    setInfoOpen((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(LIGHTBOX_INFO_KEY, next ? "1" : "0");
      } catch {
        // ignore
      }
      return next;
    });
  };

  useEffect(() => {
    photosApi
      .listPeople(false)
      .then((res) => setKnownPeople((res.people || []).filter((p) => Boolean(p.name.trim()))))
      .catch(() => {});
  }, []);

  const distinctKnownNames = useMemo(() => {
    const seen = new Set<string>();
    const names: string[] = [];
    for (const p of knownPeople) {
      const clean = p.name.trim();
      if (!clean) continue;
      const low = clean.toLowerCase();
      if (!seen.has(low)) {
        seen.add(low);
        names.push(clean);
      }
    }
    return names;
  }, [knownPeople]);

  const headerPeople = useMemo(() => {
    const out: Array<{ name: string; personId: number | null }> = [];
    const seen = new Set<string>();
    for (const f of faces) {
      const nm = (f.person_name || "").trim();
      if (!nm) continue;
      const low = nm.toLowerCase();
      if (!seen.has(low)) {
        seen.add(low);
        out.push({ name: nm, personId: f.person_id ?? null });
      }
    }
    if (out.length === 0 && item.people_names && item.people_names.length > 0) {
      for (const nm of item.people_names) {
        const clean = nm.trim();
        if (!clean) continue;
        const low = clean.toLowerCase();
        if (!seen.has(low)) {
          seen.add(low);
          out.push({ name: clean, personId: null });
        }
      }
    }
    return out;
  }, [faces, item.people_names]);

  const extractUniquePeopleNames = (faceList: PhotoFaceTag[]): string[] => {
    const seen = new Set<string>();
    const names: string[] = [];
    for (const f of faceList) {
      const nm = (f.person_name || "").trim();
      if (!nm) continue;
      const low = nm.toLowerCase();
      if (!seen.has(low)) {
        seen.add(low);
        names.push(nm);
      }
    }
    return names;
  };

  useEffect(() => {
    setNotes(item.notes || "");
    setDateInput((item.captured_at || item.captured_date || "").slice(0, 16));
    setEditingDate(false);
    setNamingFaceId(null);
    setFaceNameDraft("");
    setActiveFaceId(null);
    setOverlayFaceDraft("");
    setZoomed(false);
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
        if (activeFaceId != null) {
          setActiveFaceId(null);
          return;
        }
        if (zoomed) {
          setZoomed(false);
          return;
        }
        onClose();
      } else if (ev.key === "ArrowLeft" && hasPrev) {
        ev.preventDefault();
        onPrev();
      } else if (ev.key === "ArrowRight" && hasNext) {
        ev.preventDefault();
        onNext();
      } else if (ev.key.toLowerCase() === "i") {
        ev.preventDefault();
        toggleInfoOpen();
      } else if (ev.key.toLowerCase() === "z" && item.media_type !== "video") {
        ev.preventDefault();
        setZoomed((z) => !z);
      } else if (/^[1-5]$/.test(ev.key)) {
        const val = Number(ev.key);
        void patch({ rating: item.rating === val ? 0 : val });
      } else if (ev.key.toLowerCase() === "f") {
        void patch({ favorite: !item.favorite });
      } else if (ev.key.toLowerCase() === "p") {
        void patch({ flag: item.flag === "pick" ? "unflagged" : "pick" });
      } else if (ev.key.toLowerCase() === "x") {
        void patch({ flag: item.flag === "reject" ? "unflagged" : "reject" });
      } else if (ev.key === "Delete" && !item.trashed) {
        ev.preventDefault();
        void handleTrash();
      } else if (ev.key.toLowerCase() === "e" && item.media_type !== "video") {
        onOpenStudio(item);
      } else if (ev.key.toLowerCase() === "g" && item.media_type !== "video") {
        onOpenAiLab(item);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const handleSaveOverlayFace = async (face: PhotoFaceTag, rawName: string) => {
    const clean = rawName.trim();
    if (!clean || savingFaceOverlay) return;
    setSavingFaceOverlay(true);
    try {
      const match = knownPeople.find((p) => p.name.trim().toLowerCase() === clean.toLowerCase());
      if (match) {
        if (!face.person_name && face.person_id != null) {
          await photosApi.updatePerson(face.person_id, { name: clean });
        } else {
          await photosApi.reassignFace(face.face_id, { person_id: match.id });
        }
      } else if (!face.person_name && face.person_id != null) {
        await photosApi.updatePerson(face.person_id, { name: clean });
      } else {
        const split = await photosApi.reassignFace(face.face_id, { unassign: true });
        await photosApi.updatePerson(split.person_id, { name: clean });
      }
      const [facesRes, pplRes] = await Promise.all([
        photosApi.getPhotoFaces(item.id),
        photosApi.listPeople(false).catch(() => null),
      ]);
      const nextFaces = facesRes.faces || [];
      setFaces(nextFaces);
      onUpdated({ ...item, people_names: extractUniquePeopleNames(nextFaces) });
      if (pplRes) {
        setKnownPeople((pplRes.people || []).filter((p) => Boolean(p.name.trim())));
      }
      setActiveFaceId(null);
      setOverlayFaceDraft("");
      onFacesChanged?.();
    } finally {
      setSavingFaceOverlay(false);
    }
  };

  const handleUnassignOverlayFace = async (faceId: number) => {
    setSavingFaceOverlay(true);
    try {
      const res = await photosApi.reassignFace(faceId, { unassign: true });
      const nextFaces = res.faces || [];
      setFaces(nextFaces);
      onUpdated({ ...item, people_names: extractUniquePeopleNames(nextFaces) });
      setActiveFaceId(null);
      onFacesChanged?.();
    } finally {
      setSavingFaceOverlay(false);
    }
  };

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
            {headerPeople.length > 0 && (
              <div className="flex flex-wrap items-center gap-1">
                {headerPeople.slice(0, 5).map((hp) => (
                  <button
                    key={hp.name}
                    type="button"
                    disabled={hp.personId == null || !onFilterByPerson}
                    onClick={() => {
                      if (hp.personId != null && onFilterByPerson) {
                        onFilterByPerson(hp.personId, hp.name);
                        onClose();
                      }
                    }}
                    className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-400/40 text-emerald-200 hover:bg-emerald-500/25 disabled:hover:bg-emerald-500/15 text-[10.5px] font-semibold transition"
                    title={hp.personId != null ? `View all photos of ${hp.name}` : hp.name}
                  >
                    <Users className="w-2.5 h-2.5" />
                    {hp.name}
                  </button>
                ))}
                {headerPeople.length > 5 && (
                  <span className="text-[10px] text-emerald-300/80">
                    +{headerPeople.length - 5}
                  </span>
                )}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {faces.length > 0 && item.media_type !== "video" && (
              <button
                type="button"
                onClick={toggleFacesOverlay}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
                  showFacesOverlay
                    ? "border-amber-400 bg-amber-500/25 text-amber-100"
                    : "border-slate-700 bg-slate-900 text-slate-300 hover:border-amber-500/45"
                }`}
                title="Toggle clickable face boxes on photo"
              >
                <ScanFace className="w-3.5 h-3.5" />
                Faces ({faces.length})
              </button>
            )}
            {item.media_type !== "video" && (
              <button
                type="button"
                onClick={() => setZoomed((z) => !z)}
                className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
                  zoomed
                    ? "border-sky-400 bg-sky-500/25 text-sky-100"
                    : "border-slate-700 bg-slate-900 text-slate-300 hover:border-slate-600"
                }`}
                title="Toggle 100% zoom (Z)"
              >
                {zoomed ? <ZoomOut className="w-3.5 h-3.5" /> : <ZoomIn className="w-3.5 h-3.5" />}
                {zoomed ? "Fit" : "Zoom"}
              </button>
            )}
            {onFindSimilar && (
              <button
                type="button"
                onClick={() => onFindSimilar(item)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 text-sky-200 text-xs font-semibold hover:bg-sky-500/25"
                title="Find visually & semantically similar photos"
              >
                <ScanSearch className="w-3.5 h-3.5" />
                Find Similar
              </button>
            )}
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
              <button
                type="button"
                onClick={() => onOpenStudio(item)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 text-amber-200 text-xs font-semibold hover:bg-amber-500/25"
                title="Edit (Adjust E · AI Lab G)"
              >
                <Sliders className="w-3.5 h-3.5" />
                Edit
              </button>
            )}
            <button
              type="button"
              onClick={toggleInfoOpen}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
                infoOpen
                  ? "border-amber-400/60 bg-amber-500/20 text-amber-100"
                  : "border-slate-700 bg-slate-900 text-slate-300 hover:border-slate-600"
              }`}
              title="Toggle EXIF, People & Notes inspector (I)"
            >
              <Info className="w-3.5 h-3.5" />
              Info
            </button>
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
        <div
          onMouseEnter={() => setStageHovered(true)}
          onMouseLeave={() => setStageHovered(false)}
          onClick={() => {
            if (activeFaceId != null) setActiveFaceId(null);
          }}
          className={`flex-1 min-h-0 flex relative rounded-xl bg-black/75 border border-slate-800/80 ${
            zoomed
              ? "overflow-auto items-start justify-start p-4"
              : "overflow-hidden items-center justify-center"
          }`}
        >
          {hasPrev && !zoomed && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onPrev();
              }}
              className="absolute left-3 z-20 p-2 rounded-full bg-slate-950/80 border border-slate-700 text-slate-200 hover:text-white"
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
            <div className="relative inline-block leading-none">
              <img
                src={
                  item.has_edits || item.media_type === "raw"
                    ? photoThumbUrl(item.id, "lg", item.thumb_version)
                    : photoMediaUrl(item.id)
                }
                alt={item.filename}
                onClick={(e) => {
                  if (activeFaceId != null) return;
                  e.stopPropagation();
                  setZoomed((z) => !z);
                }}
                className={
                  zoomed
                    ? "max-w-none w-auto h-auto select-none block cursor-zoom-out"
                    : "max-w-full max-h-[calc(100vh-145px)] w-auto h-auto select-none block cursor-zoom-in"
                }
              />

              {/* Clickable Face Bounding-Box Overlays */}
              {!zoomed &&
                faces.length > 0 &&
                (showFacesOverlay || stageHovered || activeFaceId !== null) && (
                  <div className="absolute inset-0 pointer-events-none z-10">
                    <datalist id="lightbox-known-people">
                      {distinctKnownNames.map((n) => (
                        <option key={n} value={n} />
                      ))}
                    </datalist>
                    {faces.map((f) => {
                      if (!Array.isArray(f.bbox) || f.bbox.length < 4) return null;
                      const [nx1, ny1, nx2, ny2] = f.bbox;
                      const wPct = Math.max(2, (nx2 - nx1) * 100);
                      const hPct = Math.max(2, (ny2 - ny1) * 100);
                      const isActive = activeFaceId === f.face_id;
                      const isNamed = Boolean(f.person_name);
                      const showUnnamed = stageHovered || isActive;
                      if (!isNamed && !showUnnamed) return null;
                      return (
                        <div
                          key={f.face_id}
                          style={{
                            left: `${Math.max(0, Math.min(98, nx1 * 100))}%`,
                            top: `${Math.max(0, Math.min(98, ny1 * 100))}%`,
                            width: `${Math.min(100 - nx1 * 100, wPct)}%`,
                            height: `${Math.min(100 - ny1 * 100, hPct)}%`,
                          }}
                          className="absolute pointer-events-auto"
                        >
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              if (isActive) {
                                setActiveFaceId(null);
                              } else {
                                setActiveFaceId(f.face_id);
                                setOverlayFaceDraft(f.person_name || "");
                              }
                            }}
                            className={`w-full h-full rounded-lg border-2 transition relative ${
                              isActive
                                ? "border-amber-300 bg-amber-400/10 ring-2 ring-amber-400/40"
                                : isNamed
                                ? "border-emerald-400/75 hover:border-emerald-300"
                                : "border-amber-400/60 border-dashed opacity-60 hover:opacity-100 hover:border-amber-300"
                            }`}
                            title={f.person_name ? `${f.person_name} — click to edit` : "Click to name face"}
                          >
                            <span
                              className={`absolute -bottom-5 left-1/2 -translate-x-1/2 px-1.5 py-0.5 rounded text-[10px] font-bold whitespace-nowrap shadow ${
                                isNamed
                                  ? "bg-slate-950/90 border border-emerald-400/50 text-emerald-200"
                                  : "bg-amber-400 text-slate-950"
                              }`}
                            >
                              {f.person_name || "Who?"}
                            </span>
                          </button>

                          {isActive && (
                            <div
                              onClick={(e) => e.stopPropagation()}
                              className="absolute left-1/2 -translate-x-1/2 top-full mt-6 w-56 rounded-xl border border-slate-700 bg-[#0d1424]/95 backdrop-blur-md p-2.5 shadow-2xl z-30 space-y-2 text-xs"
                            >
                              <form
                                onSubmit={(e) => {
                                  e.preventDefault();
                                  void handleSaveOverlayFace(f, overlayFaceDraft);
                                }}
                                className="flex items-center gap-1"
                              >
                                <input
                                  type="text"
                                  autoFocus
                                  list="lightbox-known-people"
                                  value={overlayFaceDraft}
                                  onChange={(e) => setOverlayFaceDraft(e.target.value)}
                                  placeholder="Type or pick name..."
                                  className="flex-1 min-w-0 px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 text-[11px] focus:outline-none focus:border-amber-400"
                                />
                                <button
                                  type="submit"
                                  disabled={savingFaceOverlay || !overlayFaceDraft.trim()}
                                  className="p-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 disabled:opacity-40"
                                  title="Save person name"
                                >
                                  <Check className="w-3.5 h-3.5" />
                                </button>
                              </form>
                              <div className="flex items-center justify-between gap-1 text-[10.5px]">
                                {f.person_name && f.person_id != null && onFilterByPerson ? (
                                  <button
                                    type="button"
                                    onClick={() => {
                                      onFilterByPerson(f.person_id!, f.person_name);
                                      onClose();
                                    }}
                                    className="text-amber-300 hover:text-amber-200 font-semibold"
                                  >
                                    View all photos
                                  </button>
                                ) : (
                                  <span className="text-slate-500">Local Face Tag</span>
                                )}
                                {f.person_name && (
                                  <button
                                    type="button"
                                    disabled={savingFaceOverlay}
                                    onClick={() => void handleUnassignOverlayFace(f.face_id)}
                                    className="text-rose-300 hover:text-rose-200"
                                  >
                                    Not this person
                                  </button>
                                )}
                              </div>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
            </div>
          )}
          {hasNext && !zoomed && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onNext();
              }}
              className="absolute right-3 z-20 p-2 rounded-full bg-slate-950/80 border border-slate-700 text-slate-200 hover:text-white"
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
              title="Move to Trash (Del)"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-700 bg-slate-900 text-slate-300 hover:text-rose-300 hover:border-rose-500/40"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Trash (Del)
            </button>
          )}
        </div>
      </div>

      {/* Right EXIF, Palette, AI OCR & Notes Inspector (toggled via Info button or 'I' key) */}
      {infoOpen && (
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
                            return photosApi.getPhotoFaces(item.id).then((res) => {
                              const nextFaces = res.faces || [];
                              setFaces(nextFaces);
                              onUpdated({ ...item, people_names: extractUniquePeopleNames(nextFaces) });
                              onFacesChanged?.();
                            });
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
                      <div className="flex items-center gap-1">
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
                        <button
                          type="button"
                          onClick={() => {
                            void photosApi
                              .reassignFace(f.face_id, { unassign: true })
                              .then((res) => {
                                const nextFaces = res.faces || [];
                                setFaces(nextFaces);
                                onUpdated({ ...item, people_names: extractUniquePeopleNames(nextFaces) });
                                onFacesChanged?.();
                              });
                          }}
                          title="Not this person — split face to unnamed cluster"
                          className="text-slate-500 hover:text-rose-300 pl-0.5"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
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
      )}
    </div>
  );
};
