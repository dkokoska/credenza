import React, { useCallback, useEffect, useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { serviceBadgeCls, watchroomApi } from "./api";
import { TitleDetailModal } from "./components/TitleDetailModal";
import { DiscoverPage } from "./pages/DiscoverPage";
import { FireTvRemotePage } from "./pages/FireTvRemotePage";
import { NewsPage } from "./pages/NewsPage";
import { QueuePage } from "./pages/QueuePage";
import { SportsPage } from "./pages/SportsPage";
import { TrailersPage } from "./pages/TrailersPage";
import { useWatchRoomTvDevices } from "./tvStore";
import type { SubscriptionItem } from "./types";

export const WatchRoomApp: React.FC<AppShellProps> = ({ activeTab, onNavigateHash }) => {
  const [subscriptions, setSubscriptions] = useState<SubscriptionItem[]>([]);
  const { devices, activeTv, selectDevice, refreshDevices } = useWatchRoomTvDevices(true);
  const [showSubDrawer, setShowSubDrawer] = useState(false);
  const [queueRevision, setQueueRevision] = useState(0);
  const [modalTarget, setModalTarget] = useState<{
    source: string;
    mediaType: string;
    externalId: string;
  } | null>(null);

  const loadSubscriptions = useCallback(async () => {
    try {
      const subs = await watchroomApi.getSubscriptions();
      setSubscriptions(subs);
    } catch {
      // non-fatal
    }
  }, []);

  useEffect(() => {
    void loadSubscriptions();
  }, [loadSubscriptions]);

  const handleToggleSubscription = async (sub: SubscriptionItem) => {
    await watchroomApi.toggleSubscription(sub.service_id, !sub.enabled);
    await loadSubscriptions();
  };

  const handleOpenTitle = useCallback((source: string, mediaType: string, externalId: string) => {
    setModalTarget({ source, mediaType, externalId });
  }, []);

  const handleQueueChanged = useCallback(() => {
    setQueueRevision((r) => r + 1);
  }, []);

  const enabledCount = subscriptions.filter((s) => s.enabled).length;

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto flex flex-col gap-5">
      <div className="flex-1 space-y-4">
        {activeTab === "watchroom_discover" && (
          <DiscoverPage
            subscriptions={subscriptions}
            activeTv={activeTv}
            queueRevision={queueRevision}
            onOpenTitle={handleOpenTitle}
            onQueueChanged={handleQueueChanged}
            onNavigateHash={onNavigateHash}
          />
        )}
        {activeTab === "watchroom_sports" && (
          <SportsPage
            subscriptions={subscriptions}
            activeTv={activeTv}
            queueRevision={queueRevision}
            onQueueChanged={handleQueueChanged}
          />
        )}
        {activeTab === "watchroom_queue" && (
          <QueuePage
            subscriptions={subscriptions}
            activeTv={activeTv}
            queueRevision={queueRevision}
            onOpenTitle={handleOpenTitle}
            onQueueChanged={handleQueueChanged}
          />
        )}
        {activeTab === "watchroom_trailers" && (
          <TrailersPage subscriptions={subscriptions} activeTv={activeTv} />
        )}
        {activeTab === "watchroom_news" && <NewsPage subscriptions={subscriptions} />}
        {activeTab === "watchroom_agent" && (
          <StandardAgentWorkspace
            appId="watchroom"
            onNavigateHash={onNavigateHash}
            onDataMutated={handleQueueChanged}
          />
        )}
        {activeTab === "watchroom_tv" && (
          <FireTvRemotePage
            subscriptions={subscriptions}
            devices={devices}
            activeTv={activeTv}
            onSelectTv={selectDevice}
            onDevicesChanged={refreshDevices}
          />
        )}
      </div>

      {/* Persistent Footer Subscription Bar */}
      <footer className="mt-auto bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mr-1">
              Active Subs ({enabledCount}/{subscriptions.length || 12}):
            </span>
            {subscriptions
              .filter((s) => s.enabled)
              .map((s) => (
                <span
                  key={s.service_id}
                  className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${serviceBadgeCls(
                    s.service_id
                  )}`}
                >
                  {s.name}
                </span>
              ))}
          </div>

          <button
            type="button"
            onClick={() => setShowSubDrawer((v) => !v)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300"
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            Manage Subs
          </button>
        </div>

        {showSubDrawer && (
          <div className="pt-2 border-t border-slate-800 flex flex-wrap gap-2">
            {subscriptions.map((sub) => (
              <label
                key={sub.service_id}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900/70 border border-slate-800 text-xs text-slate-200 cursor-pointer"
              >
                <input
                  type="checkbox"
                  checked={sub.enabled}
                  onChange={() => void handleToggleSubscription(sub)}
                  className="rounded border-slate-700 bg-slate-950"
                />
                <span>{sub.name}</span>
              </label>
            ))}
          </div>
        )}
      </footer>

      <TitleDetailModal
        target={modalTarget}
        activeTv={activeTv}
        onClose={() => setModalTarget(null)}
        onOpenTitle={handleOpenTitle}
        onQueueChanged={handleQueueChanged}
      />
    </main>
  );
};
