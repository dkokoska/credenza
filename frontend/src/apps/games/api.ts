import { request } from "../../core/http";
import type {
  AiJudgeEntry,
  AiJudgeResponse,
  BotPlayResponse,
  CustomPuzzleSummary,
  GameHistoryEntry,
  GamesStatusResponse,
  GameType,
  ProjectedRoom,
  RoomSummary,
  ScoreboardSummary,
} from "./types";

export const gamesApi = {
  getStatus: () => request<GamesStatusResponse>("/api/games/status"),

  listRooms: () => request<{ rooms: RoomSummary[] }>("/api/games/rooms"),

  createRoom: (payload: {
    game_type: GameType;
    mode?: string;
    difficulty?: string;
    player_id: string;
    player_name: string;
    options?: Record<string, unknown>;
  }) =>
    request<{ room: ProjectedRoom }>("/api/games/rooms", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getRoom: (roomCode: string, playerId: string) =>
    request<{ room: ProjectedRoom }>(
      `/api/games/rooms/${encodeURIComponent(roomCode)}?player_id=${encodeURIComponent(playerId)}`
    ),

  joinRoom: (roomCode: string, payload: { player_id: string; player_name: string }) =>
    request<{ room: ProjectedRoom }>(
      `/api/games/rooms/${encodeURIComponent(roomCode)}/join`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  sendAction: (
    roomCode: string,
    payload: {
      player_id: string;
      player_name?: string;
      action: string;
      payload?: Record<string, unknown>;
    }
  ) =>
    request<{ room: ProjectedRoom }>(
      `/api/games/rooms/${encodeURIComponent(roomCode)}/action`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  deleteRoom: (roomCode: string) =>
    request<{ deleted: boolean; room_code: string }>(
      `/api/games/rooms/${encodeURIComponent(roomCode)}`,
      { method: "DELETE" }
    ),

  leaveRoom: (roomCode: string, playerId: string) =>
    request<{ left: boolean }>(
      `/api/games/rooms/${encodeURIComponent(roomCode)}/leave`,
      {
        method: "POST",
        body: JSON.stringify({ player_id: playerId }),
      }
    ),

  generateTheme: (payload: {
    game_type: string;
    theme: string;
    size?: string;
    difficulty?: string;
    include_picture?: boolean;
    picture_query?: string;
    hide_caption?: boolean;
    image_base64?: string | null;
  }) =>
    request<{ custom_puzzle: CustomPuzzleSummary & { puzzle: unknown } }>(
      "/api/games/ai/theme",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  botPlay: (
    roomCode: string,
    payload: { player_id?: string; difficulty?: "casual" | "sharp" }
  ) =>
    request<BotPlayResponse>(`/api/games/rooms/${encodeURIComponent(roomCode)}/bot-play`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  judgeRound: (payload: { prompt: string; entries: AiJudgeEntry[] }) =>
    request<AiJudgeResponse>("/api/games/ai/judge", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listCustomPuzzles: (gameType?: string) =>
    request<{ custom_puzzles: CustomPuzzleSummary[] }>(
      gameType
        ? `/api/games/custom-puzzles?game_type=${encodeURIComponent(gameType)}`
        : "/api/games/custom-puzzles"
    ),

  deleteCustomPuzzle: (puzzleId: number) =>
    request<{ deleted: boolean }>(`/api/games/custom-puzzles/${puzzleId}`, {
      method: "DELETE",
    }),

  getHistory: () =>
    request<{ summary: ScoreboardSummary; history: GameHistoryEntry[] }>(
      "/api/games/history"
    ),

  deleteHistoryEntry: (historyId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/games/history/${historyId}`, {
      method: "DELETE",
    }),
};

export function buildRoomWsUrl(
  roomCode: string,
  playerId: string,
  playerName: string
): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/api/games/ws/${encodeURIComponent(
    roomCode.toUpperCase()
  )}?player_id=${encodeURIComponent(playerId)}&name=${encodeURIComponent(playerName)}`;
}
