import React, { useEffect, useState } from "react";
import { Film, Newspaper } from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import type { SubscriptionItem, TvDeviceItem } from "../types";
import { NewsPage } from "./NewsPage";
import { TrailersPage } from "./TrailersPage";

interface Props {
  subscriptions: SubscriptionItem[];
  activeTv: TvDeviceItem | null;
  initialSubTab?: "trailers" | "news";
}

export const TrailersAndNewsPage: React.FC<Props> = ({
  subscriptions,
  activeTv,
  initialSubTab = "trailers",
}) => {
  const [subTab, setSubTab] = useState<"trailers" | "news">(initialSubTab);

  useEffect(() => {
    setSubTab(initialSubTab);
  }, [initialSubTab]);

  return (
    <div className="space-y-4">
      <FolderTabShell
        ariaLabel="Trailers and entertainment news"
        activeTab={subTab}
        accent="violet"
        onTabChange={(id) => setSubTab(id === "news" ? "news" : "trailers")}
        tabs={[
          {
            id: "trailers",
            label: "Trailers",
            icon: <Film className="w-3.5 h-3.5" />,
          },
          {
            id: "news",
            label: "Ent. News",
            icon: <Newspaper className="w-3.5 h-3.5" />,
          },
        ]}
      />

      {subTab === "trailers" ? (
        <TrailersPage subscriptions={subscriptions} activeTv={activeTv} />
      ) : (
        <NewsPage subscriptions={subscriptions} />
      )}
    </div>
  );
};
