import React from "react";

export type FolderTabDotColor = "amber" | "emerald" | "cyan" | "rose";
export type FolderTabAccent = "cyan" | "amber" | "rose" | "orange" | "violet" | "emerald";

export interface FolderTabItem {
  id: string;
  label: string;
  icon?: React.ReactNode;
  badge?: React.ReactNode;
  dotColor?: FolderTabDotColor;
  dotTitle?: string;
  title?: string;
}

const DOT_COLOR_CLASSES: Record<FolderTabDotColor, string> = {
  amber: "bg-amber-400",
  emerald: "bg-emerald-400",
  cyan: "bg-cyan-400",
  rose: "bg-rose-400",
};

const ACTIVE_ACCENT_CLASSES: Record<FolderTabAccent, string> = {
  cyan: "border-b-cyan-400 text-cyan-300",
  amber: "border-b-amber-400 text-amber-300",
  rose: "border-b-rose-400 text-rose-300",
  orange: "border-b-orange-400 text-orange-300",
  violet: "border-b-violet-400 text-violet-300",
  emerald: "border-b-emerald-400 text-emerald-300",
};

export function folderTabClass(isActive: boolean, accent: FolderTabAccent = "cyan"): string {
  return `inline-flex items-center gap-1.5 px-3.5 py-2 rounded-t-lg text-xs font-semibold border-t border-x border-b-2 -mb-px transition whitespace-nowrap ${
    isActive
      ? `bg-slate-900 border-t-slate-700/90 border-x-slate-700/90 ${ACTIVE_ACCENT_CLASSES[accent]} shadow-sm`
      : "bg-transparent border-t-transparent border-x-transparent border-b-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/45"
  }`;
}

export interface FolderTabShellProps {
  tabs: FolderTabItem[];
  activeTab: string;
  onTabChange: (id: string) => void;
  ariaLabel?: string;
  accent?: FolderTabAccent;
  topContent?: React.ReactNode;
  rightSlot?: React.ReactNode;
  sticky?: boolean;
  stickyTopClass?: string;
  className?: string;
}

export const FolderTabShell: React.FC<FolderTabShellProps> = ({
  tabs,
  activeTab,
  onTabChange,
  ariaLabel = "Workspace sections",
  accent = "cyan",
  topContent,
  rightSlot,
  sticky = false,
  stickyTopClass = "top-14",
  className = "",
}) => {
  const card = (
    <div
      className={`bg-slate-900/95 border border-slate-800 rounded-xl shadow-lg shadow-black/40 ${className}`}
    >
      {topContent}

      <div
        role="tablist"
        aria-label={ariaLabel}
        className={`px-3.5 pt-1.5 bg-slate-950/75 ${
          topContent ? "border-t border-slate-800/80 rounded-b-xl" : "rounded-xl"
        } flex flex-wrap items-end justify-between gap-2`}
      >
        <div className="flex flex-wrap items-end gap-1">
          {tabs.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                title={tab.title}
                onClick={() => onTabChange(tab.id)}
                className={folderTabClass(active, accent)}
              >
                {tab.icon}
                <span>{tab.label}</span>
                {tab.badge}
                {tab.dotColor && (
                  <span
                    className={`w-2 h-2 rounded-full ${DOT_COLOR_CLASSES[tab.dotColor]}`}
                    title={tab.dotTitle}
                  />
                )}
              </button>
            );
          })}
        </div>

        {rightSlot && (
          <div className="mb-1.5 flex flex-wrap items-center gap-2">{rightSlot}</div>
        )}
      </div>
    </div>
  );

  if (sticky) {
    return (
      <div className={`sticky ${stickyTopClass} z-[15] -mx-1 px-1 pt-1 pb-1 bg-[#0b1120]/95 backdrop-blur-md`}>
        {card}
      </div>
    );
  }

  return card;
};
