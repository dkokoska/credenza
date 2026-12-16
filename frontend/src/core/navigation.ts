import { useEffect, useRef } from "react";

/**
 * Syncs an in-page modal, drawer, or drill-down panel with browser Back history.
 * - Opening pushes a synthetic history state entry (`__credenzaBackKey = modalKey`).
 * - Pressing browser/mouse Back while this layer is topmost calls `onClose` cleanly
 *   instead of navigating out of the current app tab.
 * - Closing manually via X / Escape pops that synthetic history entry if we are still on it.
 */
export function useBackClose(
  isOpen: boolean,
  onClose: () => void,
  modalKey: string
): void {
  const pushedRef = useRef(false);
  const openedHashRef = useRef("");
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!isOpen) {
      if (pushedRef.current) {
        pushedRef.current = false;
        try {
          const st = window.history.state as { __credenzaBackKey?: string } | null;
          if (
            st?.__credenzaBackKey === modalKey &&
            window.location.hash === openedHashRef.current
          ) {
            window.history.back();
          }
        } catch {
          // ignore history errors
        }
      }
      return;
    }

    if (!pushedRef.current) {
      try {
        const curState =
          window.history.state && typeof window.history.state === "object"
            ? (window.history.state as Record<string, unknown>)
            : {};
        if (curState.__credenzaBackKey !== modalKey) {
          openedHashRef.current = window.location.hash;
          window.history.pushState(
            { ...curState, __credenzaBackKey: modalKey },
            "",
            window.location.href
          );
          pushedRef.current = true;
        }
      } catch {
        // ignore history errors
      }
    }

    const onPopState = () => {
      if (!pushedRef.current) return;
      const st = window.history.state as { __credenzaBackKey?: string } | null;
      if (st?.__credenzaBackKey !== modalKey) {
        pushedRef.current = false;
        onCloseRef.current();
      }
    };

    window.addEventListener("popstate", onPopState);
    return () => {
      window.removeEventListener("popstate", onPopState);
    };
  }, [isOpen, modalKey]);

  // If unmounted while open (e.g. direct route navigation), clear pushed flag without touching history
  useEffect(() => {
    return () => {
      pushedRef.current = false;
    };
  }, []);
}

export function getHashQueryParam(rawHash: string, key: string): string | null {
  const qIdx = (rawHash || "").indexOf("?");
  if (qIdx < 0) return null;
  const val = new URLSearchParams(rawHash.slice(qIdx + 1)).get(key);
  return val !== null && val !== "" ? val : null;
}

export function setHashQueryParam(
  basePathOrHash: string,
  updates: Record<string, string | null | undefined>
): string {
  const [basePart, rawQuery = ""] = (basePathOrHash || "#/").split("?");
  const params = new URLSearchParams(rawQuery);
  for (const [k, v] of Object.entries(updates)) {
    if (v === null || v === undefined || v === "") {
      params.delete(k);
    } else {
      params.set(k, v);
    }
  }
  const qs = params.toString();
  return qs ? `${basePart}?${qs}` : basePart;
}
