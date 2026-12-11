import { request } from "../http";
import type {
  MetisActionCard,
  MetisArcadeResponse,
  MetisCaptureResponse,
  MetisChatResponse,
  MetisConfig,
  MetisConfigUpdate,
  MetisDeskTimerState,
  MetisLocalAudioResponse,
  MetisMemory,
  MetisPendingAction,
  MetisStateResponse,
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
  }) =>
    request<MetisChatResponse>("/api/metis/chat", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 90_000,
    }),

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
};
