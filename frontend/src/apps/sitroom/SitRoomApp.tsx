import React, { useState } from "react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { WatchAlertsBar } from "./components/WatchAlertsBar";
import { CommandMapPage } from "./pages/CommandMapPage";
import { FlashpointsPage } from "./pages/FlashpointsPage";
import { OsintNewsPage } from "./pages/OsintNewsPage";
import { TheatersPage } from "./pages/TheatersPage";
import { VideoBriefingsPage } from "./pages/VideoBriefingsPage";
import { useSitRoomRefresh } from "./useSitRoomRefresh";

export const SitRoomApp: React.FC<AppShellProps> = ({ activeTab, onNavigateHash }) => {
  const [mapTheater, setMapTheater] = useState<string>("global");
  const [detailTheater, setDetailTheater] = useState<string>("iran_me");
  const refresh = useSitRoomRefresh();

  const handleLocateOnMap = (theaterId: string) => {
    setMapTheater(theaterId);
    onNavigateHash("#/sitroom/map");
  };

  const handleOpenSitRep = (theaterId: string) => {
    setDetailTheater(theaterId);
    onNavigateHash("#/sitroom/theaters");
  };

  return (
    <main
      className={
        activeTab === "sitroom_map"
          ? "flex-1 p-4 lg:p-5 w-full space-y-4"
          : "flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto space-y-4"
      }
    >
      <WatchAlertsBar refreshRevision={refresh.revision} />

      {activeTab === "sitroom_map" && (
        <CommandMapPage
          theater={mapTheater}
          onChangeTheater={setMapTheater}
          onOpenSitRep={handleOpenSitRep}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_theaters" && (
        <TheatersPage
          theater={detailTheater}
          onChangeTheater={setDetailTheater}
          onLocateOnMap={handleLocateOnMap}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_flashpoints" && (
        <FlashpointsPage
          onLocateOnMap={handleLocateOnMap}
          onOpenSitRep={handleOpenSitRep}
          refresh={refresh}
        />
      )}
      {activeTab === "sitroom_news" && <OsintNewsPage refresh={refresh} />}
      {activeTab === "sitroom_video" && <VideoBriefingsPage />}
      {activeTab === "sitroom_agent" && (
        <StandardAgentWorkspace
          appId="sitroom"
          onNavigateHash={onNavigateHash}
        />
      )}
    </main>
  );
};
