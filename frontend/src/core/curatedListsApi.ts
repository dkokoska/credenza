import { request } from "./http";

export type CuratedAppId = "watchroom" | "chef" | "sidequest";

export type CuratedMatchState =
  | "done"
  | "active"
  | "available"
  | "unmatched"
  | "skipped";

export interface CuratedListItem {
  id: number;
  list_id: number;
  rank: number;
  title: string;
  year: string;
  category: string;
  sub_type: string;
  score: number | null;
  platform_hint: string;
  note: string;
  user_status: string;
  user_rating: number | null;
  match_state: CuratedMatchState;
  match_label: string;
  matched_local_id: number | null;
  matched_meta: Record<string, unknown>;
}

export interface CuratedCategoryBreakdown {
  category: string;
  total: number;
  done: number;
  active: number;
  available: number;
}

export interface CuratedListSummary {
  id: number;
  app_id: CuratedAppId;
  slug: string;
  title: string;
  subtitle: string;
  source_name: string;
  source_url: string;
  score_label: string;
  score_max: number;
  category_label: string;
  is_builtin: boolean;
  enabled_for_advice: boolean;
  total_items: number;
  done_count: number;
  active_count: number;
  available_count: number;
  completion_pct: number;
  category_breakdown: CuratedCategoryBreakdown[];
  items: CuratedListItem[];
  created_at: string;
  updated_at: string;
}

export interface CuratedListsResponse {
  app_id: CuratedAppId;
  lists: CuratedListSummary[];
}

export const curatedListsApi = {
  getLists: (appId: CuratedAppId): Promise<CuratedListsResponse> =>
    request(`/api/curated-lists/${appId}`),

  importFromTextOrUrl: (
    appId: CuratedAppId,
    payload: {
      title?: string;
      source_name?: string;
      source_url?: string;
      raw_text?: string;
      category_label?: string;
      score_label?: string;
    }
  ): Promise<CuratedListSummary> =>
    request(`/api/curated-lists/${appId}/import-text`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  importFromImage: async (
    appId: CuratedAppId,
    file: File,
    meta?: { title?: string; source_name?: string; source_url?: string }
  ): Promise<CuratedListSummary> => {
    if (import.meta.env.VITE_DEMO_MODE === "true") {
      throw new Error("Screenshot import requires a local Credenza server with Vision AI.");
    }
    const fd = new FormData();
    fd.append("file", file);
    if (meta?.title) fd.append("title", meta.title);
    if (meta?.source_name) fd.append("source_name", meta.source_name);
    if (meta?.source_url) fd.append("source_url", meta.source_url);
    const res = await fetch(`/api/curated-lists/${appId}/import-image`, {
      method: "POST",
      body: fd,
    });
    const text = await res.text();
    const data = text ? JSON.parse(text) : {};
    if (!res.ok) throw new Error(data.detail || `Image import failed (${res.status})`);
    return data;
  },

  updateList: (
    appId: CuratedAppId,
    listId: number,
    patch: { enabled_for_advice?: boolean; title?: string }
  ): Promise<CuratedListSummary> =>
    request(`/api/curated-lists/${appId}/lists/${listId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),

  deleteList: (appId: CuratedAppId, listId: number): Promise<{ deleted: boolean; id: number }> =>
    request(`/api/curated-lists/${appId}/lists/${listId}`, { method: "DELETE" }),

  updateItem: (
    appId: CuratedAppId,
    itemId: number,
    patch: { user_status?: "" | "done" | "queued" | "skip"; user_rating?: number }
  ): Promise<CuratedListSummary> =>
    request(`/api/curated-lists/${appId}/items/${itemId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),
};
