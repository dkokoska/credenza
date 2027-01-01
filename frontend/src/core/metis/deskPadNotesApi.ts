import type { MetisDeskPadState } from "./types";

export interface MetisDeskPadNote {
  id: number;
  title: string;
  content: string;
  char_count: number;
  line_count: number;
  created_at: string;
  updated_at: string;
}

export function broadcastDeskPadNotesChanged(): void {
  if (typeof window !== "undefined") {
    try {
      window.dispatchEvent(new CustomEvent("metis-deskpad-notes-updated"));
    } catch {
      // ignore
    }
  }
  if (typeof BroadcastChannel !== "undefined") {
    try {
      const ch = new BroadcastChannel("credenza-companion");
      ch.postMessage({ type: "desk_pad_notes_changed" });
      ch.close();
    } catch {
      // ignore
    }
  }
}

async function readJson<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export const deskPadNotesApi = {
  async list(query = "", limit = 40): Promise<MetisDeskPadNote[]> {
    const qs = new URLSearchParams();
    if (query.trim()) qs.set("q", query.trim());
    if (limit !== 40) qs.set("limit", String(limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const data = await readJson<{ notes: MetisDeskPadNote[] }>(
      await fetch(`/api/metis/desk-pad/notes${suffix}`)
    );
    return Array.isArray(data.notes) ? data.notes : [];
  },

  async save(payload: {
    title?: string;
    content: string;
    note_id?: number | null;
    clear_pad?: boolean;
  }): Promise<{ ok: boolean; note: MetisDeskPadNote; pad?: MetisDeskPadState | null }> {
    const data = await readJson<{ ok: boolean; note: MetisDeskPadNote; pad?: MetisDeskPadState | null }>(
      await fetch("/api/metis/desk-pad/notes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })
    );
    broadcastDeskPadNotesChanged();
    return data;
  },

  async remove(noteId: number): Promise<void> {
    await readJson<{ ok: boolean; deleted: boolean }>(
      await fetch(`/api/metis/desk-pad/notes/${noteId}`, {
        method: "DELETE",
      })
    );
    broadcastDeskPadNotesChanged();
  },
};
