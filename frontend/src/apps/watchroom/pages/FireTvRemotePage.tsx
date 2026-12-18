import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FastForward,
  Home,
  Keyboard,
  KeyRound,
  Menu,
  Pause,
  Play,
  Plus,
  Power,
  Rewind,
  Send,
  Square,
  Trash2,
  Tv,
  Undo2,
  Volume2,
  VolumeX,
  Wifi,
} from "lucide-react";
import { serviceBadgeCls, watchroomApi } from "../api";
import type { SubscriptionItem, TvDeviceItem } from "../types";

interface Props {
  subscriptions: SubscriptionItem[];
  devices: TvDeviceItem[];
  activeTv: TvDeviceItem | null;
  onSelectTv: (deviceId: number) => void;
  onDevicesChanged: () => void;
}

export const FireTvRemotePage: React.FC<Props> = ({
  subscriptions,
  devices,
  activeTv,
  onSelectTv,
  onDevicesChanged,
}) => {
  const [deviceType, setDeviceType] = useState<"firetv" | "googletv">("googletv");
  const [name, setName] = useState("Google TV Streamer");
  const [host, setHost] = useState("");
  const [port, setPort] = useState("6466");
  const [formErr, setFormErr] = useState<string | null>(null);
  const [showSetup, setShowSetup] = useState(devices.length === 0);

  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [statusErr, setStatusErr] = useState<string | null>(null);
  const [currentApp, setCurrentApp] = useState<string | null>(null);
  const [setupBusy, setSetupBusy] = useState(false);
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [keyboardEnabled, setKeyboardEnabled] = useState(false);

  const [searchText, setSearchText] = useState("");
  const [pairingDeviceId, setPairingDeviceId] = useState<number | null>(null);
  const [pinCode, setPinCode] = useState("");

  const keyFlashTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (devices.length === 0) {
      setShowSetup(true);
    }
  }, [devices.length]);

  useEffect(() => {
    setCurrentApp(null);
  }, [activeTv?.id]);

  useEffect(() => {
    return () => {
      if (keyFlashTimerRef.current !== null) {
        window.clearTimeout(keyFlashTimerRef.current);
      }
    };
  }, []);

  const flashKey = useCallback((key: string) => {
    setActiveKey(key);
    if (keyFlashTimerRef.current !== null) {
      window.clearTimeout(keyFlashTimerRef.current);
    }
    keyFlashTimerRef.current = window.setTimeout(() => {
      setActiveKey((prev) => (prev === key ? null : prev));
    }, 200);
  }, []);

  const handleDeviceTypeChange = (nextType: "firetv" | "googletv") => {
    setDeviceType(nextType);
    if (nextType === "googletv") {
      if (!name || name === "Living Room Fire TV") setName("Google TV Streamer");
      setPort("6466");
    } else {
      if (!name || name === "Google TV Streamer") setName("Living Room Fire TV");
      setPort("5555");
    }
  };

  const handleAddDevice = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormErr(null);
    try {
      const created = await watchroomApi.addTvDevice({
        name,
        host,
        port: parseInt(port, 10) || (deviceType === "googletv" ? 6466 : 5555),
        device_type: deviceType,
        is_default: true,
      });
      setHost("");
      setShowSetup(false);
      onDevicesChanged();
      onSelectTv(created.id);
      setStatusMsg(`Saved ${created.name} (${created.host})`);
      setStatusErr(null);
    } catch (e2) {
      setFormErr(e2 instanceof Error ? e2.message : "Could not add TV device");
    }
  };

  const handleDeleteDevice = async (id: number) => {
    if (pairingDeviceId === id) {
      setPairingDeviceId(null);
      setPinCode("");
    }
    await watchroomApi.deleteTvDevice(id);
    onDevicesChanged();
  };

  const runSetupAction = async (
    fn: () => Promise<{ message: string; current_app?: string | null }>
  ) => {
    if (!activeTv) {
      setStatusErr("Select or add a Fire TV or Google TV Streamer device first.");
      return;
    }
    setSetupBusy(true);
    setStatusErr(null);
    try {
      const res = await fn();
      if (res.current_app !== undefined) {
        setCurrentApp(res.current_app ?? null);
      }
      setStatusMsg(res.message);
    } catch (e) {
      setStatusErr(e instanceof Error ? e.message : "TV command failed");
    } finally {
      setSetupBusy(false);
    }
  };

  const sendKey = useCallback(
    async (key: string) => {
      if (!activeTv) {
        setStatusErr("Select or add a Fire TV or Google TV Streamer device first.");
        return;
      }
      flashKey(key);
      setStatusErr(null);
      try {
        const res = await watchroomApi.sendTvKey(activeTv.id, key);
        if (res.current_app !== undefined) {
          setCurrentApp(res.current_app ?? null);
        }
        setStatusMsg(res.message);
      } catch (e) {
        setStatusErr(e instanceof Error ? e.message : "TV command failed");
      }
    },
    [activeTv, flashKey]
  );

  useEffect(() => {
    if (!keyboardEnabled || !activeTv) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target?.isContentEditable) {
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      let mapped: string | null = null;
      if (e.key === "ArrowUp") mapped = "up";
      else if (e.key === "ArrowDown") mapped = "down";
      else if (e.key === "ArrowLeft") mapped = "left";
      else if (e.key === "ArrowRight") mapped = "right";
      else if (e.key === "Enter") mapped = "select";
      else if (e.key === "Escape" || e.key === "Backspace") mapped = "back";
      else if (e.key === " ") mapped = "play_pause";
      else if (e.key === "m" || e.key === "M") mapped = "mute";

      if (mapped) {
        e.preventDefault();
        void sendKey(mapped);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [keyboardEnabled, activeTv, sendKey]);

  const handleStartPairing = async (dev: TvDeviceItem) => {
    onSelectTv(dev.id);
    setSetupBusy(true);
    setStatusErr(null);
    try {
      const res = await watchroomApi.startTvPairing(dev.id);
      setPairingDeviceId(dev.id);
      setPinCode("");
      setStatusMsg(res.message);
    } catch (e) {
      setStatusErr(e instanceof Error ? e.message : "Could not start Google TV PIN pairing");
    } finally {
      setSetupBusy(false);
    }
  };

  const handleFinishPairing = async (e: React.FormEvent, deviceId: number) => {
    e.preventDefault();
    setSetupBusy(true);
    setStatusErr(null);
    try {
      const res = await watchroomApi.finishTvPairing(deviceId, pinCode);
      setPairingDeviceId(null);
      setPinCode("");
      if (res.current_app !== undefined) {
        setCurrentApp(res.current_app ?? null);
      }
      setStatusMsg(res.message);
      onDevicesChanged();
    } catch (err) {
      setStatusErr(err instanceof Error ? err.message : "Google TV pairing failed");
    } finally {
      setSetupBusy(false);
    }
  };

  const handleSendText = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = searchText.trim();
    if (!cleaned) return;
    await runSetupAction(() => watchroomApi.sendTvText(activeTv!.id, cleaned));
    setSearchText("");
  };

  const isGoogleTvActive = activeTv?.device_type === "googletv";
  const pairingDevice = devices.find((d) => d.id === pairingDeviceId) ?? null;

  const keyHighlightCls = (key: string, base: string) =>
    activeKey === key
      ? "bg-cyan-500/30 border-cyan-400 text-cyan-100 scale-[0.97]"
      : base;

  return (
    <div className="space-y-4">
      {/* Top Living-Room Device Switcher Bar */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-300 mr-1">
              <Tv className="w-4 h-4 text-cyan-400" />
              <span>TVs ({devices.length})</span>
            </div>

            {devices.length === 0 ? (
              <span className="text-xs text-slate-500">
                No TVs saved yet — add your Google TV Streamer or Fire TV below.
              </span>
            ) : (
              devices.map((d) => {
                const selected = activeTv?.id === d.id;
                const isGtv = d.device_type === "googletv";
                return (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => onSelectTv(d.id)}
                    className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs transition ${
                      selected
                        ? "bg-cyan-500/15 border-cyan-400/60 text-slate-100 shadow-sm"
                        : "bg-slate-900/70 border-slate-800 text-slate-300 hover:border-slate-700"
                    }`}
                  >
                    <span className="font-semibold">{d.name}</span>
                    <span
                      className={`px-1.5 py-0.5 rounded text-[9px] font-bold uppercase border ${
                        isGtv
                          ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                          : "bg-amber-500/15 border-amber-500/40 text-amber-200"
                      }`}
                    >
                      {isGtv ? "Google TV" : "Fire TV"}
                    </span>
                    <span className="text-[10px] text-slate-400 font-mono hidden sm:inline">
                      {d.host}:{d.port}
                    </span>
                  </button>
                );
              })
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {activeTv && (
              <>
                {isGoogleTvActive && (
                  <button
                    type="button"
                    disabled={setupBusy}
                    onClick={() => void handleStartPairing(activeTv)}
                    title="Show 6-character pairing PIN on Google TV screen"
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 border border-violet-500/45 text-violet-200 font-medium disabled:opacity-50"
                  >
                    <KeyRound className="w-3.5 h-3.5" />
                    Pair PIN
                  </button>
                )}
                <button
                  type="button"
                  disabled={setupBusy}
                  onClick={() => void runSetupAction(() => watchroomApi.testTvDevice(activeTv.id))}
                  title="Test connection and read foreground app"
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-cyan-300 font-medium disabled:opacity-50"
                >
                  <Wifi className="w-3.5 h-3.5" />
                  Test
                </button>
                <button
                  type="button"
                  disabled={setupBusy}
                  onClick={() => void handleDeleteDevice(activeTv.id)}
                  title={`Delete ${activeTv.name}`}
                  className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/15 border border-slate-800 hover:border-rose-500/40 text-slate-400 hover:text-rose-300"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </>
            )}

            <button
              type="button"
              onClick={() => setShowSetup((v) => !v)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-medium"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Add TV</span>
              {showSetup ? (
                <ChevronUp className="w-3.5 h-3.5" />
              ) : (
                <ChevronDown className="w-3.5 h-3.5" />
              )}
            </button>
          </div>
        </div>

        {/* Inline Google TV PIN Entry Bar */}
        {pairingDevice && (
          <form
            onSubmit={(e) => void handleFinishPairing(e, pairingDevice.id)}
            className="flex flex-wrap items-center gap-2 pt-2.5 border-t border-slate-800 text-xs"
          >
            <span className="text-violet-200 font-medium">
              Enter 6-character PIN shown on <strong>{pairingDevice.name}</strong>:
            </span>
            <input
              type="text"
              required
              autoFocus
              value={pinCode}
              onChange={(e) => setPinCode(e.target.value)}
              placeholder="e.g. A1B2C3"
              className="w-36 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-violet-500/50 text-slate-100 font-mono uppercase placeholder:normal-case"
            />
            <button
              type="submit"
              disabled={setupBusy}
              className="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold disabled:opacity-50"
            >
              Submit PIN
            </button>
            <button
              type="button"
              onClick={() => {
                setPairingDeviceId(null);
                setPinCode("");
              }}
              className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
            >
              Cancel
            </button>
          </form>
        )}

        {/* Collapsible Setup Form & Pairing Guide */}
        {showSetup && (
          <div className="pt-3 border-t border-slate-800 grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-7 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-200">
                  Quick LAN Setup Guide
                </span>
                <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-0.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => handleDeviceTypeChange("googletv")}
                    className={`px-2.5 py-1 rounded-md font-medium transition ${
                      deviceType === "googletv"
                        ? "bg-cyan-500/20 text-cyan-200"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Google TV
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeviceTypeChange("firetv")}
                    className={`px-2.5 py-1 rounded-md font-medium transition ${
                      deviceType === "firetv"
                        ? "bg-amber-500/20 text-amber-200"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Fire TV
                  </button>
                </div>
              </div>

              {deviceType === "googletv" ? (
                <ol className="text-xs text-slate-400 space-y-1 list-decimal pl-4">
                  <li>
                    Ensure your <strong>Google TV Streamer</strong> is on the same Wi-Fi/LAN and find
                    its IP in <strong>Settings → System → About → Status → IP Address</strong> (no
                    Developer Mode needed).
                  </li>
                  <li>
                    Save the device on the right (port <code className="text-slate-200">6466</code>
                    ), then click <strong>Pair PIN</strong> on the device bar above.
                  </li>
                  <li>
                    Enter the 6-character code displayed on your TV screen and click{" "}
                    <strong>Submit PIN</strong>.
                  </li>
                </ol>
              ) : (
                <ol className="text-xs text-slate-400 space-y-1 list-decimal pl-4">
                  <li>
                    On Fire TV open <strong>Settings → My Fire TV → About</strong> and click your
                    device name <strong>7 times</strong> to unlock Developer Options.
                  </li>
                  <li>
                    Enable <strong>Developer Options → ADB Debugging</strong>, and note your local IP
                    under <strong>Settings → My Fire TV → About → Network</strong>.
                  </li>
                  <li>
                    Save the IP on the right (port <code className="text-slate-200">5555</code>),
                    click <strong>Test</strong>, and accept the one-time debugging prompt on TV.
                  </li>
                </ol>
              )}
            </div>

            <form onSubmit={handleAddDevice} className="lg:col-span-5 space-y-2 text-xs">
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Device Name"
                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
              />
              <div className="grid grid-cols-3 gap-2">
                <input
                  type="text"
                  required
                  value={host}
                  onChange={(e) => setHost(e.target.value)}
                  placeholder="192.168.1.50"
                  className="col-span-2 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
                <input
                  type="number"
                  value={port}
                  onChange={(e) => setPort(e.target.value)}
                  placeholder={deviceType === "googletv" ? "6466" : "5555"}
                  className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
              </div>
              <button
                type="submit"
                className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold"
              >
                <Plus className="w-4 h-4" />
                Save {deviceType === "googletv" ? "Google TV Streamer" : "Fire TV"}
              </button>
              {formErr && <div className="text-rose-400">{formErr}</div>}
            </form>
          </div>
        )}
      </div>

      {/* Live Connection & Command Status Bar */}
      {(activeTv || statusMsg || statusErr) && (
        <div
          className={`flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 rounded-xl border text-xs ${
            statusErr
              ? "bg-rose-500/10 border-rose-500/35 text-rose-300"
              : "bg-[#0d1424] border-slate-800 text-slate-300"
          }`}
        >
          <div className="flex items-center gap-2 min-w-0">
            {statusErr ? (
              <span className="truncate">{statusErr}</span>
            ) : statusMsg ? (
              <>
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                <span className="text-emerald-200 truncate">{statusMsg}</span>
              </>
            ) : (
              <span className="text-slate-400">
                Ready for commands on{" "}
                <strong className="text-slate-200">{activeTv?.name}</strong>
              </span>
            )}
          </div>
          {currentApp && (
            <span className="px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/35 text-[11px] font-medium text-cyan-200 shrink-0">
              Active App: {currentApp}
            </span>
          )}
        </div>
      )}

      {/* Main 12-Col Living Room Remote Deck & App Launcher */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left (5 cols): Ergonomic Remote Deck */}
        <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-2xl p-3.5 sm:p-5 space-y-4 sm:space-y-5 touch-manipulation select-none">
          <div className="flex items-center justify-between gap-2">
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                Living Room Remote
              </div>
              <div className="text-[11px] text-slate-500">
                {activeTv ? `${activeTv.name} (${activeTv.host})` : "No active TV selected"}
              </div>
            </div>
            <button
              type="button"
              disabled={!activeTv}
              onClick={() => setKeyboardEnabled((v) => !v)}
              title="Toggle keyboard arrows / Enter / Esc / Space control"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-[11px] font-medium transition disabled:opacity-45 ${
                keyboardEnabled
                  ? "bg-cyan-500/20 border-cyan-400/60 text-cyan-200"
                  : "bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200"
              }`}
            >
              <Keyboard className="w-3.5 h-3.5" />
              <span>{keyboardEnabled ? "Keys On" : "Keys Off"}</span>
            </button>
          </div>

          {keyboardEnabled && activeTv && (
            <div className="text-[11px] text-cyan-300/90 bg-cyan-500/10 border border-cyan-500/25 rounded-lg px-3 py-1.5">
              Keyboard active: Arrows = D-Pad · Enter = OK · Esc/Backspace = Back · Space = Toggle
              Play/Pause · M = Mute
            </div>
          )}

          {/* Top Power & Navigation Row */}
          <div className="grid grid-cols-4 gap-2 text-xs">
            <button
              type="button"
              disabled={!activeTv}
              onClick={() => void sendKey("sleep")}
              title="Power / Sleep"
              className={`min-h-[44px] px-2 py-2.5 rounded-xl border text-amber-300 inline-flex items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                "sleep",
                "bg-slate-900 hover:bg-slate-800 border-slate-700"
              )}`}
            >
              <Power className="w-3.5 h-3.5" />
              <span className="text-[11px]">Power</span>
            </button>
            <button
              type="button"
              disabled={!activeTv}
              onClick={() => void sendKey("home")}
              title="Home"
              className={`min-h-[44px] px-2 py-2.5 rounded-xl border text-slate-200 inline-flex items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                "home",
                "bg-slate-800 hover:bg-slate-700 border-slate-700"
              )}`}
            >
              <Home className="w-3.5 h-3.5" />
              <span className="text-[11px]">Home</span>
            </button>
            <button
              type="button"
              disabled={!activeTv}
              onClick={() => void sendKey("menu")}
              title="Menu / Options"
              className={`min-h-[44px] px-2 py-2.5 rounded-xl border text-slate-200 inline-flex items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                "menu",
                "bg-slate-800 hover:bg-slate-700 border-slate-700"
              )}`}
            >
              <Menu className="w-3.5 h-3.5" />
              <span className="text-[11px]">Menu</span>
            </button>
            <button
              type="button"
              disabled={!activeTv}
              onClick={() => void sendKey("back")}
              title="Back"
              className={`min-h-[44px] px-2 py-2.5 rounded-xl border text-slate-200 inline-flex items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                "back",
                "bg-slate-800 hover:bg-slate-700 border-slate-700"
              )}`}
            >
              <Undo2 className="w-3.5 h-3.5" />
              <span className="text-[11px]">Back</span>
            </button>
          </div>

          {/* Centered Circular D-Pad */}
          <div className="flex justify-center py-1">
            <div className="w-56 h-56 sm:w-52 sm:h-52 rounded-full bg-slate-950/80 border border-slate-800 p-3 grid grid-cols-3 grid-rows-3 gap-2 items-center justify-items-center shadow-inner touch-manipulation select-none">
              <div />
              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("up")}
                title="Up"
                className={`w-14 h-12 sm:w-12 sm:h-11 rounded-xl border flex items-center justify-center text-slate-200 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                  "up",
                  "bg-slate-800 hover:bg-slate-700 border-slate-700"
                )}`}
              >
                <ArrowUp className="w-5 h-5" />
              </button>
              <div />

              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("left")}
                title="Left"
                className={`w-14 h-12 sm:w-12 sm:h-12 rounded-xl border flex items-center justify-center text-slate-200 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                  "left",
                  "bg-slate-800 hover:bg-slate-700 border-slate-700"
                )}`}
              >
                <ArrowLeft className="w-5 h-5" />
              </button>
              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("select")}
                title="Select / OK (also toggles Play/Pause in many Google TV apps)"
                className={`w-16 h-16 rounded-full font-bold text-xs tracking-wide transition touch-manipulation active:scale-95 shadow disabled:opacity-45 ${
                  activeKey === "select"
                    ? "bg-cyan-400 text-slate-950 scale-95"
                    : "bg-violet-500 hover:bg-violet-400 text-slate-950"
                }`}
              >
                OK
              </button>
              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("right")}
                title="Right"
                className={`w-14 h-12 sm:w-12 sm:h-12 rounded-xl border flex items-center justify-center text-slate-200 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                  "right",
                  "bg-slate-800 hover:bg-slate-700 border-slate-700"
                )}`}
              >
                <ArrowRight className="w-5 h-5" />
              </button>

              <div />
              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("down")}
                title="Down"
                className={`w-14 h-12 sm:w-12 sm:h-11 rounded-xl border flex items-center justify-center text-slate-200 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                  "down",
                  "bg-slate-800 hover:bg-slate-700 border-slate-700"
                )}`}
              >
                <ArrowDown className="w-5 h-5" />
              </button>
              <div />
            </div>
          </div>

          {/* Media Transport Strip */}
          <div className="space-y-1.5">
            <div className="grid grid-cols-5 gap-1.5 text-[10px] font-medium">
              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("rewind")}
                title="Rewind"
                className={`min-h-[44px] py-2 px-1 rounded-xl border text-slate-200 flex flex-col items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                  "rewind",
                  "bg-slate-900 hover:bg-slate-800 border-slate-700"
                )}`}
              >
                <Rewind className="w-3.5 h-3.5" />
                <span>Rew</span>
              </button>
              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("play")}
                title="Dedicated Play (MEDIA_PLAY)"
                className={`min-h-[44px] py-2 px-1 rounded-xl border text-emerald-300 flex flex-col items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                  "play",
                  "bg-slate-900 hover:bg-slate-800 border-slate-700"
                )}`}
              >
                <Play className="w-3.5 h-3.5" />
                <span>Play</span>
              </button>
              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("play_pause")}
                title="Toggle Play / Pause (MEDIA_PLAY_PAUSE)"
                className={`min-h-[44px] py-2 px-1 rounded-xl border text-cyan-200 flex flex-col items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                  "play_pause",
                  "bg-cyan-500/15 hover:bg-cyan-500/25 border-cyan-500/40"
                )}`}
              >
                <span className="inline-flex items-center gap-0.5">
                  <Play className="w-3 h-3" />
                  <Pause className="w-3 h-3" />
                </span>
                <span>Toggle</span>
              </button>
              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("pause")}
                title="Dedicated Pause (MEDIA_PAUSE)"
                className={`min-h-[44px] py-2 px-1 rounded-xl border text-amber-300 flex flex-col items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                  "pause",
                  "bg-slate-900 hover:bg-slate-800 border-slate-700"
                )}`}
              >
                <Pause className="w-3.5 h-3.5" />
                <span>Pause</span>
              </button>
              <button
                type="button"
                disabled={!activeTv}
                onClick={() => void sendKey("fast_forward")}
                title="Fast Forward"
                className={`min-h-[44px] py-2 px-1 rounded-xl border text-slate-200 flex flex-col items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                  "fast_forward",
                  "bg-slate-900 hover:bg-slate-800 border-slate-700"
                )}`}
              >
                <FastForward className="w-3.5 h-3.5" />
                <span>FF</span>
              </button>
            </div>
            {isGoogleTvActive && (
              <div className="text-[11px] text-slate-500 text-center">
                Some Google TV apps ignore Toggle — use Play, Pause, or OK.
              </div>
            )}
          </div>

          {/* Volume & Stop Row */}
          <div className="grid grid-cols-4 gap-2 text-xs">
            <button
              type="button"
              disabled={!activeTv}
              onClick={() => void sendKey("volume_down")}
              title="Volume Down"
              className={`min-h-[44px] px-2 py-2.5 rounded-xl border text-slate-300 font-medium transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                "volume_down",
                "bg-slate-900 hover:bg-slate-800 border-slate-700"
              )}`}
            >
              Vol -
            </button>
            <button
              type="button"
              disabled={!activeTv}
              onClick={() => void sendKey("mute")}
              title="Mute"
              className={`min-h-[44px] px-2 py-2.5 rounded-xl border text-slate-300 inline-flex items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                "mute",
                "bg-slate-900 hover:bg-slate-800 border-slate-700"
              )}`}
            >
              <VolumeX className="w-3.5 h-3.5" />
              <span className="text-[11px]">Mute</span>
            </button>
            <button
              type="button"
              disabled={!activeTv}
              onClick={() => void sendKey("volume_up")}
              title="Volume Up"
              className={`min-h-[44px] px-2 py-2.5 rounded-xl border text-slate-300 inline-flex items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                "volume_up",
                "bg-slate-900 hover:bg-slate-800 border-slate-700"
              )}`}
            >
              <Volume2 className="w-3.5 h-3.5" />
              <span>+</span>
            </button>
            <button
              type="button"
              disabled={!activeTv}
              onClick={() => void sendKey("stop")}
              title="Stop Playback"
              className={`min-h-[44px] px-2 py-2.5 rounded-xl border text-rose-300 inline-flex items-center justify-center gap-1 transition touch-manipulation active:scale-95 disabled:opacity-45 ${keyHighlightCls(
                "stop",
                "bg-slate-900 hover:bg-slate-800 border-slate-700"
              )}`}
            >
              <Square className="w-3 h-3" />
              <span className="text-[11px]">Stop</span>
            </button>
          </div>
        </div>

        {/* Right (7 cols): Send Text to Search & 1-Click App Launcher */}
        <div className="lg:col-span-7 space-y-4">
          {/* Send Text to TV Search */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="font-semibold uppercase tracking-wider text-slate-200">
                Send Text to TV Search
              </span>
              {isGoogleTvActive && (
                <span className="text-[11px] text-slate-400">Open search on TV first</span>
              )}
            </div>
            <form onSubmit={handleSendText} className="flex gap-2 text-xs">
              <input
                type="text"
                disabled={!activeTv || setupBusy}
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder={
                  activeTv
                    ? "Type into focused TV search box..."
                    : "Select a TV device first..."
                }
                className="flex-1 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 disabled:opacity-45"
              />
              <button
                type="submit"
                disabled={!activeTv || setupBusy || !searchText.trim()}
                title="Send text to TV"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 font-medium disabled:opacity-45"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Send</span>
              </button>
            </form>
          </div>

          {/* 1-Click Streaming App Launcher */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold uppercase tracking-wider text-slate-200">
                1-Click App Launcher ({subscriptions.length} Apps)
              </span>
              <span className="text-slate-400">
                Target: {activeTv ? activeTv.name : "None selected"}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
              {subscriptions.map((s) => (
                <button
                  key={s.service_id}
                  type="button"
                  disabled={!activeTv || setupBusy}
                  onClick={() =>
                    void runSetupAction(() => watchroomApi.launchTvApp(activeTv!.id, s.service_id))
                  }
                  className={`px-3 py-3 rounded-xl border text-xs font-semibold flex items-center justify-between gap-2 transition disabled:opacity-45 ${serviceBadgeCls(
                    s.service_id
                  )} hover:brightness-110`}
                >
                  <span>{s.name}</span>
                  <Tv className="w-3.5 h-3.5 shrink-0" />
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
