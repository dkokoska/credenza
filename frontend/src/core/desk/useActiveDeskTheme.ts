import { useEffect, useState } from "react";
import {
  UI_THEME_STORAGE_KEY,
  normalizeCredenzaTheme,
  readStoredCredenzaTheme,
} from "../themes";
import { DESK_THEMES, type DeskTheme, type DeskThemeId } from "./deskThemes";

function readCurrentThemeId(): DeskThemeId {
  if (typeof document !== "undefined") {
    const attr = document.documentElement.getAttribute("data-credenza-theme");
    if (attr) {
      return normalizeCredenzaTheme(attr) as DeskThemeId;
    }
  }
  return readStoredCredenzaTheme() as DeskThemeId;
}

/**
 * Reactively tracks Credenza's active suite dark theme (`data-credenza-theme` on `<html>`)
 * and returns the matching `DESK_THEMES` token bundle for Metis Studio & Totem.
 */
export function useActiveDeskTheme(): DeskTheme {
  const [themeId, setThemeId] = useState<DeskThemeId>(() => readCurrentThemeId());

  useEffect(() => {
    const sync = () => setThemeId(readCurrentThemeId());
    sync();

    const observer =
      typeof MutationObserver !== "undefined"
        ? new MutationObserver(sync)
        : null;
    if (observer) {
      observer.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-credenza-theme"],
      });
    }
    const onStorage = (ev: StorageEvent) => {
      if (!ev.key || ev.key === UI_THEME_STORAGE_KEY) {
        sync();
      }
    };
    window.addEventListener("storage", onStorage);
    return () => {
      observer?.disconnect();
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  return DESK_THEMES[themeId] ?? DESK_THEMES.midnight;
}
