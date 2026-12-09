import { useCallback, useEffect, useState } from "react";
import { watchroomApi } from "./api";
import type { TvDeviceItem } from "./types";

const STORAGE_KEY = "watchroom_active_tv_id";
const EVT_SELECT = "watchroom:tv-selected";
const EVT_REFRESH = "watchroom:tv-refresh";

function readStoredDeviceId(): number | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const num = Number(raw);
    return Number.isFinite(num) && num > 0 ? num : null;
  } catch {
    return null;
  }
}

export function useWatchRoomTvDevices(enabled = true) {
  const [devices, setDevices] = useState<TvDeviceItem[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<number | null>(() =>
    readStoredDeviceId()
  );

  const loadDevices = useCallback(async () => {
    if (!enabled) return;
    try {
      const devs = await watchroomApi.getTvDevices();
      setDevices(devs);
      setSelectedDeviceId((prev) => {
        const stored = readStoredDeviceId();
        const candidate =
          (prev && devs.some((d) => d.id === prev) ? prev : null) ??
          (stored && devs.some((d) => d.id === stored) ? stored : null) ??
          (devs.find((d) => d.is_default) ?? devs[0])?.id ??
          null;
        return candidate;
      });
    } catch {
      // non-fatal
    }
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    void loadDevices();
  }, [enabled, loadDevices]);

  useEffect(() => {
    if (!enabled) return;
    const onSelect = (e: Event) => {
      const detail = (e as CustomEvent<number | null>).detail;
      setSelectedDeviceId(detail ?? null);
    };
    const onRefresh = () => {
      void loadDevices();
    };
    window.addEventListener(EVT_SELECT, onSelect);
    window.addEventListener(EVT_REFRESH, onRefresh);
    return () => {
      window.removeEventListener(EVT_SELECT, onSelect);
      window.removeEventListener(EVT_REFRESH, onRefresh);
    };
  }, [enabled, loadDevices]);

  const selectDevice = useCallback((deviceId: number) => {
    setSelectedDeviceId(deviceId);
    try {
      window.localStorage.setItem(STORAGE_KEY, String(deviceId));
    } catch {
      // ignore storage failure
    }
    window.dispatchEvent(new CustomEvent<number>(EVT_SELECT, { detail: deviceId }));
  }, []);

  const refreshDevices = useCallback(() => {
    window.dispatchEvent(new Event(EVT_REFRESH));
  }, []);

  const activeTv = devices.find((d) => d.id === selectedDeviceId) ?? null;

  return {
    devices,
    selectedDeviceId,
    activeTv,
    selectDevice,
    refreshDevices,
  };
}
