import React, { useEffect, useState } from "react";
import { Lock, Plus, Shield, ShieldOff, Trash2, Wifi, X } from "lucide-react";
import { coreApi, notifyAlphaLockChanged } from "../../../core/api";
import type { AlphaTrustedDevice } from "../../../core/types";

interface Props {
  open: boolean;
  pinEnabled: boolean;
  onClose: () => void;
  onSavedToast?: (tone: "ok" | "err", message: string) => void;
}

export const AlphaPinModal: React.FC<Props> = ({
  open,
  pinEnabled,
  onClose,
  onSavedToast,
}) => {
  const [mode, setMode] = useState<"change" | "remove">("change");
  const [currentPin, setCurrentPin] = useState("");
  const [newPin, setNewPin] = useState("");
  const [confirmPin, setConfirmPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [bypassLocalhost, setBypassLocalhost] = useState(true);
  const [bypassBusy, setBypassBusy] = useState(false);
  const [trustedIps, setTrustedIps] = useState<AlphaTrustedDevice[]>([]);
  const [clientIp, setClientIp] = useState("");
  const [newIp, setNewIp] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [trustedBusy, setTrustedBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !pinEnabled) return;
    let cancelled = false;
    void coreApi
      .getAlphaLockSettings()
      .then((res) => {
        if (!cancelled) {
          setBypassLocalhost(Boolean(res.bypass_localhost));
          setTrustedIps(res.trusted_ips || []);
          setClientIp(res.client_ip || "");
        }
      })
      .catch(() => {
        /* ignore settings fetch error */
      });
    return () => {
      cancelled = true;
    };
  }, [open, pinEnabled]);

  if (!open) return null;

  const resetFields = () => {
    setCurrentPin("");
    setNewPin("");
    setConfirmPin("");
    setError(null);
  };

  const handleClose = () => {
    if (busy) return;
    resetFields();
    onClose();
  };

  const handleToggleLocalhostBypass = async () => {
    const nextVal = !bypassLocalhost;
    setBypassBusy(true);
    setError(null);
    try {
      const res = await coreApi.setAlphaLocalhostBypass(nextVal);
      setBypassLocalhost(Boolean(res.bypass_localhost));
      const st = await coreApi.getAlphaLockStatus();
      notifyAlphaLockChanged(st);
      onSavedToast?.(
        "ok",
        res.bypass_localhost
          ? "Localhost Alpha bypass enabled"
          : "Localhost Alpha bypass disabled"
      );
      if (!st.unlocked) {
        resetFields();
        onClose();
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to update localhost bypass setting"
      );
    } finally {
      setBypassBusy(false);
    }
  };

  const handleAddTrustedIp = async (ipToAdd: string, labelToAdd: string) => {
    const cleanIp = ipToAdd.trim();
    if (!cleanIp) return;
    setTrustedBusy(true);
    setError(null);
    try {
      const res = await coreApi.addAlphaTrustedIp(cleanIp, labelToAdd.trim());
      setTrustedIps(res.trusted_ips || []);
      setNewIp("");
      setNewLabel("");
      onSavedToast?.("ok", `Added trusted LAN device (${cleanIp})`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add trusted device IP");
    } finally {
      setTrustedBusy(false);
    }
  };

  const handleRemoveTrustedIp = async (ipToRemove: string) => {
    setTrustedBusy(true);
    setError(null);
    try {
      const res = await coreApi.removeAlphaTrustedIp(ipToRemove);
      setTrustedIps(res.trusted_ips || []);
      const st = await coreApi.getAlphaLockStatus();
      notifyAlphaLockChanged(st);
      onSavedToast?.("ok", `Removed ${ipToRemove} from trusted devices`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove trusted device IP");
    } finally {
      setTrustedBusy(false);
    }
  };

  const isNonLoopbackLanIp =
    Boolean(clientIp) &&
    clientIp !== "127.0.0.1" &&
    clientIp !== "::1" &&
    !trustedIps.some((d) => d.ip === clientIp);

  const handleLockNow = async () => {
    setBusy(true);
    setError(null);
    try {
      const st = await coreApi.lockAlpha();
      notifyAlphaLockChanged(st);
      resetFields();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to lock Alpha");
    } finally {
      setBusy(false);
    }
  };

  const handleSetupOrChange = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanNew = newPin.trim();
    if (cleanNew.length < 4 || cleanNew.length > 64) {
      setError("PIN must be between 4 and 64 characters.");
      return;
    }
    if (cleanNew !== confirmPin.trim()) {
      setError("New PIN and confirmation do not match.");
      return;
    }
    if (pinEnabled && !currentPin.trim()) {
      setError("Enter your current PIN.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const st = await coreApi.setupAlphaPin(cleanNew, pinEnabled ? currentPin.trim() : undefined);
      notifyAlphaLockChanged(st);
      onSavedToast?.("ok", pinEnabled ? "Alpha PIN updated" : "Alpha PIN Lock enabled");
      resetFields();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save Alpha PIN");
    } finally {
      setBusy(false);
    }
  };

  const handleRemove = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!currentPin.trim()) {
      setError("Enter your current PIN to remove Alpha Lock.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const st = await coreApi.disableAlphaPin(currentPin.trim());
      notifyAlphaLockChanged(st);
      onSavedToast?.("ok", "Alpha PIN Lock removed");
      resetFields();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove Alpha PIN");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
      <div className="max-w-md w-full bg-[#0d1424] border border-slate-700 rounded-2xl shadow-2xl overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-bold text-slate-100">
            <Shield className="w-4 h-4 text-cyan-400" />
            <span>{pinEnabled ? "Alpha PIN Lock" : "Protect Alpha with a PIN"}</span>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          {!pinEnabled ? (
            <>
              <p className="text-xs text-slate-400 leading-relaxed">
                Lock the entire Alpha app while leaving every other Credenza app open for family members. Unlock lasts only until your browser closes.
              </p>
              <form onSubmit={(e) => void handleSetupOrChange(e)} className="space-y-3">
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-400">New PIN (min 4 characters)</span>
                  <input
                    type="password"
                    value={newPin}
                    onChange={(e) => setNewPin(e.target.value)}
                    autoFocus
                    autoComplete="off"
                    className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-cyan-500"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="text-[11px] font-medium text-slate-400">Confirm PIN</span>
                  <input
                    type="password"
                    value={confirmPin}
                    onChange={(e) => setConfirmPin(e.target.value)}
                    autoComplete="off"
                    className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-cyan-500"
                  />
                </label>

                {error && (
                  <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                    {error}
                  </div>
                )}

                <div className="flex items-center justify-end gap-2 pt-1">
                  <button
                    type="button"
                    onClick={handleClose}
                    className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={busy || !newPin.trim() || !confirmPin.trim()}
                    className="px-4 py-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold disabled:opacity-45"
                  >
                    {busy ? "Saving..." : "Enable PIN Lock"}
                  </button>
                </div>
              </form>
            </>
          ) : (
            <>
              <button
                type="button"
                disabled={busy || bypassBusy}
                onClick={() => void handleLockNow()}
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/45 text-amber-200 text-xs font-bold transition disabled:opacity-45"
              >
                <Lock className="w-4 h-4" />
                Lock Alpha Now
              </button>

              <div className="rounded-xl bg-slate-950/90 border border-slate-800 px-3.5 py-2.5 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-slate-200">
                    Bypass PIN on this machine (localhost)
                  </div>
                  <div className="text-[11px] text-slate-400 leading-snug mt-0.5">
                    Auto-unlock Alpha on 127.0.0.1 / ::1; LAN devices still require your PIN.
                  </div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={bypassLocalhost}
                  disabled={busy || bypassBusy}
                  onClick={() => void handleToggleLocalhostBypass()}
                  className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border transition-colors disabled:opacity-45 ${
                    bypassLocalhost
                      ? "bg-cyan-500/80 border-cyan-400"
                      : "bg-slate-800 border-slate-600"
                  }`}
                >
                  <span
                    className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white transition-transform ${
                      bypassLocalhost ? "translate-x-4" : "translate-x-0.5"
                    }`}
                  />
                </button>
              </div>

              <div className="rounded-xl bg-slate-950/90 border border-slate-800 px-3.5 py-2.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                    <Wifi className="w-3.5 h-3.5 text-cyan-400" />
                    <span>Trusted Home LAN Devices</span>
                  </div>
                  {isNonLoopbackLanIp && (
                    <button
                      type="button"
                      disabled={busy || trustedBusy}
                      onClick={() => void handleAddTrustedIp(clientIp, "This Device")}
                      className="px-2 py-0.5 rounded bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-[10.5px] font-semibold text-cyan-200 disabled:opacity-45"
                    >
                      + Trust {clientIp}
                    </button>
                  )}
                </div>

                {trustedIps.length > 0 ? (
                  <div className="space-y-1 max-h-28 overflow-y-auto">
                    {trustedIps.map((dev) => (
                      <div
                        key={dev.ip}
                        className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-slate-900/70 border border-slate-800 text-[11px]"
                      >
                        <div className="min-w-0 truncate">
                          <span className="font-semibold text-slate-200">
                            {dev.label || "LAN Device"}
                          </span>
                          <span className="ml-2 font-mono text-[10.5px] text-cyan-300">
                            {dev.ip}
                          </span>
                        </div>
                        <button
                          type="button"
                          disabled={busy || trustedBusy}
                          onClick={() => void handleRemoveTrustedIp(dev.ip)}
                          className="p-1 text-slate-500 hover:text-rose-400 disabled:opacity-45"
                          title={`Remove ${dev.ip}`}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-[11px] text-slate-500">
                    No trusted LAN IPs yet. Add your phone or tablet IP to auto-unlock Alpha on home Wi-Fi.
                  </div>
                )}

                <div className="flex flex-wrap gap-1.5">
                  <input
                    type="text"
                    value={newIp}
                    onChange={(e) => setNewIp(e.target.value)}
                    placeholder="192.168.x.x"
                    className="w-32 px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                  />
                  <input
                    type="text"
                    value={newLabel}
                    onChange={(e) => setNewLabel(e.target.value)}
                    placeholder="Label (e.g. Living Room Tablet)"
                    className="flex-1 min-w-[120px] px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                  />
                  <button
                    type="button"
                    disabled={busy || trustedBusy || !newIp.trim()}
                    onClick={() => void handleAddTrustedIp(newIp, newLabel)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-[11px] font-semibold text-cyan-200 disabled:opacity-45"
                  >
                    <Plus className="w-3 h-3" /> Add
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-1 rounded-xl bg-slate-950 border border-slate-800 p-1 text-xs">
                <button
                  type="button"
                  onClick={() => {
                    setMode("change");
                    setError(null);
                  }}
                  className={`py-1.5 rounded-lg font-semibold transition ${
                    mode === "change"
                      ? "bg-slate-800 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Change PIN
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode("remove");
                    setError(null);
                  }}
                  className={`py-1.5 rounded-lg font-semibold transition ${
                    mode === "remove"
                      ? "bg-rose-500/20 text-rose-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Remove PIN
                </button>
              </div>

              {mode === "change" ? (
                <form onSubmit={(e) => void handleSetupOrChange(e)} className="space-y-3">
                  <label className="block space-y-1">
                    <span className="text-[11px] font-medium text-slate-400">Current PIN</span>
                    <input
                      type="password"
                      value={currentPin}
                      onChange={(e) => setCurrentPin(e.target.value)}
                      autoComplete="off"
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-cyan-500"
                    />
                  </label>
                  <label className="block space-y-1">
                    <span className="text-[11px] font-medium text-slate-400">New PIN (min 4 characters)</span>
                    <input
                      type="password"
                      value={newPin}
                      onChange={(e) => setNewPin(e.target.value)}
                      autoComplete="off"
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-cyan-500"
                    />
                  </label>
                  <label className="block space-y-1">
                    <span className="text-[11px] font-medium text-slate-400">Confirm New PIN</span>
                    <input
                      type="password"
                      value={confirmPin}
                      onChange={(e) => setConfirmPin(e.target.value)}
                      autoComplete="off"
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-cyan-500"
                    />
                  </label>

                  {error && (
                    <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                      {error}
                    </div>
                  )}

                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={handleClose}
                      className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={busy || !currentPin.trim() || !newPin.trim() || !confirmPin.trim()}
                      className="px-4 py-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold disabled:opacity-45"
                    >
                      {busy ? "Saving..." : "Update PIN"}
                    </button>
                  </div>
                </form>
              ) : (
                <form onSubmit={(e) => void handleRemove(e)} className="space-y-3">
                  <p className="text-xs text-slate-400">
                    Removing the PIN opens Alpha for all browsers on this machine and home Wi-Fi.
                  </p>
                  <label className="block space-y-1">
                    <span className="text-[11px] font-medium text-slate-400">Current PIN</span>
                    <input
                      type="password"
                      value={currentPin}
                      onChange={(e) => setCurrentPin(e.target.value)}
                      autoComplete="off"
                      className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-rose-500"
                    />
                  </label>

                  {error && (
                    <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                      {error}
                    </div>
                  )}

                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      onClick={handleClose}
                      className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={busy || !currentPin.trim()}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold disabled:opacity-45"
                    >
                      <ShieldOff className="w-3.5 h-3.5" />
                      {busy ? "Removing..." : "Remove PIN"}
                    </button>
                  </div>
                </form>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
