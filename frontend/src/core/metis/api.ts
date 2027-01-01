import { request } from "../http";
import type {
  DebateContinueResponse,
  DebateLaunchersResponse,
  DebateMode,
  DebateStartResponse,
  DebateTurn,
  DebateVerdict,
  DebateVerdictResponse,
  SavedDebateDetail,
  SavedDebateSummary,
  MetisActionCard,
  MetisAmbientMood,
  MetisBroadcastShowId,
  MetisCoWatchAnalyzeResponse,
  MetisMoodHeartbeatResponse,
  MetisMoodStateResponse,
  MetisShowCatalogItem,
  MetisShowEdition,
  MetisShowLatestResponse,
  MetisArcadeResponse,
  MetisCaptureResponse,
  MetisChatResponse,
  MetisConfig,
  MetisConfigUpdate,
  MetisDeskPadState,
  MetisDeskTimerState,
  MetisLocalAudioResponse,
  MetisListenPin,
  MetisMemory,
  MetisNudge,
  MetisNoonerEdition,
  MetisNoonerLatestResponse,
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
  MetisOrpheusProbeResponse,
  MetisTtsStatus,
  MetisVrmStatus,
  MnemosyneOverviewResponse,
  MetisEpisode,
  MetisDecision,
  MetisActivityEvent,
  CrossSuitePulse,
  MetisHandoff,
  MetisDream,
  MorningHuddleResponse,
  PlaybookPushbackResponse,
  MetisPocketBrief,
  MetisNightmare,
  MetisHygieneProposal,
  MetisPlaybook,
  MetisSemanticStatus,
  ZettelGraphResponse,
  ZettelInterviewDeck,
  ZettelInterviewDraft,
  ZettelInterviewSession,
  ZettelSeedResult,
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
    onEvent: (ev: MetisStreamEvent) => void,
    externalSignal?: AbortSignal
  ): Promise<MetisChatResponse> => {
    if (import.meta.env.VITE_DEMO_MODE === "true") {
      const { handleDemoMetisStream } = await import("../../demo/handlers/metis");
      return handleDemoMetisStream(payload, onEvent);
    }
    const controller = new AbortController();
    const onExternalAbort = () => controller.abort();
    if (externalSignal) {
      if (externalSignal.aborted) {
        controller.abort();
      } else {
        externalSignal.addEventListener("abort", onExternalAbort, { once: true });
      }
    }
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
        if (externalSignal?.aborted) {
          throw new DOMException("Aborted", "AbortError");
        }
        throw new Error("Request timed out");
      }
      throw err;
    } finally {
      clearTimeout(timer);
      if (externalSignal) {
        externalSignal.removeEventListener("abort", onExternalAbort);
      }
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
    entity_tags?: string;
    review_at?: string | null;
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
      entity_tags?: string;
      review_at?: string | null;
    }
  ) =>
    request<MetisMemory>(`/api/metis/memories/${memoryId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteMemory: (memoryId: number) =>
    request<{ ok: boolean }>(`/api/metis/memories/${memoryId}`, { method: "DELETE" }),

  consolidateMemories: (payload: { force?: boolean; max_messages?: number } = {}) =>
    request<{
      ok: boolean;
      examined_messages: number;
      auto_saved: number;
      staged: number;
      summary?: string;
      error?: string;
    }>("/api/metis/memories/consolidate", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  approveMemory: (
    memoryId: number,
    payload: {
      category?: string;
      title?: string;
      content?: string;
      importance?: number;
      pinned?: boolean;
      entity_tags?: string;
      review_at?: string | null;
    } = {}
  ) =>
    request<MetisMemory>(`/api/metis/memories/${memoryId}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  dismissMemory: (memoryId: number) =>
    request<MetisMemory>(`/api/metis/memories/${memoryId}/dismiss`, {
      method: "POST",
    }),

  markDecisionReviewed: (memoryId: number, nextReviewAt?: string | null) =>
    request<MetisMemory>(`/api/metis/memories/${memoryId}/reviewed`, {
      method: "POST",
      body: JSON.stringify({ next_review_at: nextReviewAt ?? null }),
    }),

  getTtsVoices: () => request<MetisTtsStatus>("/api/metis/tts/voices"),

  probeOrpheus: (url?: string) =>
    request<MetisOrpheusProbeResponse>("/api/metis/tts/orpheus/probe", {
      method: "POST",
      body: JSON.stringify({ url: url ?? null }),
    }),

  getVrmStatus: () => request<MetisVrmStatus>("/api/metis/avatar/vrm/status"),

  uploadVrm: async (file: File): Promise<MetisVrmStatus> => {
    const fd = new FormData();
    fd.append("file", file);
    const resp = await fetch("/api/metis/avatar/vrm", {
      method: "POST",
      body: fd,
    });
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`;
      try {
        const j = await resp.json();
        if (typeof j?.detail === "string" && j.detail) detail = j.detail;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    return resp.json();
  },

  deleteVrm: () =>
    request<MetisVrmStatus>("/api/metis/avatar/vrm", {
      method: "DELETE",
    }),

  synthesizeTts: async (payload: {
    text: string;
    voice?: string;
    speed?: number;
    engine?: string;
    orpheus_url?: string;
    orpheus_voice?: string;
  }): Promise<{ buffer: ArrayBuffer; engine: "orpheus" | "kokoro" | null }> => {
    const resp = await fetch("/api/metis/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`;
      try {
        const j = await resp.json();
        if (typeof j?.detail === "string" && j.detail) detail = j.detail;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    const headerEngine = (resp.headers.get("X-Metis-TTS-Engine") || "").toLowerCase();
    const engine: "orpheus" | "kokoro" | null =
      headerEngine === "orpheus" || headerEngine === "kokoro" ? headerEngine : null;
    return { buffer: await resp.arrayBuffer(), engine };
  },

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

  rateNudge: (nudgeId: number, rating: 1 | -1) =>
    request<{ ok: boolean; nudge_id: number; category: string; rating: number }>(
      `/api/metis/nudges/${nudgeId}/feedback`,
      {
        method: "POST",
        body: JSON.stringify({ rating }),
      }
    ),

  generateSpark: (flavor?: string) =>
    request<{ ok: boolean; nudge: MetisNudge | null }>(
      "/api/metis/sparks/generate",
      {
        method: "POST",
        body: JSON.stringify({ flavor: flavor ?? null }),
      }
    ),

  runBriefing: (briefType?: "morning" | "day_wrap" | "nooner") =>
    request<{ created: number; quiet_hours: boolean }>(
      `/api/metis/briefing/run${briefType ? `?brief_type=${encodeURIComponent(briefType)}` : ""}`,
      {
        method: "POST",
      }
    ),

  getNoonerLatest: () =>
    request<MetisNoonerLatestResponse>("/api/metis/nooner/latest"),

  getNoonerEdition: (editionDate: string) =>
    request<MetisNoonerEdition>(`/api/metis/nooner/${encodeURIComponent(editionDate)}`),

  generateNooner: (payload?: {
    force?: boolean;
    deliver_telegram?: boolean;
    synthesize_audio?: boolean;
  }) =>
    request<MetisNoonerLatestResponse & { edition: MetisNoonerEdition }>(
      "/api/metis/nooner/generate",
      {
        method: "POST",
        body: JSON.stringify({
          force: Boolean(payload?.force),
          deliver_telegram: Boolean(payload?.deliver_telegram),
          synthesize_audio: payload?.synthesize_audio ?? true,
        }),
      }
    ),

  getNoonerAudioUrl: (editionDate: string, chapterIndex: number | "full") =>
    `/api/metis/nooner/${encodeURIComponent(editionDate)}/audio/${encodeURIComponent(String(chapterIndex))}`,

  markNoonerPlayed: (editionDate: string) =>
    request<MetisNoonerLatestResponse & { edition: MetisNoonerEdition }>(
      `/api/metis/nooner/${encodeURIComponent(editionDate)}/played`,
      { method: "POST" }
    ),

  sendNoonerTelegram: (editionDate: string) =>
    request<{ ok: boolean; text_sent: boolean; voice_sent: boolean; edition: MetisNoonerEdition }>(
      `/api/metis/nooner/${encodeURIComponent(editionDate)}/send-telegram`,
      { method: "POST" }
    ),

  getListenStatus: () =>
    request<{ available: boolean; model: string; device: string; compute_type: string }>(
      "/api/metis/listen/status"
    ),

  transcribeListenChunk: (audioWavB64: string) =>
    request<{ text: string; duration_ms: number; model: string }>(
      "/api/metis/listen/transcribe",
      {
        method: "POST",
        body: JSON.stringify({ audio_wav_b64: audioWavB64 }),
      }
    ),

  getListenPins: (editionDate?: string) =>
    request<{ pins: MetisListenPin[] }>(
      `/api/metis/listen/pins${editionDate ? `?edition_date=${encodeURIComponent(editionDate)}` : ""}`
    ),

  pinLiveTranscript: (payload: {
    title?: string;
    source_label?: string;
    transcript: string;
    edition_date?: string;
  }) =>
    request<MetisListenPin>("/api/metis/listen/pins", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteListenPin: (pinId: number) =>
    request<{ ok: boolean }>(`/api/metis/listen/pins/${pinId}`, {
      method: "DELETE",
    }),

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

  getDebateLaunchers: () =>
    request<DebateLaunchersResponse>("/api/metis/debate/launchers"),

  startDebate: (payload: {
    mode: DebateMode;
    topic: string;
    symbol?: string;
    theater?: string;
    foil_id?: string;
    use_web_search?: boolean;
  }) =>
    request<DebateStartResponse>("/api/metis/debate/start", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  continueDebate: (payload: {
    topic: string;
    mode: DebateMode;
    foil_id?: string;
    metis_stance: string;
    opponent_stance: string;
    context_summary: string;
    history: DebateTurn[];
    user_steer?: string;
  }) =>
    request<DebateContinueResponse>("/api/metis/debate/continue", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  verdictDebate: (payload: {
    topic: string;
    mode: DebateMode;
    foil_id?: string;
    metis_stance: string;
    opponent_stance: string;
    context_summary: string;
    history: DebateTurn[];
  }) =>
    request<DebateVerdictResponse>("/api/metis/debate/verdict", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  listSavedDebates: (limit = 30) =>
    request<{ debates: SavedDebateSummary[] }>(`/api/metis/debate/saved?limit=${limit}`),

  getSavedDebate: (debateId: number) =>
    request<SavedDebateDetail>(`/api/metis/debate/saved/${debateId}`),

  saveDebate: (payload: {
    debate_id?: number | null;
    title: string;
    mode: DebateMode;
    topic: string;
    symbol?: string;
    theater?: string;
    foil_id: string;
    metis_stance: string;
    opponent_stance: string;
    turns: DebateTurn[];
    verdict?: DebateVerdict | null;
    context_summary?: string;
    sources?: string[];
    model_used?: string;
  }) =>
    request<{ debate: SavedDebateDetail }>("/api/metis/debate/saved", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteSavedDebate: (debateId: number) =>
    request<{ ok: boolean }>(`/api/metis/debate/saved/${debateId}`, {
      method: "DELETE",
    }),

  saveDebateVerdictToMemory: (payload: {
    debate_id?: number | null;
    title: string;
    topic: string;
    mode: DebateMode;
    foil_name: string;
    verdict: DebateVerdict;
  }) =>
    request<{ ok: boolean; memory: MetisMemory; debate_id: number | null }>(
      "/api/metis/debate/verdict/save-memory",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  sendDebateVerdictToTelegram: (payload: {
    debate_id?: number | null;
    title: string;
    topic: string;
    foil_name: string;
    metis_stance: string;
    opponent_stance: string;
    verdict: DebateVerdict;
  }) =>
    request<{ ok: boolean; skipped?: string; debate_id: number | null }>(
      "/api/metis/debate/verdict/send-telegram",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  getMoodState: () =>
    request<MetisMoodStateResponse>("/api/metis/mood/state"),

  selectMood: (mood: MetisAmbientMood) =>
    request<MetisMoodStateResponse>("/api/metis/mood/select", {
      method: "POST",
      body: JSON.stringify({ mood }),
    }),

  setSleep: (sleeping: boolean, untilHourEt = 7) =>
    request<{
      sleeping: boolean;
      sleep_until: string;
      ambient_mood: MetisAmbientMood;
      in_quiet_hours: boolean;
    }>("/api/metis/sleep", {
      method: "POST",
      body: JSON.stringify({ sleeping, until_hour_et: untilHourEt }),
    }),

  runMoodHeartbeat: (
    force = false,
    trackHint?: { name?: string; artists?: string; album?: string }
  ) =>
    request<MetisMoodHeartbeatResponse>("/api/metis/mood/heartbeat", {
      method: "POST",
      body: JSON.stringify(trackHint ? { force, track_hint: trackHint } : { force }),
      timeoutMs: 45_000,
    }),

  getShowCatalog: () =>
    request<{ shows: MetisShowCatalogItem[] }>("/api/metis/shows/catalog"),

  getShowLatest: (showId: Exclude<MetisBroadcastShowId, "nooner">) =>
    request<MetisShowLatestResponse>(`/api/metis/shows/${encodeURIComponent(showId)}/latest`),

  generateShow: (
    showId: Exclude<MetisBroadcastShowId, "nooner">,
    payload?: {
      foil_id?: string;
      force?: boolean;
      synthesize_audio?: boolean;
      deliver_telegram?: boolean;
    }
  ) =>
    request<MetisShowLatestResponse & { edition: MetisShowEdition }>(
      `/api/metis/shows/${encodeURIComponent(showId)}/generate`,
      {
        method: "POST",
        timeoutMs: 180_000,
        body: JSON.stringify({
          foil_id: payload?.foil_id ?? undefined,
          force: Boolean(payload?.force),
          synthesize_audio: payload?.synthesize_audio ?? true,
          deliver_telegram: Boolean(payload?.deliver_telegram),
        }),
      }
    ),

  getShowEdition: (showId: Exclude<MetisBroadcastShowId, "nooner">, editionDate: string) =>
    request<MetisShowEdition>(
      `/api/metis/shows/${encodeURIComponent(showId)}/${encodeURIComponent(editionDate)}`
    ),

  getShowAudioUrl: (
    showId: Exclude<MetisBroadcastShowId, "nooner">,
    editionDate: string,
    chapterIndex: number | "full"
  ) =>
    `/api/metis/shows/${encodeURIComponent(showId)}/${encodeURIComponent(editionDate)}/audio/${encodeURIComponent(String(chapterIndex))}`,

  markShowPlayed: (showId: Exclude<MetisBroadcastShowId, "nooner">, editionDate: string) =>
    request<MetisShowLatestResponse & { edition: MetisShowEdition }>(
      `/api/metis/shows/${encodeURIComponent(showId)}/${encodeURIComponent(editionDate)}/played`,
      { method: "POST" }
    ),

  sendShowTelegram: (showId: Exclude<MetisBroadcastShowId, "nooner">, editionDate: string) =>
    request<{ ok: boolean; text_sent: boolean; voice_sent: boolean; edition: MetisShowEdition }>(
      `/api/metis/shows/${encodeURIComponent(showId)}/${encodeURIComponent(editionDate)}/send-telegram`,
      { method: "POST", timeoutMs: 120_000 }
    ),

  analyzeCoWatch: (payload: {
    chunk_text: string;
    recent_transcript?: string;
    source_label?: string;
    seen_keys?: string[];
  }) =>
    request<MetisCoWatchAnalyzeResponse>("/api/metis/listen/cowatch-analyze", {
      method: "POST",
      timeoutMs: 40_000,
      body: JSON.stringify(payload),
    }),

  getMnemosyneOverview: () =>
    request<MnemosyneOverviewResponse>("/api/metis/mnemosyne/overview", {
      noCache: true,
    }),

  runMnemosyneCloseout: (force = true) =>
    request<{ ok: boolean; skipped?: boolean; episode?: MetisEpisode }>(
      "/api/metis/mnemosyne/closeout",
      {
        method: "POST",
        timeoutMs: 100_000,
        body: JSON.stringify({ force }),
      }
    ),

  createMnemosyneHandoff: (payload: {
    prompt: string;
    title?: string;
    engine?: "local" | "gemini";
    source_channel?: string;
  }) =>
    request<{ ok: boolean; handoff: MetisHandoff }>("/api/metis/mnemosyne/handoffs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteMnemosyneHandoff: (handoffId: number) =>
    request<{ ok: boolean }>(`/api/metis/mnemosyne/handoffs/${handoffId}`, {
      method: "DELETE",
    }),

  runMnemosyneDream: (payload?: { force?: boolean; temperature?: number }) =>
    request<{ ok: boolean; skipped?: boolean; dream?: MetisDream }>(
      "/api/metis/mnemosyne/dreams/run",
      {
        method: "POST",
        timeoutMs: 110_000,
        body: JSON.stringify({
          force: payload?.force ?? true,
          temperature: payload?.temperature ?? 1.05,
        }),
      }
    ),

  deleteMnemosyneDream: (dreamId: number) =>
    request<{ ok: boolean }>(`/api/metis/mnemosyne/dreams/${dreamId}`, {
      method: "DELETE",
    }),

  createMnemosyneDecision: (payload: {
    title: string;
    rationale?: string;
    source?: string;
    symbol?: string;
    target_price?: number | null;
    review_days?: number;
    review_at?: string;
    action_hash?: string;
  }) =>
    request<{ ok: boolean; decision: MetisDecision }>("/api/metis/mnemosyne/decisions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  resolveMnemosyneDecision: (
    decisionId: number,
    payload: {
      status?: "open" | "played_out" | "changed_mind" | "archived";
      outcome_note?: string;
      snooze_days?: number;
    }
  ) =>
    request<{ ok: boolean; decision: MetisDecision }>(
      `/api/metis/mnemosyne/decisions/${decisionId}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    ),

  deleteMnemosyneDecision: (decisionId: number) =>
    request<{ ok: boolean }>(`/api/metis/mnemosyne/decisions/${decisionId}`, {
      method: "DELETE",
    }),

  recordMnemosyneActivity: (payload: {
    app_id: string;
    kind?: string;
    title: string;
    detail?: string;
    symbol?: string;
    action_hash?: string;
  }) =>
    request<{ ok: boolean; recorded: boolean; event?: MetisActivityEvent }>(
      "/api/metis/mnemosyne/activity",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  getMnemosyneResume: () =>
    request<{
      recent_events: MetisActivityEvent[];
      due_decisions: MetisDecision[];
      cross_suite: CrossSuitePulse;
      summary_markdown: string;
    }>("/api/metis/mnemosyne/resume", { noCache: true }),

  getMnemosyneHuddle: () =>
    request<MorningHuddleResponse>("/api/metis/mnemosyne/huddle", { noCache: true }),

  checkMnemosynePushback: (payload: { text: string; symbol?: string }) =>
    request<PlaybookPushbackResponse>("/api/metis/mnemosyne/pushback", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  runMnemosyneBriefs: (force = true) =>
    request<{ ok: boolean; created: number; briefs: MetisPocketBrief[] }>(
      `/api/metis/mnemosyne/briefs/run?force=${force ? "true" : "false"}`,
      { method: "POST", timeoutMs: 120_000 }
    ),

  runMnemosyneNightmare: (force = true) =>
    request<{ ok: boolean; nightmare?: MetisNightmare }>(
      `/api/metis/mnemosyne/nightmares/run?force=${force ? "true" : "false"}`,
      { method: "POST", timeoutMs: 110_000 }
    ),

  deleteMnemosyneNightmare: (nightmareId: number) =>
    request<{ ok: boolean }>(`/api/metis/mnemosyne/nightmares/${nightmareId}`, {
      method: "DELETE",
    }),

  runMnemosyneHygiene: (force = true) =>
    request<{ ok: boolean; created: number; proposals: MetisHygieneProposal[] }>(
      `/api/metis/mnemosyne/hygiene/run?force=${force ? "true" : "false"}`,
      { method: "POST", timeoutMs: 90_000 }
    ),

  approveHygieneProposal: (proposalId: number) =>
    request<{ ok: boolean; proposal: MetisHygieneProposal }>(
      `/api/metis/mnemosyne/hygiene/${proposalId}/approve`,
      { method: "POST" }
    ),

  dismissHygieneProposal: (proposalId: number) =>
    request<{ ok: boolean; proposal: MetisHygieneProposal }>(
      `/api/metis/mnemosyne/hygiene/${proposalId}/dismiss`,
      { method: "POST" }
    ),

  reindexMnemosyneSemantics: () =>
    request<{ ok: boolean; indexed: number; links: number; status?: MetisSemanticStatus; reason?: string }>(
      "/api/metis/mnemosyne/semantic/reindex",
      { method: "POST", timeoutMs: 120_000 }
    ),

  createMnemosynePlaybook: (payload: {
    name: string;
    steps_markdown: string;
    description?: string;
    engine?: "local" | "gemini";
  }) =>
    request<{ ok: boolean; playbook: MetisPlaybook }>("/api/metis/mnemosyne/playbooks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteMnemosynePlaybook: (playbookId: number) =>
    request<{ ok: boolean }>(`/api/metis/mnemosyne/playbooks/${playbookId}`, {
      method: "DELETE",
    }),

  runMnemosynePlaybook: (slug: string, payload?: { target?: string; engine?: "local" | "gemini" }) =>
    request<{ ok: boolean; playbook: MetisPlaybook; handoff: MetisHandoff }>(
      `/api/metis/mnemosyne/playbooks/${encodeURIComponent(slug)}/run`,
      { method: "POST", body: JSON.stringify(payload || {}) }
    ),

  voteMnemosynePlaybook: (playbookId: number, direction: "up" | "down") =>
    request<{ ok: boolean; playbook: MetisPlaybook }>(
      `/api/metis/mnemosyne/playbooks/${playbookId}/vote`,
      { method: "POST", body: JSON.stringify({ direction }) }
    ),

  syncMnemosyneVault: () =>
    request<{ ok: boolean; vault_dir: string; files_written: number; synced_at?: string; error?: string }>(
      "/api/metis/mnemosyne/vault/sync",
      { method: "POST" }
    ),

  getMemoryHistory: (memoryId: number) =>
    request<{ history: MetisMemory[] }>(`/api/metis/mnemosyne/memories/${memoryId}/history`),

  getZettelGraph: () =>
    request<ZettelGraphResponse>("/api/metis/mnemosyne/zettel/graph"),

  classifyZettelLinks: (limit = 15) =>
    request<{ ok: boolean; classified: number; examined?: number; model_used?: string; note?: string }>(
      `/api/metis/mnemosyne/zettel/links/classify?limit=${limit}`,
      { method: "POST", timeoutMs: 120_000 }
    ),

  seedZettels: (source: "alpha" | "clips" | "debates" | "cogworks") =>
    request<ZettelSeedResult>("/api/metis/mnemosyne/zettel/seed", {
      method: "POST",
      body: JSON.stringify({ source }),
      timeoutMs: 120_000,
    }),

  getZettelInterviewDecks: () =>
    request<{ decks: ZettelInterviewDeck[] }>("/api/metis/mnemosyne/zettel/interview/decks"),

  startZettelInterview: (payload: { deck: string; topic?: string; bridge_ids?: number[] }) =>
    request<{ ok: boolean; interview: ZettelInterviewSession }>(
      "/api/metis/mnemosyne/zettel/interview/start",
      { method: "POST", body: JSON.stringify(payload), timeoutMs: 90_000 }
    ),

  replyZettelInterview: (interviewId: number, payload: { answer: string; add_round?: boolean }) =>
    request<{ ok: boolean; interview: ZettelInterviewSession }>(
      `/api/metis/mnemosyne/zettel/interview/${interviewId}/reply`,
      { method: "POST", body: JSON.stringify(payload), timeoutMs: 120_000 }
    ),

  extractZettelInterview: (interviewId: number) =>
    request<{ ok: boolean; interview: ZettelInterviewSession }>(
      `/api/metis/mnemosyne/zettel/interview/${interviewId}/extract`,
      { method: "POST", timeoutMs: 120_000 }
    ),

  commitZettelDrafts: (interviewId: number, drafts: ZettelInterviewDraft[]) =>
    request<{
      ok: boolean;
      saved_memories: MetisMemory[];
      links_created: number;
      interview: ZettelInterviewSession;
    }>(`/api/metis/mnemosyne/zettel/interview/${interviewId}/commit`, {
      method: "POST",
      body: JSON.stringify({ drafts }),
      timeoutMs: 60_000,
    }),
};
