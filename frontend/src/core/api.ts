import { request } from "./http";
import type { SystemSettingsResponse, SystemSettingsUpdate } from "./types";

export const coreApi = {
  getSystemSettings: () => request<SystemSettingsResponse>("/api/system/settings"),
  saveSystemSettings: (payload: SystemSettingsUpdate) =>
    request<SystemSettingsResponse>("/api/system/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
};
