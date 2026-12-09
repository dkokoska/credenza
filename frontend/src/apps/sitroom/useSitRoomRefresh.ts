import { useCallback, useEffect, useRef, useState } from "react";
import { sitroomApi } from "./api";
import type { SitRoomRefreshStatus } from "./types";

export interface SitRoomRefreshHandle {
  status: SitRoomRefreshStatus | null;
  isRefreshing: boolean;
  revision: number;
  autoRefresh: boolean;
  toggleAutoRefresh: () => void;
  triggerRefresh: (opts?: { includeGdelt?: boolean; includeMarket?: boolean }) => Promise<void>;
  error: string | null;
}

const POLL_RUNNING_MS = 1200;
const AUTO_INTERVAL_MS = 5 * 60 * 1000;

export function useSitRoomRefresh(): SitRoomRefreshHandle {
  const [status, setStatus] = useState<SitRoomRefreshStatus | null>(null);
  const [triggering, setTriggering] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const fetchStatus = useCallback(async () => {
    try {
      const res = await sitroomApi.getRefreshStatus();
      if (mountedRef.current) {
        setStatus(res);
      }
      return res;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    void fetchStatus();
  }, [fetchStatus]);

  useEffect(() => {
    if (!status?.running) return;
    const timer = window.setInterval(() => {
      void fetchStatus();
    }, POLL_RUNNING_MS);
    return () => {
      window.clearInterval(timer);
    };
  }, [status?.running, fetchStatus]);

  const triggerRefresh = useCallback(
    async (opts?: { includeGdelt?: boolean; includeMarket?: boolean }) => {
      setTriggering(true);
      setError(null);
      try {
        const res = await sitroomApi.startRefresh(opts);
        if (mountedRef.current) {
          setStatus(res);
        }
      } catch (err) {
        if (mountedRef.current) {
          setError(err instanceof Error ? err.message : "Failed to start intel refresh");
        }
      } finally {
        if (mountedRef.current) {
          setTriggering(false);
        }
      }
    },
    []
  );

  const checkStaleAndRefresh = useCallback(async () => {
    if (document.visibilityState !== "visible") return;
    const latest = await fetchStatus();
    if (!latest || latest.running) return;
    const rssMs = latest.last_rss_at ? Date.parse(latest.last_rss_at) : NaN;
    if (!Number.isFinite(rssMs) || Date.now() - rssMs >= AUTO_INTERVAL_MS) {
      await triggerRefresh({ includeGdelt: false, includeMarket: true });
    }
  }, [fetchStatus, triggerRefresh]);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = window.setInterval(() => {
      void checkStaleAndRefresh();
    }, AUTO_INTERVAL_MS);
    const onVis = () => {
      if (document.visibilityState === "visible") {
        void checkStaleAndRefresh();
      }
    };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [autoRefresh, checkStaleAndRefresh]);

  const toggleAutoRefresh = useCallback(() => {
    setAutoRefresh((v) => !v);
  }, []);

  return {
    status,
    isRefreshing: triggering || Boolean(status?.running),
    revision: status?.revision ?? 0,
    autoRefresh,
    toggleAutoRefresh,
    triggerRefresh,
    error,
  };
}
