import React, { useEffect, useState } from "react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { CommandMapPage } from "./pages/CommandMapPage";
import { DomesticIntelPage } from "./pages/DomesticIntelPage";
import { FlashpointsPage } from "./pages/FlashpointsPage";
import { OsintNewsPage } from "./pages/OsintNewsPage";
import { TheatersPage } from "./pages/TheatersPage";
import { useSitRoomRefresh } from "./useSitRoomRefresh";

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
    const parsed = parseTheaterFromHash(hash);
    if (parsed !== "global") {
      setActiveTheater(parsed);
    }
  }, [hash]);

  const handleLocateOnMap = (theaterId: string) => {
    setActiveTheater(theaterId);
    onNavigateHash("#/sitroom/map");
  };

  const handleOpenSitRep = (theaterId: string) => {
    setActiveTheater(theaterId);
    onNavigateHash("#/sitroom/theaters");
  };

  const detailTheater = activeTheater === "global" ? "iran_me" : activeTheater;

  return (
    <main
      className={
        activeTab === "sitroom_map"
          ? "flex-1 p-4 lg:p-5 w-full space-y-4"
          : "flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto space-y-4"
      }
    >
      {(activeTab === "sitroom_desk" || activeTab === "sitroom_flashpoints") && (
        <FlashpointsPage
          onLocateOnMap={handleLocateOnMap}
          onOpenSitRep={handleOpenSitRep}
          onNavigateHash={onNavigateHash}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_map" && (
        <CommandMapPage
          theater={activeTheater}
          onChangeTheater={setActiveTheater}
          onOpenSitRep={handleOpenSitRep}
          onNavigateHash={onNavigateHash}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_theaters" && (
        <TheatersPage
          theater={detailTheater}
          onChangeTheater={setActiveTheater}
          onLocateOnMap={handleLocateOnMap}
          onNavigateHash={onNavigateHash}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_domestic" && (
        <DomesticIntelPage
          onLocateOnMap={handleLocateOnMap}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_news" && (
        <OsintNewsPage
          activeTheater={activeTheater}
          onChangeTheater={setActiveTheater}
          initialSubTab={hash.startsWith("#/sitroom/video") ? "video" : "wire"}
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
  );
};
