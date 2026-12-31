import type React from "react";
import type { AppManifest, DailyBriefingResponse } from "./types";

export interface StandaloneRouteSpec {
  hash: string;
  loadingLabel: string;
  Component: React.LazyExoticComponent<
    React.ComponentType<{ onNavigateHash: (hash: string) => void }>
  >;
}

export interface PluginQuickAction {
  id: string;
  title: string;
  subtitle: string;
  badge: string;
  hash: string;
  icon?: React.ReactNode;
}

export interface SuiteAppPlugin {
  id: string;
  manifest: AppManifest;
  standaloneRoutes?: StandaloneRouteSpec[];
  quickActions?: PluginQuickAction[];
  readOnlyPostPrefixes?: string[];
  apiSegment?: string;
  getBriefingFallbackHeadline?: (
    data: DailyBriefingResponse,
    fmtMoney: (v?: number | null, digits?: number) => string
  ) => string | null;
  getBriefingNarrativeBit?: (
    data: DailyBriefingResponse,
    fmtMoney: (v?: number | null, digits?: number) => string
  ) => string | null;
  getBriefingTickerMetric?: (
    data: DailyBriefingResponse
  ) => { label: string; value: string | number } | null;
  BriefingSection?: React.ComponentType<{
    data: DailyBriefingResponse;
    onNavigateHash: (hash: string) => void;
    fmtMoney: (v?: number | null, digits?: number) => string;
  }>;
}

const pluginModules = import.meta.glob<{ suitePlugin?: SuiteAppPlugin }>(
  "../apps/*/plugin.tsx",
  { eager: true }
);

export const OPTIONAL_APP_PLUGINS: SuiteAppPlugin[] = Object.entries(pluginModules)
  .sort(([a], [b]) => a.localeCompare(b))
  .map(([, mod]) => mod.suitePlugin)
  .filter((plugin): plugin is SuiteAppPlugin => Boolean(plugin && plugin.manifest));
