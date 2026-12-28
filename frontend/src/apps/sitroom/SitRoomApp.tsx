import React, { useEffect, useState } from "react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { WatchAlertsBar } from "./components/WatchAlertsBar";
import { CommandMapPage } from "./pages/CommandMapPage";
import { DomesticIntelPage } from "./pages/DomesticIntelPage";
import { FlashpointsPage, type DeskSectionTab } from "./pages/FlashpointsPage";
import { OsintNewsPage } from "./pages/OsintNewsPage";
import { TheatersPage } from "./pages/TheatersPage";
import { useSitRoomRefresh } from "./useSitRoomRefresh";

const SETTINGS_TAB_PARAMS = new Set(["settings", "config"]);
const TELEMETRY_TAB_PARAMS = new Set(["telemetry", "physical"]);
const THREATS_TAB_PARAMS = new Set(["threats", "signals", "radar", "crosscheck", "odds"]);
const DOSSIERS_TAB_PARAMS = new Set(["dossiers", "cases"]);

function parseDeskTabFromHash(rawHash: string): DeskSectionTab {
  const [pathPart, qPart] = rawHash.split("?");
  const clean = pathPart.toLowerCase();
  if (qPart) {
    const tab = (new URLSearchParams(qPart).get("tab") || "").toLowerCase();
    if (SETTINGS_TAB_PARAMS.has(tab)) return "settings";
    if (TELEMETRY_TAB_PARAMS.has(tab)) return "telemetry";
    if (THREATS_TAB_PARAMS.has(tab)) return "threats";
    if (DOSSIERS_TAB_PARAMS.has(tab)) return "dossiers";
  }
  if (clean === "#/sitroom/dossiers" || clean === "#/sitroom/cases") {
    return "dossiers";
  }
  if (clean === "#/sitroom/radar" || clean === "#/sitroom/flashpoints") {
    return "threats";
  }
  return "brief";
}

function parseTheaterFromHash(rawHash: string): string {
  const qIdx = rawHash.indexOf("?");
  if (qIdx === -1) return "global";
  const params = new URLSearchParams(rawHash.slice(qIdx + 1));
  return params.get("theater") || "global";
}

export const SitRoomApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const [activeTheater, setActiveTheater] = useState<string>(() => parseTheaterFromHash(hash));
  const refresh = useSitRoomRefresh();

  useEffect(() => {
    const [pathPart] = (hash || "").split("?");
    const cleanPath = pathPart.trim().toLowerCase();
    const parsed = parseTheaterFromHash(hash);
    if (parsed !== "global") {
      setActiveTheater(parsed);
    } else if (cleanPath === "#/sitroom/map") {
      setActiveTheater("global");
    }
  }, [hash]);

  const handleLocateOnMap = (theaterId: string) => {
    setActiveTheater(theaterId);
    onNavigateHash(
      theaterId && theaterId !== "global"
        ? `#/sitroom/map?theater=${encodeURIComponent(theaterId)}`
        : "#/sitroom/map"
    );
  };

  const handleOpenSitRep = (theaterId: string) => {
    setActiveTheater(theaterId);
    onNavigateHash(
      theaterId && theaterId !== "global"
        ? `#/sitroom/theaters?theater=${encodeURIComponent(theaterId)}`
        : "#/sitroom/theaters"
    );
  };

  const handleChangeMapTheater = (theaterId: string) => {
    setActiveTheater(theaterId);
    const nextHash =
      theaterId && theaterId !== "global"
        ? `#/sitroom/map?theater=${encodeURIComponent(theaterId)}`
        : "#/sitroom/map";
    try {
      if (window.location.hash !== nextHash) {
        window.history.replaceState(null, "", nextHash);
      }
    } catch {
      // ignore history errors
    }
  };

  const handleChangeSitRepTheater = (theaterId: string) => {
    setActiveTheater(theaterId);
    const nextHash =
      theaterId && theaterId !== "global"
        ? `#/sitroom/theaters?theater=${encodeURIComponent(theaterId)}`
        : "#/sitroom/theaters";
    try {
      if (window.location.hash !== nextHash) {
        window.history.replaceState(null, "", nextHash);
      }
    } catch {
      // ignore history errors
    }
  };

  const detailTheater = activeTheater === "global" ? "iran_me" : activeTheater;

  return (
    <>
      <WatchAlertsBar
        variant="topbar"
        refreshRevision={refresh.revision}
        onLocateOnMap={handleLocateOnMap}
        onOpenSitRep={handleOpenSitRep}
        onManageRules={() => onNavigateHash("#/sitroom/desk?tab=settings")}
      />
      <main
        className={
          activeTab === "sitroom_map"
            ? "flex-1 p-4 lg:p-5 w-full space-y-4"
            : "flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto space-y-4"
        }
      >
      {(activeTab === "sitroom_desk" || activeTab === "sitroom_radar" || activeTab === "sitroom_flashpoints") && (
        <FlashpointsPage
          initialTab={parseDeskTabFromHash(hash)}
          onLocateOnMap={handleLocateOnMap}
          onOpenSitRep={handleOpenSitRep}
          onNavigateHash={onNavigateHash}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_map" && (
        <CommandMapPage
          theater={activeTheater}
          onChangeTheater={handleChangeMapTheater}
          onOpenSitRep={handleOpenSitRep}
          onNavigateHash={onNavigateHash}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_theaters" && (
        <TheatersPage
          theater={detailTheater}
          onChangeTheater={handleChangeSitRepTheater}
          onLocateOnMap={handleLocateOnMap}
          onNavigateHash={onNavigateHash}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_domestic" && (
        <DomesticIntelPage
          onLocateOnMap={handleLocateOnMap}
          onNavigateHash={onNavigateHash}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_news" && (
        <OsintNewsPage
          activeTheater={activeTheater}
          onChangeTheater={setActiveTheater}
          initialSubTab={hash.startsWith("#/sitroom/video") ? "video" : "wire"}
          onNavigateHash={onNavigateHash}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_agent" && (
        <StandardAgentWorkspace
          appId="sitroom"
          onNavigateHash={onNavigateHash}
        />
      )}
      </main>
    </>
  );
};
