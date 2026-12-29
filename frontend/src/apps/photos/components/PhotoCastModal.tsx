import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  KeyRound,
  Loader2,
  Plus,
  QrCode,
  Radio,
  RefreshCw,
  Shuffle,
  Trash2,
  Tv,
  X,
} from "lucide-react";
import { SafeSvg } from "../../../core/components/SafeSvg";
import { photosApi } from "../api";
import type {
  CastFilterPreset,
  DarkroomTvDevice,
  DiscoveredTvDevice,
  PhotoAlbum,
  PhotoFacetsResponse,
  PhotoPerson,
  TvCastSessionState,
} from "../types";

interface Props {
  albums: PhotoAlbum[];
  initialPhotoIds?: number[];
  initialSourceLabel?: string;
  initialSource?: string;
  initialFilter?: CastFilterPreset | null;
  onCastStarted: (session: TvCastSessionState) => void;
  onClose: () => void;
}

const DEVICE_BADGE: Record<string, { label: string; cls: string }> = {
  appletv: {
    label: "Apple TV · AirPlay",
    cls: "bg-slate-800 border-slate-600 text-slate-100",
  },
  googletv: {
    label: "Google TV · Cast",
    cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
  },
  chromecast: {
    label: "Chromecast",
    cls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-300",
  },
  androidtv: {
    label: "Android TV · Cast",
    cls: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
  },
  firetv: {
    label: "Fire TV · ADB",
    cls: "bg-amber-500/15 border-amber-500/35 text-amber-300",
  },
};

export const PhotoCastModal: React.FC<Props> = ({
  albums,
  initialPhotoIds = [],
  initialSourceLabel,
  initialSource,
  initialFilter = null,
  onCastStarted,
  onClose,
}) => {
  const hasInitialFilter = Boolean(
    initialFilter &&
      (initialFilter.person_id != null ||
        initialFilter.location_label ||
        initialFilter.scene ||
        initialFilter.tag ||
        initialFilter.date_from ||
        initialFilter.date_to ||
        initialFilter.favorites_only)
  );
  const [devices, setDevices] = useState<DarkroomTvDevice[]>([]);
  const [discovered, setDiscovered] = useState<DiscoveredTvDevice[]>([]);
  const [facets, setFacets] = useState<PhotoFacetsResponse | null>(null);
  const [peopleList, setPeopleList] = useState<PhotoPerson[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<number | "browser" | null>(null);
  const [source, setSource] = useState<string>(
    () =>
      initialSource ||
      (initialPhotoIds.length > 0 ? "selected" : hasInitialFilter ? "filter" : "favorites")
  );
  const [filterPersonId, setFilterPersonId] = useState<string>(() =>
    initialFilter?.person_id != null ? String(initialFilter.person_id) : ""
  );
  const [filterLocation, setFilterLocation] = useState<string>(
    () => initialFilter?.location_label || ""
  );
  const [filterScene, setFilterScene] = useState<string>(() => initialFilter?.scene || "");
  const [filterTag, setFilterTag] = useState<string>(() => initialFilter?.tag || "");
  const [filterDateFrom, setFilterDateFrom] = useState<string>(
    () => initialFilter?.date_from || ""
  );
  const [filterDateTo, setFilterDateTo] = useState<string>(() => initialFilter?.date_to || "");
  const [filterFavoritesOnly, setFilterFavoritesOnly] = useState<boolean>(
    () => Boolean(initialFilter?.favorites_only)
  );
  const [intervalSec, setIntervalSec] = useState<number>(12);
  const [shuffle, setShuffle] = useState<boolean>(false);

  const [scanning, setScanning] = useState(false);
  const [casting, setCasting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [qrResult, setQrResult] = useState<TvCastSessionState | null>(null);

  // Apple TV PIN pairing
  const [pairingDeviceId, setPairingDeviceId] = useState<number | null>(null);
  const [pairPin, setPairPin] = useState("");
  const [pairNote, setPairNote] = useState<string | null>(null);
  const [pairBusy, setPairBusy] = useState(false);

  // Manual device add
  const [manualOpen, setManualOpen] = useState(false);
  const [manName, setManName] = useState("");
  const [manHost, setManHost] = useState("");
  const [manType, setManType] = useState<"appletv" | "googletv" | "firetv">("appletv");

  const loadDevices = async () => {
    try {
      const res = await photosApi.getTvDevices();
      setDevices(res.devices);
      if (selectedDeviceId === null) {
        const def = res.devices.find((d) => d.is_default) || res.devices[0];
        setSelectedDeviceId(def ? def.id : "browser");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load TV devices");
    }
  };

  useEffect(() => {
    void loadDevices();
    photosApi.getFacets().then(setFacets).catch(() => {});
    photosApi
      .listPeople(false)
      .then((res) => setPeopleList((res.people || []).filter((p) => Boolean(p.name.trim()))))
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const handleDiscover = async () => {
    setScanning(true);
    setError(null);
    try {
      const res = await photosApi.discoverTvDevices(3.5);
      setDiscovered(res.devices);
      if (res.devices.length === 0) {
        setError("No Google TV or Apple TV devices responded on mDNS. You can add an IP manually below.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "LAN discovery failed");
    } finally {
      setScanning(false);
    }
  };

  const handleAddDiscovered = async (dev: DiscoveredTvDevice) => {
    setError(null);
    try {
      const created = await photosApi.addTvDevice({
        name: dev.name,
        host: dev.host,
        port: dev.port,
        device_type: dev.device_type,
        is_default: true,
      });
      await loadDevices();
      setSelectedDeviceId(created.id);
      setDiscovered((prev) =>
        prev.map((d) =>
          d.host === dev.host && d.device_type === dev.device_type
            ? { ...d, already_saved: true, saved_device_id: created.id }
            : d
        )
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save TV device");
    }
  };

  const handleAddManual = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manName.trim() || !manHost.trim()) return;
    setError(null);
    try {
      const created = await photosApi.addTvDevice({
        name: manName.trim(),
        host: manHost.trim(),
        device_type: manType,
        is_default: true,
      });
      setManName("");
      setManHost("");
      setManualOpen(false);
      await loadDevices();
      setSelectedDeviceId(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add device");
    }
  };

  const handleStartPair = async (deviceId: number) => {
    setPairBusy(true);
    setError(null);
    setPairNote(null);
    try {
      const res = await photosApi.startAppleTvPair(deviceId);
      setPairingDeviceId(deviceId);
      setPairPin("");
      setPairNote(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start Apple TV pairing");
    } finally {
      setPairBusy(false);
    }
  };

  const handleFinishPair = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pairingDeviceId == null || !pairPin.trim()) return;
    setPairBusy(true);
    setError(null);
    try {
      const res = await photosApi.finishAppleTvPair(pairingDeviceId, pairPin.trim());
      setPairNote(res.message);
      setPairingDeviceId(null);
      setPairPin("");
      await loadDevices();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pairing PIN verification failed");
    } finally {
      setPairBusy(false);
    }
  };

  const handleCast = async () => {
    setCasting(true);
    setError(null);
    try {
      const port = Number(window.location.port) || (window.location.protocol === "https:" ? 443 : 80);
      const useIds = source === "selected" ? initialPhotoIds : [];
      const res = await photosApi.startTvCast({
        device_id: typeof selectedDeviceId === "number" ? selectedDeviceId : null,
        source: source === "selected" ? "recent" : source,
        photo_ids: useIds,
        person_id: source === "filter" && filterPersonId ? Number(filterPersonId) : undefined,
        location_label: source === "filter" && filterLocation ? filterLocation : undefined,
        scene: source === "filter" && filterScene ? filterScene : undefined,
        tag: source === "filter" && filterTag.trim() ? filterTag.trim() : undefined,
        date_from: source === "filter" && filterDateFrom ? filterDateFrom : undefined,
        date_to: source === "filter" && filterDateTo ? filterDateTo : undefined,
        favorites_only: source === "filter" ? filterFavoritesOnly : false,
        interval_sec: intervalSec,
        shuffle,
        port,
      });
      onCastStarted(res);
      if (selectedDeviceId === "browser") {
        setQrResult(res);
      } else {
        onClose();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start TV cast");
    } finally {
      setCasting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-xl rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Tv className="w-4 h-4 text-amber-400" />
            <div>
              <h2 className="text-sm font-bold text-slate-100">Cast Darkroom to TV</h2>
              <p className="text-[11px] text-slate-400">
                Apple TV (AirPlay), Google TV Streamer, Fire TV, or Phone AirPlay QR
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-4 text-xs">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-rose-300">
              {error}
            </div>
          )}

          {pairNote && (
            <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/35 text-emerald-200 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
              <span>{pairNote}</span>
            </div>
          )}

          {/* Target Device Selector */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
                1. Choose Display
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void handleDiscover()}
                  disabled={scanning}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] font-semibold text-cyan-300 disabled:opacity-50"
                >
                  {scanning ? (
                    <Loader2 className="w-3 h-3 animate-spin" />
                  ) : (
                    <Radio className="w-3 h-3" />
                  )}
                  {scanning ? "Scanning Wi-Fi..." : "Scan Wi-Fi TVs"}
                </button>
                <button
                  type="button"
                  onClick={() => setManualOpen((v) => !v)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] font-semibold text-slate-300"
                >
                  <Plus className="w-3 h-3" /> Add IP
                </button>
              </div>
            </div>

            <div className="space-y-1.5">
              {devices.map((dev) => {
                const badge = DEVICE_BADGE[dev.device_type] || {
                  label: dev.device_type,
                  cls: "bg-slate-800 border-slate-700 text-slate-300",
                };
                const selected = selectedDeviceId === dev.id;
                return (
                  <div
                    key={dev.id}
                    className={`rounded-xl border px-3 py-2.5 flex flex-wrap items-center justify-between gap-2 transition ${
                      selected
                        ? "bg-amber-500/10 border-amber-500/50"
                        : "bg-slate-950/60 border-slate-800 hover:border-slate-700"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedDeviceId(dev.id)}
                      className="flex-1 min-w-0 text-left flex items-center gap-2.5"
                    >
                      <Tv className={`w-4 h-4 shrink-0 ${selected ? "text-amber-300" : "text-slate-400"}`} />
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold text-slate-100 truncate">{dev.name}</span>
                          <span className={`px-1.5 py-0.5 rounded border text-[10px] font-medium ${badge.cls}`}>
                            {badge.label}
                          </span>
                        </div>
                        <div className="text-[10.5px] font-mono text-slate-500">
                          {dev.host}:{dev.port}
                        </div>
                      </div>
                    </button>

                    <div className="flex items-center gap-1.5 shrink-0">
                      {dev.device_type === "appletv" && (
                        <button
                          type="button"
                          disabled={pairBusy}
                          onClick={() => void handleStartPair(dev.id)}
                          className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-[10.5px] font-semibold ${
                            dev.paired
                              ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-300"
                              : "bg-amber-500/15 border-amber-500/40 text-amber-200 hover:bg-amber-500/25"
                          }`}
                        >
                          <KeyRound className="w-3 h-3" />
                          {dev.paired ? "Re-pair PIN" : "Pair PIN"}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          void photosApi.deleteTvDevice(dev.id).then(() => {
                            if (selectedDeviceId === dev.id) setSelectedDeviceId("browser");
                            return loadDevices();
                          })
                        }
                        title="Remove saved TV"
                        className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-slate-800"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}

              {/* Apple TV PIN Input Prompt */}
              {pairingDeviceId !== null && (
                <form
                  onSubmit={(e) => void handleFinishPair(e)}
                  className="rounded-xl border border-amber-500/45 bg-amber-500/10 p-3 flex flex-wrap items-center gap-2"
                >
                  <span className="text-[11px] font-semibold text-amber-200">
                    Enter 4-digit TV PIN:
                  </span>
                  <input
                    type="text"
                    value={pairPin}
                    onChange={(e) => setPairPin(e.target.value)}
                    placeholder="1234"
                    maxLength={8}
                    autoFocus
                    className="w-24 px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-mono text-center focus:outline-none focus:border-amber-400"
                  />
                  <button
                    type="submit"
                    disabled={pairBusy || !pairPin.trim()}
                    className="px-3 py-1 rounded-lg bg-amber-400 text-slate-950 font-bold disabled:opacity-50"
                  >
                    Verify PIN
                  </button>
                  <button
                    type="button"
                    onClick={() => setPairingDeviceId(null)}
                    className="px-2 py-1 text-slate-400 hover:text-slate-200"
                  >
                    Cancel
                  </button>
                </form>
              )}

              {/* Discovered LAN TVs */}
              {discovered.length > 0 && (
                <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/5 p-3 space-y-2">
                  <div className="flex items-center justify-between text-[11px] font-semibold text-cyan-300">
                    <span>Discovered on Local Wi-Fi ({discovered.length})</span>
                    <button
                      type="button"
                      onClick={() => void handleDiscover()}
                      className="text-slate-400 hover:text-slate-200"
                    >
                      <RefreshCw className="w-3 h-3" />
                    </button>
                  </div>
                  <div className="space-y-1.5">
                    {discovered.map((d) => {
                      const badge = DEVICE_BADGE[d.device_type] || {
                        label: d.device_type,
                        cls: "bg-slate-800 border-slate-700 text-slate-300",
                      };
                      return (
                        <div
                          key={`${d.host}-${d.device_type}`}
                          className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-slate-950/70 border border-slate-800"
                        >
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="font-semibold text-slate-100 truncate">{d.name}</span>
                              <span className={`px-1.5 py-0.5 rounded border text-[9.5px] ${badge.cls}`}>
                                {badge.label}
                              </span>
                            </div>
                            <div className="text-[10px] font-mono text-slate-500">
                              {d.host}:{d.port} {d.model ? `· ${d.model}` : ""}
                            </div>
                          </div>
                          {d.already_saved ? (
                            <span className="text-[10.5px] text-emerald-400 font-semibold shrink-0">
                              Saved
                            </span>
                          ) : (
                            <button
                              type="button"
                              onClick={() => void handleAddDiscovered(d)}
                              className="px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 text-[11px] font-semibold shrink-0"
                            >
                              + Save TV
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Manual Add Form */}
              {manualOpen && (
                <form
                  onSubmit={(e) => void handleAddManual(e)}
                  className="rounded-xl border border-slate-700 bg-slate-950/80 p-3 grid grid-cols-1 sm:grid-cols-4 gap-2"
                >
                  <select
                    value={manType}
                    onChange={(e) => setManType(e.target.value as "appletv" | "googletv" | "firetv")}
                    className="px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  >
                    <option value="appletv">Apple TV (AirPlay)</option>
                    <option value="googletv">Google TV Streamer</option>
                    <option value="firetv">Fire TV (ADB)</option>
                  </select>
                  <input
                    type="text"
                    value={manName}
                    onChange={(e) => setManName(e.target.value)}
                    placeholder="Living Room TV"
                    required
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                  />
                  <input
                    type="text"
                    value={manHost}
                    onChange={(e) => setManHost(e.target.value)}
                    placeholder="192.168.1.50"
                    required
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 font-mono"
                  />
                  <button
                    type="submit"
                    className="px-3 py-1.5 rounded-lg bg-amber-400 text-slate-950 font-bold"
                  >
                    Save
                  </button>
                </form>
              )}

              {/* Browser / AirPlay QR Mirror Option */}
              <button
                type="button"
                onClick={() => setSelectedDeviceId("browser")}
                className={`w-full rounded-xl border px-3 py-2.5 flex items-center gap-2.5 text-left transition ${
                  selectedDeviceId === "browser"
                    ? "bg-amber-500/10 border-amber-500/50"
                    : "bg-slate-950/60 border-slate-800 hover:border-slate-700"
                }`}
              >
                <QrCode
                  className={`w-4 h-4 shrink-0 ${
                    selectedDeviceId === "browser" ? "text-amber-300" : "text-slate-400"
                  }`}
                />
                <div>
                  <div className="font-semibold text-slate-100">
                    TV Web Frame / iPhone AirPlay QR
                  </div>
                  <div className="text-[10.5px] text-slate-400">
                    Generates a synced LAN TV URL + QR code you can mirror or open in any TV browser
                  </div>
                </div>
              </button>
            </div>
          </div>

          {/* Content & Timing */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-slate-800">
            <label className="space-y-1 sm:col-span-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-300 block">
                2. What to Display
              </span>
              <select
                value={source}
                onChange={(e) => setSource(e.target.value)}
                className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-400"
              >
                {initialPhotoIds.length > 0 && (
                  <option value="selected">
                    {initialSourceLabel || `Selected (${initialPhotoIds.length})`}
                  </option>
                )}
                <option value="filter">
                  {hasInitialFilter && initialSourceLabel
                    ? `Smart Mix: ${initialSourceLabel}`
                    : "Smart Mix (Person / Place / Subject)"}
                </option>
                <option value="favorites">Favorites</option>
                <option value="on_this_day">On This Day</option>
                <option value="recent">Most Recent Photos</option>
                {albums.map((a) => (
                  <option key={a.id} value={`album:${a.id}`}>
                    Album: {a.name} ({a.item_count})
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-300 block">
                Slide Timer
              </span>
              <select
                value={intervalSec}
                onChange={(e) => setIntervalSec(Number(e.target.value))}
                className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-amber-400"
              >
                <option value={0}>Manual Step</option>
                <option value={5}>Every 5s</option>
                <option value={12}>Every 12s</option>
                <option value={30}>Every 30s</option>
                <option value={60}>Every 60s</option>
              </select>
            </label>
          </div>

          {/* Mixable Categorization Filters when source === "filter" */}
          {source === "filter" && (
            <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/5 p-3 space-y-2.5">
              <div className="text-[10.5px] font-bold uppercase tracking-wider text-cyan-200">
                Mix Filters (Combine Any)
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <select
                  value={filterPersonId}
                  onChange={(e) => setFilterPersonId(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  <option value="">Any Person</option>
                  {peopleList.map((p) => (
                    <option key={p.id} value={String(p.id)}>
                      {p.name} ({p.photo_count})
                    </option>
                  ))}
                  {peopleList.length === 0 &&
                    (facets?.people || []).map((p) => (
                      <option key={p.value} value={p.value}>
                        {p.label} ({p.count})
                      </option>
                    ))}
                </select>

                <select
                  value={filterLocation}
                  onChange={(e) => setFilterLocation(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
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

                <select
                  value={filterScene}
                  onChange={(e) => setFilterScene(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  <option value="">Any Subject / Scene</option>
                  {(facets?.scenes || []).map((s) => (
                    <option key={s.value} value={s.value}>
                      {s.label} ({s.count})
                    </option>
                  ))}
                </select>

                <input
                  type="text"
                  value={filterTag}
                  onChange={(e) => setFilterTag(e.target.value)}
                  placeholder="Optional #tag (e.g. sunset)"
                  className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={filterFavoritesOnly}
                    onChange={(e) => setFilterFavoritesOnly(e.target.checked)}
                    className="rounded border-slate-600 bg-slate-900 accent-amber-400"
                  />
                  Favorites only
                </label>

                {(filterDateFrom || filterDateTo) && (
                  <button
                    type="button"
                    onClick={() => {
                      setFilterDateFrom("");
                      setFilterDateTo("");
                    }}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10.5px] text-amber-200"
                  >
                    <span>
                      Dates: {filterDateFrom || "..."} → {filterDateTo || "..."}
                    </span>
                    <X className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>
          )}

          <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={shuffle}
              onChange={(e) => setShuffle(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900 accent-amber-400"
            />
            <Shuffle className="w-3.5 h-3.5 text-slate-400" />
            Shuffle slideshow order
          </label>

          {/* QR Result when casting in Browser / AirPlay QR mode */}
          {qrResult && (
            <div className="rounded-xl border border-amber-500/40 bg-slate-950 p-4 flex flex-col sm:flex-row items-center gap-4">
              {qrResult.qr_svg && (
                <SafeSvg
                  svg={qrResult.qr_svg}
                  className="w-28 h-28 rounded-lg overflow-hidden shrink-0 bg-slate-900 p-1"
                />
              )}
              <div className="space-y-1.5 min-w-0 flex-1">
                <div className="font-bold text-amber-300">TV Gallery Ready ({qrResult.total_items} items)</div>
                <div className="text-[11px] text-slate-400">
                  Scan on iPhone/iPad &amp; AirPlay to Apple TV, or open on any TV browser:
                </div>
                <code className="block px-2.5 py-1.5 rounded bg-slate-900 border border-slate-800 text-[11px] text-cyan-300 truncate">
                  {qrResult.tv_url}
                </code>
                <div className="flex items-center gap-2 pt-1">
                  <a
                    href={qrResult.tv_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="px-2.5 py-1 rounded-lg bg-cyan-500/20 border border-cyan-500/40 text-cyan-200 text-[11px] font-semibold"
                  >
                    Open Full-Screen Preview
                  </a>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-5 py-3.5 border-t border-slate-800 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-300"
          >
            {qrResult ? "Done" : "Cancel"}
          </button>
          <button
            type="button"
            disabled={casting}
            onClick={() => void handleCast()}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-gradient-to-r from-rose-400 to-amber-400 text-slate-950 text-xs font-bold hover:brightness-110 disabled:opacity-50"
          >
            {casting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Tv className="w-3.5 h-3.5" />}
            {casting ? "Casting..." : "Cast Now"}
          </button>
        </div>
      </div>
    </div>
  );
};
