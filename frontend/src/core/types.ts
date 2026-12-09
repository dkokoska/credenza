import type React from "react";

export type AppId = "stocks" | "essays" | "baseball" | "sitroom" | "watchroom" | "trips" | "games";

export interface AppNavItem {
  id: string;
  label: string;
  hash: string;
  icon: React.ReactNode;
}

export interface AppShellProps {
  activeTab: string;
  hash: string;
  onNavigateHash: (hash: string) => void;
}

export interface AppManifest {
  id: AppId;
  name: string;
  subtitle: string;
  pageTitle: string;
  badgeCls: string;
  activeNavCls: string;
  icon: React.ReactNode;
  defaultTab: string;
  defaultHash: string;
  navItems: AppNavItem[];
  matchHash: (cleanHash: string) => string | null;
  Component: React.LazyExoticComponent<React.ComponentType<AppShellProps>>;
}

export interface RegisteredAppMeta {
  id: string;
  name: string;
  subtitle: string;
  description: string;
  default_enabled: boolean;
}

export interface RegisteredJobMeta {
  id: string;
  app_id: string;
  name: string;
  description: string;
  default_enabled: boolean;
}

export interface GeminiModelMeta {
  id: string;
  label: string;
  tier: string;
  description: string;
}

export interface SystemSettingsResponse {
  gemini_api_key: string;
  gemini_api_key_configured?: boolean;
  gemini_api_key_masked?: string;
  gemini_model?: string;
  gemini_live_model?: string;
  available_gemini_models?: GeminiModelMeta[];
  available_gemini_live_models?: GeminiModelMeta[];
  tmdb_api_key?: string;
  tmdb_api_key_configured?: boolean;
  tmdb_api_key_masked?: string;
  google_places_api_key?: string;
  google_places_api_key_configured?: boolean;
  google_places_api_key_masked?: string;
  ticketmaster_api_key?: string;
  ticketmaster_api_key_configured?: boolean;
  ticketmaster_api_key_masked?: string;
  home_city?: string;
  home_airport?: string;
  enabled_apps: Record<string, boolean>;
  background_jobs: Record<string, boolean>;
  registered_apps: RegisteredAppMeta[];
  registered_jobs: RegisteredJobMeta[];
}

export interface SystemSettingsUpdate {
  gemini_api_key?: string;
  clear_gemini_api_key?: boolean;
  gemini_model?: string;
  gemini_live_model?: string;
  tmdb_api_key?: string;
  clear_tmdb_api_key?: boolean;
  google_places_api_key?: string;
  clear_google_places_api_key?: boolean;
  ticketmaster_api_key?: string;
  clear_ticketmaster_api_key?: boolean;
  home_city?: string;
  home_airport?: string;
  enabled_apps?: Record<string, boolean>;
  background_jobs?: Record<string, boolean>;
}
