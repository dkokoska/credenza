import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Calendar,
  Compass,
  Eye,
  EyeOff,
  FolderPlus,
  GitMerge,
  Loader2,
  MapPin,
  Pencil,
  Plus,
  ScanFace,
  Sparkles,
  Tag,
  Trash2,
  Tv,
  User,
  Users,
  X,
} from "lucide-react";
import { faceThumbUrl, photosApi, photoThumbUrl } from "../api";
import type {
  AutoTripCard,
  CastFilterPreset,
  FaceScanProgressStatus,
  PhotoFacetsResponse,
  PhotoPeopleResponse,
  PhotoPerson,
  PlacesExploreResponse,
  SmartTopic,
  SubjectsExploreResponse,
} from "../types";

export interface TimelineExploreFilter {
  person_id?: number | null;
  person_name?: string;
  location_label?: string;
  scene?: string;
  tag?: string;
  date_from?: string;
  date_to?: string;
  q?: string;
  favorites_only?: boolean;
}

interface Props {
  facets: PhotoFacetsResponse | null;
  onOpenInTimeline: (filters: TimelineExploreFilter) => void;
  onCastPreset: (preset: CastFilterPreset, label: string) => void;
  onMetadataChanged: () => void;
}

type ExploreSubTab = "people" | "places" | "subjects";

export const PhotoExploreView: React.FC<Props> = ({
  facets,
  onOpenInTimeline,
  onCastPreset,
  onMetadataChanged,
}) => {
  const [subTab, setSubTab] = useState<ExploreSubTab>("people");

  // People state
  const [peopleData, setPeopleData] = useState<PhotoPeopleResponse | null>(null);
  const [includeHidden, setIncludeHidden] = useState(false);
  const [scanStatus, setScanStatus] = useState<FaceScanProgressStatus | null>(null);
  const [draftNames, setDraftNames] = useState<Record<number, string>>({});
  const [editingPersonId, setEditingPersonId] = useState<number | null>(null);
  const [mergeMode, setMergeMode] = useState(false);
  const [mergeIds, setMergeIds] = useState<number[]>([]);
  const [brokenAvatars, setBrokenAvatars] = useState<Set<number>>(new Set());

  // Places & Trips state
  const [placesData, setPlacesData] = useState<PlacesExploreResponse | null>(null);
  const [activeRegion, setActiveRegion] = useState<string>("");
  const [savedTripKeys, setSavedTripKeys] = useState<Set<string>>(new Set());

  // Subjects & Smart Topics state
  const [subjectsData, setSubjectsData] = useState<SubjectsExploreResponse | null>(null);
  const [topicFormOpen, setTopicFormOpen] = useState(false);
  const [topicName, setTopicName] = useState("");
  const [topicScene, setTopicScene] = useState("");
  const [topicTag, setTopicTag] = useState("");
  const [topicLocation, setTopicLocation] = useState("");
  const [topicPersonId, setTopicPersonId] = useState("");
  const [topicSearch, setTopicSearch] = useState("");
  const [topicFavOnly, setTopicFavOnly] = useState(false);

  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [ppl, plc, sub, fst] = await Promise.all([
        photosApi.listPeople(includeHidden),
        photosApi.getExplorePlaces(),
        photosApi.getExploreSubjects(),
        photosApi.getFaceScanStatus().catch(() => null),
      ]);
      setPeopleData(ppl);
      setPlacesData(plc);
      setSubjectsData(sub);
      if (fst && fst.running) setScanStatus(fst);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to load Explore data");
    } finally {
      setLoading(false);
    }
  }, [includeHidden]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  // Poll face scan while active
  useEffect(() => {
    if (!scanStatus?.running) return;
    let active = true;
    const id = window.setInterval(() => {
      photosApi
        .getFaceScanStatus()
        .then((st) => {
          if (!active) return;
          setScanStatus(st);
          if (!st.running) {
            window.clearInterval(id);
            if (st.last_error) {
              setNotice(`Face scan warning: ${st.last_error}`);
            } else {
              setNotice(
                `Face scan finished: ${st.scanned} photo(s) checked, ${st.faces_found} face(s) indexed, ${st.new_people} new cluster(s).`
              );
            }
            void loadAll();
            onMetadataChanged();
          }
        })
        .catch(() => {});
    }, 700);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [scanStatus?.running, loadAll, onMetadataChanged]);

  const handleStartFaceScan = async () => {
    setNotice(null);
    try {
      const st = await photosApi.scanFaces({ limit: 1000, rescan: false, background: true });
      setScanStatus(st);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Could not start face scan");
    }
  };

  const handleSavePersonName = async (person: PhotoPerson, rawName: string) => {
    const clean = rawName.trim();
    if (!clean) return;
    try {
      await photosApi.updatePerson(person.id, { name: clean });
      setEditingPersonId(null);
      setDraftNames((prev) => {
        const next = { ...prev };
        delete next[person.id];
        return next;
      });
      await loadAll();
      onMetadataChanged();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to update name");
    }
  };

  const handleToggleHidePerson = async (person: PhotoPerson) => {
    try {
      await photosApi.updatePerson(person.id, { hidden: !person.hidden });
      await loadAll();
      onMetadataChanged();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to update visibility");
    }
  };

  const handleConfirmMerge = async () => {
    if (mergeIds.length < 2) return;
    const targetId = mergeIds[0];
    const sourceIds = mergeIds.slice(1);
    try {
      await photosApi.mergePeople(sourceIds, targetId);
      setMergeMode(false);
      setMergeIds([]);
      setNotice(`Merged ${sourceIds.length + 1} face clusters together.`);
      await loadAll();
      onMetadataChanged();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Merge failed");
    }
  };

  const handleSaveTripAlbum = async (trip: AutoTripCard) => {
    try {
      await photosApi.createAlbum({
        name: trip.title,
        description: `${trip.start_date} to ${trip.end_date}${trip.primary_location ? ` · ${trip.primary_location}` : ""}`,
        photo_ids: trip.photo_ids,
      });
      setSavedTripKeys((prev) => new Set(prev).add(trip.trip_key));
      setNotice(`Saved album "${trip.title}" (${trip.photo_ids.length} photos).`);
      onMetadataChanged();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Could not create trip album");
    }
  };

  const handleCreateTopic = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!topicName.trim()) return;
    const query: Record<string, unknown> = {};
    if (topicScene.trim()) query.scene = topicScene.trim();
    if (topicTag.trim()) query.tag = topicTag.trim();
    if (topicLocation.trim()) query.location_label = topicLocation.trim();
    if (topicPersonId) query.person_id = Number(topicPersonId);
    if (topicSearch.trim()) query.q = topicSearch.trim();
    if (topicFavOnly) query.favorites_only = true;
    try {
      await photosApi.createSmartTopic({ name: topicName.trim(), query });
      setTopicName("");
      setTopicScene("");
      setTopicTag("");
      setTopicLocation("");
      setTopicPersonId("");
      setTopicSearch("");
      setTopicFavOnly(false);
      setTopicFormOpen(false);
      await loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Could not create smart topic");
    }
  };

  const namedPeople = useMemo(
    () => (peopleData?.people || []).filter((p) => Boolean(p.name.trim())),
    [peopleData]
  );
  const unnamedClusters = useMemo(
    () => (peopleData?.people || []).filter((p) => !p.name.trim()),
    [peopleData]
  );

  const filteredPlaces = useMemo(() => {
    const all = placesData?.places || [];
    if (!activeRegion) return all;
    return all.filter(
      (p) => p.country === activeRegion || p.region === activeRegion || p.city === activeRegion
    );
  }, [placesData, activeRegion]);

  const scanPct =
    scanStatus && scanStatus.total_candidates > 0
      ? Math.min(100, Math.round((scanStatus.processed / scanStatus.total_candidates) * 100))
      : 0;

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-1 pb-6">
      {/* Explore Sub-Tab Header */}
      <div className="rounded-xl border border-slate-800 bg-[#0d1424] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Compass className="w-4 h-4 text-amber-400" />
          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950/90 p-0.5 text-xs">
            {(
              [
                { id: "people", label: "People", count: peopleData?.named_people ?? 0, icon: Users },
                {
                  id: "places",
                  label: "Places & Trips",
                  count: (placesData?.trips.length ?? 0) + (placesData?.places.length ?? 0),
                  icon: MapPin,
                },
                {
                  id: "subjects",
                  label: "Subjects",
                  count: (subjectsData?.scenes.length ?? 0) + (subjectsData?.topics.length ?? 0),
                  icon: Sparkles,
                },
              ] as const
            ).map((t) => {
              const Icon = t.icon;
              const active = subTab === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setSubTab(t.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-semibold transition ${
                    active
                      ? "bg-amber-400 text-slate-950"
                      : "text-slate-300 hover:text-white hover:bg-slate-800/70"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{t.label}</span>
                  {t.count > 0 && (
                    <span
                      className={`text-[10px] px-1.5 py-0.2 rounded-full tabular-nums ${
                        active ? "bg-slate-950/20 text-slate-950" : "bg-slate-800 text-slate-400"
                      }`}
                    >
                      {t.count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        <div className="text-[11px] text-slate-400">
          Click any card to filter Timeline · Hover <Tv className="inline w-3 h-3 text-cyan-400" /> to Cast straight to TV
        </div>
      </div>

      {notice && (
        <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-3.5 py-2 text-xs text-amber-100 flex items-center justify-between gap-2">
          <span>{notice}</span>
          <button
            type="button"
            onClick={() => setNotice(null)}
            className="text-amber-300 hover:text-white"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {loading && !peopleData && !placesData && !subjectsData ? (
        <div className="flex items-center justify-center py-20 text-slate-400 text-xs gap-2">
          <Loader2 className="w-4 h-4 animate-spin text-amber-400" /> Loading Explore collections...
        </div>
      ) : null}

      {/* PEOPLE TAB */}
      {subTab === "people" && (
        <div className="space-y-4">
          <div className="rounded-xl border border-slate-800 bg-[#0b1120] p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="space-y-0.5">
              <div className="font-bold text-slate-100 flex items-center gap-2">
                <ScanFace className="w-4 h-4 text-amber-400" />
                <span>Offline Face Clustering</span>
                {peopleData && (
                  <span className="text-[11px] font-normal text-slate-400 tabular-nums">
                    {peopleData.scanned_photos.toLocaleString()} scanned · {peopleData.total_faces.toLocaleString()} faces ·{" "}
                    {peopleData.unscanned_photos.toLocaleString()} remaining
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-400">
                100% local GPU/CPU face detection &amp; clustering. Name a cluster to search &amp; cast them effortlessly.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setMergeMode((v) => !v);
                  setMergeIds([]);
                }}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold ${
                  mergeMode
                    ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                    : "bg-slate-900 border-slate-700 text-slate-300 hover:border-slate-600"
                }`}
              >
                <GitMerge className="w-3.5 h-3.5" />
                {mergeMode ? "Cancel Merge" : "Merge Clusters"}
              </button>

              {mergeMode && mergeIds.length >= 2 && (
                <button
                  type="button"
                  onClick={() => void handleConfirmMerge()}
                  className="px-3 py-1.5 rounded-lg bg-cyan-400 text-slate-950 font-bold"
                >
                  Merge {mergeIds.length} Into Selected
                </button>
              )}

              <button
                type="button"
                onClick={() => setIncludeHidden((v) => !v)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold ${
                  includeHidden
                    ? "bg-slate-800 border-slate-600 text-slate-100"
                    : "bg-slate-900 border-slate-700 text-slate-400"
                }`}
              >
                {includeHidden ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                {includeHidden ? "Showing Hidden" : "Hidden Off"}
              </button>

              <button
                type="button"
                onClick={() => void handleStartFaceScan()}
                disabled={Boolean(scanStatus?.running) || peopleData?.engine_available === false}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold disabled:opacity-50"
              >
                {scanStatus?.running ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <ScanFace className="w-3.5 h-3.5" />
                )}
                {scanStatus?.running ? "Scanning Faces..." : "Scan Unscanned Photos"}
              </button>
            </div>
          </div>

          {scanStatus?.running && (
            <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs space-y-1.5">
              <div className="flex items-center justify-between text-amber-100">
                <span className="font-semibold">
                  {scanStatus.phase === "waiting_gpu"
                    ? "Waiting for GPU (FLUX painter active)..."
                    : scanStatus.phase === "clustering"
                    ? "Clustering face embeddings..."
                    : `Detecting faces (${scanStatus.processed} / ${scanStatus.total_candidates})`}
                </span>
                <span className="tabular-nums text-[11px]">
                  {scanStatus.faces_found} faces found
                  {scanStatus.photos_per_sec && scanStatus.photos_per_sec > 0
                    ? ` · ${scanStatus.photos_per_sec}/s`
                    : ""}
                  {` · ${scanPct}%`}
                  {scanStatus.eta_sec != null && scanStatus.eta_sec > 0
                    ? ` · ~${Math.round(scanStatus.eta_sec)}s left`
                    : ""}
                </span>
              </div>
              <div className="h-1.5 w-full rounded-full bg-slate-900 overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-amber-400 to-rose-400 transition-all duration-300"
                  style={{ width: `${Math.max(4, scanPct)}%` }}
                />
              </div>
            </div>
          )}

          {/* Named People */}
          {namedPeople.length > 0 && (
            <section className="space-y-2.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 px-1">
                People ({namedPeople.length})
              </h3>
              <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 gap-3">
                {namedPeople.map((person) => {
                  const isMergedSelected = mergeIds.includes(person.id);
                  const isEditing = editingPersonId === person.id;
                  const draft = draftNames[person.id] ?? person.name;
                  return (
                    <div
                      key={person.id}
                      className={`group rounded-xl border p-2.5 flex flex-col items-center gap-2 transition ${
                        isMergedSelected
                          ? "bg-cyan-500/15 border-cyan-400"
                          : person.hidden
                          ? "bg-slate-950/40 border-slate-800/60 opacity-60"
                          : "bg-[#0d1424] border-slate-800 hover:border-amber-500/45"
                      }`}
                    >
                      <div className="relative">
                        <button
                          type="button"
                          onClick={() => {
                            if (mergeMode) {
                              setMergeIds((prev) =>
                                prev.includes(person.id)
                                  ? prev.filter((x) => x !== person.id)
                                  : [...prev, person.id]
                              );
                            } else {
                              onOpenInTimeline({
                                person_id: person.id,
                                person_name: person.name,
                              });
                            }
                          }}
                          className="w-24 h-24 rounded-full overflow-hidden border-2 border-slate-700 group-hover:border-amber-400 bg-slate-900 flex items-center justify-center transition"
                        >
                          {person.cover_face_id && !brokenAvatars.has(person.cover_face_id) ? (
                            <img
                              src={faceThumbUrl(person.cover_face_id)}
                              alt={person.name}
                              onError={() =>
                                setBrokenAvatars((prev) => new Set(prev).add(person.cover_face_id!))
                              }
                              className="w-full h-full object-cover"
                            />
                          ) : person.cover_photo_id ? (
                            <img
                              src={photoThumbUrl(person.cover_photo_id, "sm")}
                              alt={person.name}
                              className="w-full h-full object-cover"
                            />
                          ) : (
                            <User className="w-8 h-8 text-slate-500" />
                          )}
                        </button>

                        {!mergeMode && (
                          <button
                            type="button"
                            onClick={() =>
                              onCastPreset(
                                { person_id: person.id, person_name: person.name },
                                `Person: ${person.name}`
                              )
                            }
                            title={`Cast ${person.name} to TV`}
                            className="opacity-0 group-hover:opacity-100 absolute -right-1 bottom-0 p-1.5 rounded-full bg-slate-950/90 border border-cyan-500/50 text-cyan-300 hover:bg-cyan-500 hover:text-slate-950 transition shadow-lg"
                          >
                            <Tv className="w-3 h-3" />
                          </button>
                        )}
                      </div>

                      {isEditing ? (
                        <form
                          onSubmit={(e) => {
                            e.preventDefault();
                            void handleSavePersonName(person, draft);
                          }}
                          className="w-full flex gap-1"
                        >
                          <input
                            type="text"
                            autoFocus
                            value={draft}
                            onChange={(e) =>
                              setDraftNames((prev) => ({ ...prev, [person.id]: e.target.value }))
                            }
                            className="w-full px-1.5 py-0.5 rounded bg-slate-950 border border-amber-400 text-[11px] text-slate-100 text-center focus:outline-none"
                          />
                        </form>
                      ) : (
                        <div className="w-full text-center space-y-0.5">
                          <div className="text-xs font-bold text-slate-100 truncate">
                            {person.name}
                          </div>
                          <div className="flex items-center justify-center gap-1.5 text-[10px] text-slate-400">
                            <span className="tabular-nums">{person.photo_count} photos</span>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingPersonId(person.id);
                                setDraftNames((prev) => ({ ...prev, [person.id]: person.name }));
                              }}
                              title="Rename"
                              className="opacity-0 group-hover:opacity-100 hover:text-amber-300"
                            >
                              <Pencil className="w-2.5 h-2.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleToggleHidePerson(person)}
                              title={person.hidden ? "Unhide" : "Hide"}
                              className="opacity-0 group-hover:opacity-100 hover:text-rose-300"
                            >
                              {person.hidden ? (
                                <Eye className="w-2.5 h-2.5" />
                              ) : (
                                <EyeOff className="w-2.5 h-2.5" />
                              )}
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* Unnamed Face Clusters */}
          {unnamedClusters.length > 0 && (
            <section className="space-y-2.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 px-1">
                Who Is This? ({unnamedClusters.length} clusters)
              </h3>
              <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 gap-3">
                {unnamedClusters.map((person) => {
                  const isMergedSelected = mergeIds.includes(person.id);
                  const draft = draftNames[person.id] ?? "";
                  return (
                    <div
                      key={person.id}
                      className={`group rounded-xl border p-2.5 flex flex-col items-center gap-2 transition ${
                        isMergedSelected
                          ? "bg-cyan-500/15 border-cyan-400"
                          : "bg-[#0b1120] border-slate-800/80 hover:border-slate-700"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          if (mergeMode) {
                            setMergeIds((prev) =>
                              prev.includes(person.id)
                                ? prev.filter((x) => x !== person.id)
                                : [...prev, person.id]
                            );
                          } else {
                            onOpenInTimeline({
                              person_id: person.id,
                              person_name: `Person #${person.id}`,
                            });
                          }
                        }}
                        className="w-20 h-20 rounded-full overflow-hidden border-2 border-slate-800 group-hover:border-amber-400/70 bg-slate-900 flex items-center justify-center"
                      >
                        {person.cover_face_id && !brokenAvatars.has(person.cover_face_id) ? (
                          <img
                            src={faceThumbUrl(person.cover_face_id)}
                            alt={`Face #${person.id}`}
                            onError={() =>
                              setBrokenAvatars((prev) => new Set(prev).add(person.cover_face_id!))
                            }
                            className="w-full h-full object-cover"
                          />
                        ) : person.cover_photo_id ? (
                          <img
                            src={photoThumbUrl(person.cover_photo_id, "sm")}
                            alt={`Face #${person.id}`}
                            className="w-full h-full object-cover"
                          />
                        ) : (
                          <User className="w-7 h-7 text-slate-600" />
                        )}
                      </button>

                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          void handleSavePersonName(person, draft);
                        }}
                        className="w-full"
                      >
                        <input
                          type="text"
                          value={draft}
                          onChange={(e) =>
                            setDraftNames((prev) => ({ ...prev, [person.id]: e.target.value }))
                          }
                          placeholder="Add name..."
                          className="w-full px-2 py-1 rounded-lg bg-slate-950 border border-slate-800 focus:border-amber-400 text-[11px] text-slate-100 text-center focus:outline-none"
                        />
                      </form>

                      <div className="flex items-center justify-between w-full px-1 text-[10px] text-slate-500">
                        <span className="tabular-nums">{person.photo_count} photos</span>
                        <button
                          type="button"
                          onClick={() => void handleToggleHidePerson(person)}
                          title="Ignore cluster"
                          className="hover:text-rose-300"
                        >
                          <EyeOff className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {!loading && (peopleData?.people.length ?? 0) === 0 && (
            <div className="rounded-xl border border-dashed border-slate-800 p-10 text-center text-xs text-slate-400 space-y-2">
              <ScanFace className="w-8 h-8 text-slate-600 mx-auto" />
              <div className="font-semibold text-slate-300">No face clusters indexed yet</div>
              <p>Click "Scan Unscanned Photos" above to detect and cluster people locally.</p>
            </div>
          )}
        </div>
      )}

      {/* PLACES & TRIPS TAB */}
      {subTab === "places" && (
        <div className="space-y-5">
          {/* Auto-Detected Trips */}
          <section className="space-y-2.5">
            <div className="flex items-center justify-between px-1">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                <Calendar className="w-3.5 h-3.5 text-amber-400" />
                Auto-Detected Trips &amp; Events ({placesData?.trips.length ?? 0})
              </h3>
            </div>
            {(placesData?.trips.length ?? 0) === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-800 p-6 text-center text-xs text-slate-400">
                Multi-day photo clusters (3+ geotagged photos or 5+ consecutive shots) appear here automatically.
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
                {placesData!.trips.map((trip) => {
                  const saved = savedTripKeys.has(trip.trip_key);
                  return (
                    <div
                      key={trip.trip_key}
                      className="group rounded-xl border border-slate-800 bg-[#0d1424] overflow-hidden flex flex-col hover:border-amber-500/45 transition"
                    >
                      <div className="relative h-40 bg-slate-950 overflow-hidden">
                        {trip.cover_photo_id && (
                          <img
                            src={photoThumbUrl(trip.cover_photo_id, "sm", trip.cover_thumb_version)}
                            alt={trip.title}
                            onClick={() =>
                              onOpenInTimeline({
                                date_from: trip.start_date,
                                date_to: trip.end_date,
                                location_label: trip.primary_location || undefined,
                              })
                            }
                            className="w-full h-full object-cover cursor-pointer group-hover:scale-105 transition duration-300"
                          />
                        )}
                        <div className="absolute inset-0 bg-gradient-to-t from-slate-950/90 via-transparent to-transparent pointer-events-none" />
                        <div className="absolute bottom-2 left-3 right-3 flex items-end justify-between gap-2">
                          <div className="min-w-0">
                            <div className="text-sm font-bold text-white truncate">{trip.title}</div>
                            <div className="text-[10.5px] text-slate-300 tabular-nums">
                              {trip.start_date} → {trip.end_date} ({trip.day_span}d)
                            </div>
                          </div>
                          <span className="px-2 py-0.5 rounded-full bg-slate-950/80 border border-slate-700 text-[10.5px] font-bold text-amber-300 shrink-0 tabular-nums">
                            {trip.count}
                          </span>
                        </div>
                      </div>

                      <div className="p-2.5 flex items-center justify-between gap-2 text-[11px]">
                        <span className="text-slate-400 truncate">
                          {trip.locations.join(" · ") || "Event"}
                        </span>
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            type="button"
                            disabled={saved}
                            onClick={() => void handleSaveTripAlbum(trip)}
                            className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border font-semibold ${
                              saved
                                ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                : "bg-slate-900 border-slate-700 text-slate-200 hover:border-amber-400/50"
                            }`}
                          >
                            <FolderPlus className="w-3 h-3" />
                            {saved ? "Saved" : "Album"}
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              onCastPreset(
                                {
                                  date_from: trip.start_date,
                                  date_to: trip.end_date,
                                  location_label: trip.primary_location || undefined,
                                },
                                trip.title
                              )
                            }
                            title={`Cast ${trip.title} to TV`}
                            className="p-1.5 rounded-lg bg-cyan-500/15 border border-cyan-500/35 text-cyan-300 hover:bg-cyan-500/25"
                          >
                            <Tv className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Places Cover Grid */}
          <section className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 px-1">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                <MapPin className="w-3.5 h-3.5 text-rose-400" />
                Places ({filteredPlaces.length})
              </h3>
              {(placesData?.regions.length ?? 0) > 1 && (
                <div className="flex flex-wrap gap-1">
                  <button
                    type="button"
                    onClick={() => setActiveRegion("")}
                    className={`px-2 py-0.5 rounded-full text-[10.5px] border ${
                      !activeRegion
                        ? "bg-amber-400 text-slate-950 border-amber-400 font-bold"
                        : "bg-slate-900 border-slate-700 text-slate-300"
                    }`}
                  >
                    All Regions
                  </button>
                  {placesData!.regions.slice(0, 10).map((reg) => (
                    <button
                      key={reg.label}
                      type="button"
                      onClick={() => setActiveRegion(activeRegion === reg.label ? "" : reg.label)}
                      className={`px-2 py-0.5 rounded-full text-[10.5px] border ${
                        activeRegion === reg.label
                          ? "bg-amber-400 text-slate-950 border-amber-400 font-bold"
                          : "bg-slate-900 border-slate-700 text-slate-300 hover:border-slate-600"
                      }`}
                    >
                      {reg.label} ({reg.count})
                    </button>
                  ))}
                </div>
              )}
            </div>

            {filteredPlaces.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-xs text-slate-400">
                No reverse-geocoded places yet. Import geotagged photos or run "Fix Dates / Location".
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3">
                {filteredPlaces.map((plc) => (
                  <div
                    key={plc.location_label}
                    className="group relative rounded-xl border border-slate-800 bg-[#0d1424] overflow-hidden hover:border-amber-500/45 transition"
                  >
                    <button
                      type="button"
                      onClick={() => onOpenInTimeline({ location_label: plc.location_label })}
                      className="w-full text-left block"
                    >
                      <div className="h-32 bg-slate-950 overflow-hidden relative">
                        {plc.cover_photo_id && (
                          <img
                            src={photoThumbUrl(plc.cover_photo_id, "sm", plc.cover_thumb_version)}
                            alt={plc.location_label}
                            className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
                          />
                        )}
                        <div className="absolute inset-0 bg-gradient-to-t from-slate-950/90 via-transparent to-transparent" />
                        <div className="absolute bottom-2 left-2.5 right-8">
                          <div className="text-xs font-bold text-white truncate">
                            {plc.city || plc.location_label}
                          </div>
                          {plc.region && (
                            <div className="text-[10px] text-slate-300 truncate">{plc.region}</div>
                          )}
                        </div>
                        <span className="absolute top-2 right-2 px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] font-bold text-amber-300 tabular-nums">
                          {plc.count}
                        </span>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() =>
                        onCastPreset(
                          { location_label: plc.location_label },
                          `Place: ${plc.location_label}`
                        )
                      }
                      title={`Cast ${plc.location_label} to TV`}
                      className="opacity-0 group-hover:opacity-100 absolute bottom-2 right-2 p-1.5 rounded-lg bg-slate-950/90 border border-cyan-500/45 text-cyan-300 hover:bg-cyan-500 hover:text-slate-950 transition"
                    >
                      <Tv className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* SUBJECTS TAB */}
      {subTab === "subjects" && (
        <div className="space-y-5">
          {/* Smart Topics */}
          <section className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 px-1">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-fuchsia-400" />
                Saved Smart Topics ({subjectsData?.topics.length ?? 0})
              </h3>
              <button
                type="button"
                onClick={() => setTopicFormOpen((v) => !v)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-fuchsia-500/15 border border-fuchsia-500/40 text-fuchsia-200 text-xs font-semibold hover:bg-fuchsia-500/25"
              >
                <Plus className="w-3.5 h-3.5" /> New Smart Topic
              </button>
            </div>

            {topicFormOpen && (
              <form
                onSubmit={(e) => void handleCreateTopic(e)}
                className="rounded-xl border border-fuchsia-500/35 bg-[#0d1424] p-3.5 grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-xs"
              >
                <input
                  type="text"
                  value={topicName}
                  onChange={(e) => setTopicName(e.target.value)}
                  placeholder="Topic Name (e.g. Dog in Snow)"
                  required
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 sm:col-span-2"
                />
                <input
                  type="text"
                  value={topicScene}
                  onChange={(e) => setTopicScene(e.target.value)}
                  placeholder="Scene (optional)"
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <input
                  type="text"
                  value={topicTag}
                  onChange={(e) => setTopicTag(e.target.value)}
                  placeholder="Tag (optional)"
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <select
                  value={topicPersonId}
                  onChange={(e) => setTopicPersonId(e.target.value)}
                  className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  <option value="">Any Person</option>
                  {(facets?.people || []).map((p) => (
                    <option key={p.value} value={p.value}>
                      {p.label} ({p.count})
                    </option>
                  ))}
                </select>
                <select
                  value={topicLocation}
                  onChange={(e) => setTopicLocation(e.target.value)}
                  className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  <option value="">Any Place</option>
                  {(facets?.locations || [])
                    .filter((l) => l.value !== "__unknown__")
                    .map((l) => (
                      <option key={l.value} value={l.value}>
                        {l.label} ({l.count})
                      </option>
                    ))}
                </select>
                <input
                  type="text"
                  value={topicSearch}
                  onChange={(e) => setTopicSearch(e.target.value)}
                  placeholder="Keyword search (optional)"
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 sm:col-span-2"
                />
                <label className="inline-flex items-center gap-2 text-slate-300 px-1">
                  <input
                    type="checkbox"
                    checked={topicFavOnly}
                    onChange={(e) => setTopicFavOnly(e.target.checked)}
                    className="accent-amber-400"
                  />
                  Favorites only
                </label>
                <div className="flex gap-1.5 justify-end sm:col-span-3">
                  <button
                    type="button"
                    onClick={() => setTopicFormOpen(false)}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="px-3 py-1.5 rounded-lg bg-fuchsia-400 text-slate-950 font-bold"
                  >
                    Save Topic
                  </button>
                </div>
              </form>
            )}

            {(subjectsData?.topics.length ?? 0) > 0 && (
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3">
                {subjectsData!.topics.map((tp: SmartTopic) => (
                  <div
                    key={tp.id}
                    className="group relative rounded-xl border border-fuchsia-500/30 bg-[#0d1424] overflow-hidden hover:border-fuchsia-400 transition"
                  >
                    <button
                      type="button"
                      onClick={() => onOpenInTimeline(tp.query)}
                      className="w-full text-left block"
                    >
                      <div className="h-28 bg-slate-950 relative overflow-hidden">
                        {tp.cover_photo_id && (
                          <img
                            src={photoThumbUrl(tp.cover_photo_id, "sm", tp.cover_thumb_version)}
                            alt={tp.name}
                            className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
                          />
                        )}
                        <div className="absolute inset-0 bg-gradient-to-t from-slate-950/90 via-transparent to-transparent" />
                        <div className="absolute bottom-2 left-2.5 right-12">
                          <div className="text-xs font-bold text-white truncate">{tp.name}</div>
                        </div>
                        <span className="absolute top-2 right-2 px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] font-bold text-fuchsia-300 tabular-nums">
                          {tp.count}
                        </span>
                      </div>
                    </button>
                    <div className="opacity-0 group-hover:opacity-100 absolute bottom-2 right-2 flex gap-1 transition">
                      <button
                        type="button"
                        onClick={() => onCastPreset(tp.query, `Topic: ${tp.name}`)}
                        title={`Cast ${tp.name} to TV`}
                        className="p-1 rounded-lg bg-slate-950/90 border border-cyan-500/45 text-cyan-300"
                      >
                        <Tv className="w-3 h-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void photosApi.deleteSmartTopic(tp.id).then(() => loadAll())
                        }
                        title="Delete Smart Topic"
                        className="p-1 rounded-lg bg-slate-950/90 border border-rose-500/45 text-rose-300"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* AI Scenes */}
          <section className="space-y-2.5">
            <div className="flex items-center justify-between px-1">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Scenes &amp; Categories ({subjectsData?.scenes.length ?? 0})
              </h3>
              {subjectsData && subjectsData.unanalyzed_count > 0 && (
                <span className="text-[11px] text-slate-400 tabular-nums">
                  {subjectsData.analyzed_count.toLocaleString()} / {subjectsData.total_photos.toLocaleString()} AI-analyzed
                </span>
              )}
            </div>

            {(subjectsData?.scenes.length ?? 0) === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-800 p-8 text-center text-xs text-slate-400">
                Run AI Lab Vision Tagging or enable Darkroom Local Vision to populate scenes automatically.
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3">
                {subjectsData!.scenes.map((sc) => (
                  <div
                    key={sc.scene}
                    className="group relative rounded-xl border border-slate-800 bg-[#0d1424] overflow-hidden hover:border-amber-500/45 transition"
                  >
                    <button
                      type="button"
                      onClick={() => onOpenInTimeline({ scene: sc.scene })}
                      className="w-full text-left block"
                    >
                      <div className="h-32 bg-slate-950 relative overflow-hidden">
                        {sc.cover_photo_id && (
                          <img
                            src={photoThumbUrl(sc.cover_photo_id, "sm", sc.cover_thumb_version)}
                            alt={sc.label}
                            className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
                          />
                        )}
                        <div className="absolute inset-0 bg-gradient-to-t from-slate-950/90 via-transparent to-transparent" />
                        <div className="absolute bottom-2 left-2.5 right-8">
                          <div className="text-xs font-bold text-white truncate">{sc.label}</div>
                        </div>
                        <span className="absolute top-2 right-2 px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] font-bold text-amber-300 tabular-nums">
                          {sc.count}
                        </span>
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={() => onCastPreset({ scene: sc.scene }, `Scene: ${sc.label}`)}
                      title={`Cast ${sc.label} to TV`}
                      className="opacity-0 group-hover:opacity-100 absolute bottom-2 right-2 p-1.5 rounded-lg bg-slate-950/90 border border-cyan-500/45 text-cyan-300 hover:bg-cyan-500 hover:text-slate-950 transition"
                    >
                      <Tv className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Top Tags */}
          {(subjectsData?.tags.length ?? 0) > 0 && (
            <section className="space-y-2.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5 px-1">
                <Tag className="w-3.5 h-3.5 text-rose-400" />
                Top Subject Tags ({subjectsData!.tags.length})
              </h3>
              <div className="flex flex-wrap gap-2">
                {subjectsData!.tags.map((tg) => (
                  <div
                    key={tg.tag}
                    className="group inline-flex items-center rounded-full border border-slate-700 bg-[#0d1424] hover:border-amber-400/50 overflow-hidden text-xs"
                  >
                    <button
                      type="button"
                      onClick={() => onOpenInTimeline({ tag: tg.tag })}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-slate-200 hover:text-white"
                    >
                      <span className="text-rose-400">#</span>
                      <span className="font-medium">{tg.label}</span>
                      <span className="text-[10px] text-slate-400 tabular-nums">{tg.count}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onCastPreset({ tag: tg.tag }, `Tag: #${tg.label}`)}
                      title={`Cast #${tg.label} to TV`}
                      className="pr-2.5 pl-1 py-1.5 text-cyan-400 opacity-60 group-hover:opacity-100 hover:text-cyan-200"
                    >
                      <Tv className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
};
