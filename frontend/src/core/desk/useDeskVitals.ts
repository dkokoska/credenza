import { useCallback, useEffect, useRef, useState } from "react";
import { coreApi } from "../api";
import type { SystemVitalsResponse } from "../types";

export interface DeskVitalsHistory {
  cpu: number[];
  memory: number[];
  gpu: number[];
  netRecv: number[];
  netSend: number[];
}

const MAX_HISTORY_POINTS = 36;

const EMPTY_HISTORY: DeskVitalsHistory = {
  cpu: [],
  memory: [],
  gpu: [],
  netRecv: [],
  netSend: [],
};

function appendPoint(arr: number[], value: number): number[] {
  const next = arr.length >= MAX_HISTORY_POINTS ? arr.slice(arr.length - MAX_HISTORY_POINTS + 1) : arr.slice();
  next.push(Number.isFinite(value) ? value : 0);
  return next;
}

export function useDeskVitals({ fastMode }: { fastMode: boolean }) {
  const [vitals, setVitals] = useState<SystemVitalsResponse | null>(null);
  const [history, setHistory] = useState<DeskVitalsHistory>(EMPTY_HISTORY);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const inflightRef = useRef(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    if (inflightRef.current) return;
    inflightRef.current = true;
    try {
      const data = await coreApi.getSystemVitals(true);
      if (!mountedRef.current) return;
      setVitals(data);
      setError(null);
      setHistory((prev) => ({
        cpu: appendPoint(prev.cpu, data.cpu.percent),
        memory: appendPoint(prev.memory, data.memory.percent),
        gpu: appendPoint(prev.gpu, data.gpu ? data.gpu.util_pct : 0),
        netRecv: appendPoint(prev.netRecv, data.network ? data.network.recv_kbps : 0),
        netSend: appendPoint(prev.netSend, data.network ? data.network.send_kbps : 0),
      }));
    } catch (err) {
      if (!mountedRef.current) return;
      setError(err instanceof Error ? err.message : "Vitals unavailable");
    } finally {
      inflightRef.current = false;
      if (mountedRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void refresh();
    const intervalMs = fastMode ? 2500 : 5000;
    const id = window.setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      void refresh();
    }, intervalMs);
    return () => {
      window.clearInterval(id);
    };
  }, [fastMode, refresh]);

  return { vitals, history, loading, error, refresh };
}
