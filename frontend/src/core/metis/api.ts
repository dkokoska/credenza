import { request } from "../http";
import type {
  MetisActionCard,
  MetisArcadeResponse,
  MetisCaptureResponse,
  MetisChatResponse,
  MetisConfig,
  MetisConfigUpdate,
  MetisDeskPadState,
  MetisDeskTimerState,
  MetisLocalAudioResponse,
  MetisMemory,
  MetisPendingAction,
  MetisPhrase,
  MetisReplyStyle,
  MetisSpeedMode,
  MetisStateResponse,
  MetisStreamEvent,
  MetisTask,
  MetisTaskRollupSummary,
  MetisThreadMessage,
  MetisThreadSummary,
  MetisToolStep,
} from "./types";

export const metisApi = {
  getState: (afterCmdSeq = 0) =>
    request<MetisStateResponse>(`/api/metis/state?after_cmd_seq=${Math.max(0, Math.floor(afterCmdSeq))}`),

  getConfig: () => request<MetisConfig>("/api/metis/config"),

  saveConfig: (payload: MetisConfigUpdate) =>
    request<MetisConfig>("/api/metis/config", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  chat: (payload: {
    message: string;
    thread_id?: number | null;
    channel?: string;
    active_context?: Record<string, unknown>;
    screen_image_b64?: string | null;
    nudge_id?: number | null;
    speed_mode?: MetisSpeedMode;
    reply_style?: MetisReplyStyle;
  }) =>
    request<MetisChatResponse>("/api/metis/chat", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 90_000,
    }),

  chatStream: async (
    payload: {
      message: string;
      thread_id?: number | null;
      channel?: string;
      active_context?: Record<string, unknown>;
      screen_image_b64?: string | null;
      nudge_id?: number | null;
      speed_mode?: MetisSpeedMode;
      reply_style?: MetisReplyStyle;
    },
    onEvent: (ev: MetisStreamEvent) => void
  ): Promise<MetisChatResponse> => {
    if (import.meta.env.VITE_DEMO_MODE === "true") {
      const { handleDemoMetisStream } = await import("../../demo/handlers/metis");
      return handleDemoMetisStream(payload, onEvent);
    }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 120_000);
    try {
      const resp = await fetch("/api/metis/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      if (!resp.ok || !resp.body) {
        let detail = `HTTP ${resp.status}`;
        try {
          const j = await resp.json();
          if (typeof j?.detail === "string" && j.detail) detail = j.detail;
        } catch {
          // ignore
        }
        throw new Error(detail);
      }
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let finalPayload: MetisChatResponse | null = null;

      const dispatchRawEvent = (rawBlock: string) => {
        const lines = rawBlock.split(/\r?\n/);
        let eventName = "message";
        const dataLines: string[] = [];
        for (const line of lines) {
          if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trim());
          }
        }
        if (dataLines.length === 0) return;
        let parsed: unknown = {};
        try {
          parsed = JSON.parse(dataLines.join("\n"));
        } catch {
          return;
        }
        if (eventName === "error") {
          const detailVal =
            parsed && typeof parsed === "object" && "detail" in parsed
              ? String((parsed as { detail?: unknown }).detail ?? "").trim()
              : "";
          throw new Error(detailVal || "Stream failed");
        }
        if (eventName === "done") {
          finalPayload = parsed as MetisChatResponse;
        }
        if (
          eventName === "status" ||
          eventName === "tool_done" ||
          eventName === "delta" ||
          eventName === "done"
        ) {
          onEvent({ event: eventName, data: parsed });
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let sepIdx = buffer.indexOf("\n\n");
        while (sepIdx !== -1) {
          const block = buffer.slice(0, sepIdx);
          buffer = buffer.slice(sepIdx + 2);
          if (block.trim()) dispatchRawEvent(block);
          sepIdx = buffer.indexOf("\n\n");
        }
      }
      if (buffer.trim()) {
        dispatchRawEvent(buffer);
      }
      if (!finalPayload) {
        throw new Error("Stream ended before completion.");
      }
      return finalPayload;
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        throw new Error("Request timed out");
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
  },

  capture: (payload: {
    target: "memory" | "stock_notes";
    content: string;
    title?: string;
    category?: string;
    symbol?: string;
  }) =>
    request<MetisCaptureResponse>("/api/metis/capture", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  sendLocalAudio: (payload: {
    audio_wav_b64: string;
    mode: "chat" | "memo";
    thread_id?: number | null;
    channel?: string;
    active_context?: Record<string, unknown>;
    category?: string;
    speed_mode?: MetisSpeedMode;
  }) =>
    request<MetisLocalAudioResponse>("/api/metis/local-audio", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  listThreads: () => request<{ threads: MetisThreadSummary[] }>("/api/metis/threads"),

  getThread: (threadId: number) =>
    request<{ thread: MetisThreadSummary; messages: MetisThreadMessage[] }>(`/api/metis/threads/${threadId}`),

  deleteThread: (threadId: number) =>
    request<{ ok: boolean }>(`/api/metis/threads/${threadId}`, { method: "DELETE" }),

  saveLiveTranscript: (payload: {
    thread_id?: number | null;
    title?: string;
    model?: string;
    turns: Array<{ role: "user" | "assistant"; text: string }>;
    tool_steps?: MetisToolStep[];
    cards?: MetisActionCard[];
  }) =>
    request<{ thread_id: number; message_id: number }>("/api/live/save-transcript", {
      method: "POST",
      body: JSON.stringify({ app: "metis", ...payload }),
    }),

  createMemory: (payload: {
    category: string;
    title: string;
    content: string;
    importance?: number;
    pinned?: boolean;
  }) =>
    request<MetisMemory>("/api/metis/memories", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateMemory: (
    memoryId: number,
    payload: {
      category?: string;
      title?: string;
      content?: string;
      importance?: number;
      pinned?: boolean;
    }
  ) =>
    request<MetisMemory>(`/api/metis/memories/${memoryId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteMemory: (memoryId: number) =>
    request<{ ok: boolean }>(`/api/metis/memories/${memoryId}`, { method: "DELETE" }),

  resolveAction: (actionId: number, approve: boolean) =>
    request<MetisPendingAction>(`/api/metis/actions/${actionId}/resolve`, {
      method: "POST",
      body: JSON.stringify({ approve }),
    }),

  markNudgesRead: (nudgeIds?: number[]) =>
    request<{ ok: boolean; marked: number }>("/api/metis/nudges/read", {
      method: "POST",
      body: JSON.stringify({ nudge_ids: nudgeIds ?? null }),
    }),

  dismissNudges: (payload?: { nudge_ids?: number[] | null; read_only?: boolean }) =>
    request<{ ok: boolean; dismissed: number }>("/api/metis/nudges/dismiss", {
      method: "POST",
      body: JSON.stringify({
        nudge_ids: payload?.nudge_ids ?? null,
        read_only: Boolean(payload?.read_only),
      }),
    }),

  runBriefing: (briefType?: "morning" | "day_wrap") =>
    request<{ created: number; quiet_hours: boolean }>(
      `/api/metis/briefing/run${briefType ? `?brief_type=${encodeURIComponent(briefType)}` : ""}`,
      {
        method: "POST",
      }
    ),

  arcadeAction: (payload: {
    action: "start" | "respond" | "hint" | "status" | "end";
    mode?: string;
    topic?: string;
    user_input?: string;
  }) =>
    request<MetisArcadeResponse>("/api/metis/arcade/action", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getGmailAuthUrl: () =>
    request<{ auth_url: string; redirect_uri: string; state: string }>("/api/metis/gmail/auth-url"),

  testGmail: () =>
    request<{ ok: boolean; mode: string; gmail_address: string; sample_count: number }>("/api/metis/gmail/test", {
      method: "POST",
    }),

  disconnectGmail: () =>
    request<MetisConfig>("/api/metis/gmail/disconnect", {
      method: "POST",
    }),

  probeTelegram: (botToken?: string) =>
    request<{ ok: boolean; username: string; first_name: string }>("/api/metis/telegram/probe", {
      method: "POST",
      body: JSON.stringify({ bot_token: botToken || null }),
    }),

  pairTelegram: () =>
    request<{ ok: boolean; chat_id: string; chat_label: string }>("/api/metis/telegram/pair", {
      method: "POST",
    }),

  testTelegram: (message?: string) =>
    request<{ ok: boolean; sent_chunks: number }>("/api/metis/telegram/test", {
      method: "POST",
      body: JSON.stringify({ message: message || "Metis test ping from Credenza!" }),
    }),

  getTimer: () => request<MetisDeskTimerState>("/api/metis/timer"),

  controlTimer: (payload: {
    action: string;
    minutes?: number;
    seconds?: number;
    label?: string;
    muted?: boolean;
    emit_ui_command?: boolean;
  }) =>
    request<{ ok: boolean; timer: MetisDeskTimerState }>("/api/metis/timer", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getDeskPad: () => request<MetisDeskPadState>("/api/metis/desk-pad"),

  manageDeskPad: (payload: {
    action: "read" | "replace" | "append" | "prepend" | "clear";
    content?: string;
    updated_by?: string;
    emit_ui_command?: boolean;
  }) =>
    request<{ ok: boolean; pad: MetisDeskPadState }>("/api/metis/desk-pad", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  snoozeNudge: (nudgeId: number, presetOrDue = "1h") =>
    request<{ ok: boolean; nudge_id: number; task: MetisTask }>(`/api/metis/nudges/${nudgeId}/snooze`, {
      method: "POST",
      body: JSON.stringify({ preset_or_due: presetOrDue }),
    }),

  listPhrases: (appScope?: string) =>
    request<{ phrases: MetisPhrase[] }>(
      `/api/metis/phrases${appScope ? `?app_scope=${encodeURIComponent(appScope)}` : ""}`
    ),

  createPhrase: (payload: { label: string; prompt: string; app_scope?: string; sort_order?: number }) =>
    request<{ phrase: MetisPhrase }>("/api/metis/phrases", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updatePhrase: (
    phraseId: number,
    payload: { label?: string; prompt?: string; app_scope?: string; sort_order?: number }
  ) =>
    request<{ phrase: MetisPhrase }>(`/api/metis/phrases/${phraseId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deletePhrase: (phraseId: number) =>
    request<{ ok: boolean }>(`/api/metis/phrases/${phraseId}`, {
      method: "DELETE",
    }),

  listTasks: (status: "open" | "done" | "all" = "all", limit = 80, appTag?: string) =>
    request<{ tasks: MetisTask[]; summary: MetisTaskRollupSummary }>(
      `/api/metis/tasks?status=${encodeURIComponent(status)}&limit=${limit}${
        appTag ? `&app_tag=${encodeURIComponent(appTag)}` : ""
      }`
    ),

  createTask: (payload: {
    title: string;
    notes?: string;
    due_at?: string | null;
    priority?: number;
    app_tag?: string;
    recurrence?: string;
    pinned_today?: boolean;
    source?: string;
  }) =>
    request<{ task: MetisTask }>("/api/metis/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateTask: (
    taskId: number,
    payload: {
      title?: string;
      notes?: string;
      status?: "open" | "done" | string;
      due_at?: string | null;
      clear_due_at?: boolean;
      priority?: number;
      app_tag?: string;
      recurrence?: string;
      pinned_today?: boolean;
    }
  ) =>
    request<{ task: MetisTask }>(`/api/metis/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  snoozeTask: (taskId: number, presetOrDue = "1h") =>
    request<{ task: MetisTask }>(`/api/metis/tasks/${taskId}/snooze`, {
      method: "POST",
      body: JSON.stringify({ preset_or_due: presetOrDue }),
    }),

  bulkTriageTasks: (action: "clear_done" | "defer_overdue") =>
    request<{ action: string; affected: number; tasks: MetisTask[] }>("/api/metis/tasks/bulk", {
      method: "POST",
      body: JSON.stringify({ action }),
    }),

  deleteTask: (taskId: number) =>
    request<{ ok: boolean }>(`/api/metis/tasks/${taskId}`, {
      method: "DELETE",
    }),
};
