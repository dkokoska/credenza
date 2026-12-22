import React, { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, SlidersHorizontal, Tv } from "lucide-react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { serviceBadgeCls, watchroomApi } from "./api";
import { TitleDetailModal } from "./components/TitleDetailModal";
import { DiscoverPage } from "./pages/DiscoverPage";
import { FireTvRemotePage } from "./pages/FireTvRemotePage";
import { QueuePage } from "./pages/QueuePage";
import { SportsPage } from "./pages/SportsPage";
import { TrailersAndNewsPage } from "./pages/TrailersAndNewsPage";
import { useWatchRoomTvDevices } from "./tvStore";
import type { SubscriptionItem } from "./types";

export const WatchRoomApp: React.FC<AppShellProps> = ({ activeTab, onNavigateHash }) => {
  const [subscriptions, setSubscriptions] = useState<SubscriptionItem[]>([]);
  const { devices, activeTv, selectDevice, refreshDevices } = useWatchRoomTvDevices(true);
  const [showSubPopover, setShowSubPopover] = useState(false);
  const [queueRevision, setQueueRevision] = useState(0);
  const [modalTarget, setModalTarget] = useState<{
    source: string;
    mediaType: string;
    externalId: string;
  } | null>(null);
  const popoverRef = useRef<HTMLDivElement | null>(null);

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

  useEffect(() => {
    if (!showSubPopover) return;
    const onDocDown = (e: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(e.target as Node)) {
        setShowSubPopover(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowSubPopover(false);
    };
    document.addEventListener("mousedown", onDocDown);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [showSubPopover]);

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

  const enabledSubs = subscriptions.filter((s) => s.enabled);
  const isLegacyNews =
    activeTab === "watchroom_news" ||
    (typeof window !== "undefined" && window.location.hash.includes("/watchroom/news"));

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto flex flex-col gap-3.5">
      {/* Slim Top Utility Strip (Active TV + Subs Popover) */}
      <div className="flex flex-wrap items-center justify-end gap-2 text-xs">
        {activeTv && (
          <button
            type="button"
            onClick={() => onNavigateHash("#/watchroom/tv")}
            title="Active living room TV target"
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-800 text-[11px] text-cyan-300 transition"
          >
            <Tv className="w-3 h-3 shrink-0" />
            <span className="truncate max-w-[140px]">{activeTv.name}</span>
          </button>
        )}

        <div ref={popoverRef} className="relative">
          <button
            type="button"
            onClick={() => setShowSubPopover((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-medium transition ${
              showSubPopover
                ? "bg-violet-500/20 border-violet-500/50 text-violet-200"
                : "bg-slate-900/80 hover:bg-slate-800 border-slate-700/80 text-slate-200"
            }`}
          >
            <SlidersHorizontal className="w-3 h-3 text-violet-300" />
            <span>
              Subs ({enabledSubs.length}/{subscriptions.length || 12})
            </span>
            <ChevronDown className="w-3 h-3 text-slate-400" />
          </button>

          {showSubPopover && (
            <div className="absolute right-0 mt-1.5 z-30 w-[min(92vw,360px)] rounded-xl bg-[#0d1424] border border-slate-700/90 shadow-2xl shadow-black/75 p-3 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
                  Active Subscriptions
                </span>
                <span className="text-[10px] text-slate-500 tabular-nums">
                  {enabledSubs.length} enabled
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {subscriptions.map((sub) => (
                  <button
                    key={sub.service_id}
                    type="button"
                    onClick={() => void handleToggleSubscription(sub)}
                    className={`px-2 py-1 rounded-md border text-[11px] font-medium transition ${
                      sub.enabled
                        ? serviceBadgeCls(sub.service_id)
                        : "bg-slate-950 border-slate-800 text-slate-500 hover:text-slate-300"
                    }`}
                  >
                    {sub.enabled ? "✓ " : "+ "}
                    {sub.name}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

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
        {(activeTab === "watchroom_trailers" || activeTab === "watchroom_news") && (
          <TrailersAndNewsPage
            subscriptions={subscriptions}
            activeTv={activeTv}
            initialSubTab={isLegacyNews ? "news" : "trailers"}
          />
        )}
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
