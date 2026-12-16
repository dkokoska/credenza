import { useCallback, useEffect, useRef, useState } from "react";
import { buildRoomWsUrl, gamesApi } from "../api";
import type { ProjectedRoom } from "../types";

const PLAYER_ID_KEY = "gameroom_player_id";
const PLAYER_NAME_KEY = "gameroom_player_name";
const ACTIVE_ROOM_KEY = "gameroom_active_room";

function getOrCreatePlayerId(): string {
  try {
    const existing = localStorage.getItem(PLAYER_ID_KEY);
    if (existing && existing.trim()) return existing;
    const generated = `dev_${Math.random().toString(36).slice(2, 10)}`;
    localStorage.setItem(PLAYER_ID_KEY, generated);
    return generated;
  } catch {
    return `dev_${Math.random().toString(36).slice(2, 10)}`;
  }
}

export function getSavedPlayerName(): string {
  try {
    return localStorage.getItem(PLAYER_NAME_KEY) || "Couch Player";
  } catch {
    return "Couch Player";
  }
}

export function savePlayerName(name: string): string {
  const clean = name.trim().slice(0, 28) || "Couch Player";
  try {
    localStorage.setItem(PLAYER_NAME_KEY, clean);
  } catch {
    // ignore storage failures
  }
  return clean;
}

export function getSavedActiveRoom(): string | null {
  try {
    return localStorage.getItem(ACTIVE_ROOM_KEY);
  } catch {
    return null;
  }
}

export function setSavedActiveRoom(code: string | null): void {
  try {
    if (code) localStorage.setItem(ACTIVE_ROOM_KEY, code.toUpperCase());
    else localStorage.removeItem(ACTIVE_ROOM_KEY);
  } catch {
    // ignore
  }
}

export function useGameRoom() {
  const [playerId] = useState<string>(() => getOrCreatePlayerId());
  const [playerName, setPlayerNameState] = useState<string>(() => getSavedPlayerName());
  const [roomCode, setRoomCodeState] = useState<string | null>(() => getSavedActiveRoom());
  const [room, setRoom] = useState<ProjectedRoom | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const pingTimerRef = useRef<number | null>(null);
  const manualCloseRef = useRef(false);

  const updatePlayerName = useCallback((nextName: string) => {
    const saved = savePlayerName(nextName);
    setPlayerNameState(saved);
    return saved;
  }, []);

  const setActiveRoomCode = useCallback((code: string | null) => {
    const norm = code ? code.trim().toUpperCase() : null;
    setSavedActiveRoom(norm);
    setRoomCodeState(norm);
    if (!norm) {
      setRoom(null);
      setWsConnected(false);
    }
  }, []);

  const connectWs = useCallback(
    (code: string, name: string) => {
      if (pingTimerRef.current !== null) {
        window.clearInterval(pingTimerRef.current);
        pingTimerRef.current = null;
      }
      if (wsRef.current) {
        const oldWs = wsRef.current;
        wsRef.current = null;
        manualCloseRef.current = true;
        oldWs.close();
      }
      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }

      manualCloseRef.current = false;
      if (import.meta.env.VITE_DEMO_MODE === "true") {
        setWsConnected(true);
        setError(null);
        gamesApi
          .getRoom(code, playerId)
          .then((res) => {
            setRoom(res.room);
            setError(null);
          })
          .catch((e) => {
            setError(e instanceof Error ? e.message : `Room ${code} no longer exists.`);
            setSavedActiveRoom(null);
            setRoomCodeState(null);
            setRoom(null);
          });
        return;
      }
      const url = buildRoomWsUrl(code, playerId, name);
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        if (wsRef.current !== ws) return;
        setWsConnected(true);
        setError(null);
        if (pingTimerRef.current !== null) {
          window.clearInterval(pingTimerRef.current);
        }
        pingTimerRef.current = window.setInterval(() => {
          if (wsRef.current === ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "ping" }));
          }
        }, 25000);
      };

      ws.onmessage = (evt) => {
        if (wsRef.current !== ws) return;
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "state" && msg.room) {
            setRoom(msg.room as ProjectedRoom);
            setError(null);
          } else if (msg.type === "error" && msg.detail) {
            setError(String(msg.detail));
          }
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = (evt) => {
        if (wsRef.current !== ws) return;
        wsRef.current = null;
        if (pingTimerRef.current !== null) {
          window.clearInterval(pingTimerRef.current);
          pingTimerRef.current = null;
        }
        setWsConnected(false);
        if (evt.code === 4404) {
          setError(`Room ${code} no longer exists.`);
          setSavedActiveRoom(null);
          setRoomCodeState(null);
          setRoom(null);
          return;
        }
        if (!manualCloseRef.current) {
          reconnectTimerRef.current = window.setTimeout(() => {
            if (getSavedActiveRoom() === code) {
              connectWs(code, getSavedPlayerName());
            }
          }, 1800);
        }
      };

      ws.onerror = () => {
        if (wsRef.current !== ws) return;
        setWsConnected(false);
      };
    },
    [playerId]
  );

  // Maintain live WebSocket connection whenever roomCode is active
  useEffect(() => {
    if (!roomCode) {
      if (pingTimerRef.current !== null) {
        window.clearInterval(pingTimerRef.current);
        pingTimerRef.current = null;
      }
      if (wsRef.current) {
        const oldWs = wsRef.current;
        wsRef.current = null;
        manualCloseRef.current = true;
        oldWs.close();
      }
      return;
    }
    connectWs(roomCode, playerName);

    const onVisibility = () => {
      if (
        document.visibilityState === "visible" &&
        roomCode &&
        (!wsRef.current ||
          (wsRef.current.readyState !== WebSocket.OPEN &&
            wsRef.current.readyState !== WebSocket.CONNECTING))
      ) {
        connectWs(roomCode, getSavedPlayerName());
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      if (pingTimerRef.current !== null) {
        window.clearInterval(pingTimerRef.current);
        pingTimerRef.current = null;
      }
      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      if (wsRef.current) {
        const oldWs = wsRef.current;
        wsRef.current = null;
        manualCloseRef.current = true;
        oldWs.close();
      }
    };
  }, [roomCode, playerName, connectWs]);

  const joinExistingRoom = useCallback(
    async (code: string, customName?: string) => {
      const clean = code.trim().toUpperCase();
      if (!clean) return null;
      const effectiveName = customName ? updatePlayerName(customName) : playerName;
      setLoading(true);
      setError(null);
      try {
        const res = await gamesApi.joinRoom(clean, {
          player_id: playerId,
          player_name: effectiveName,
        });
        setRoom(res.room);
        setActiveRoomCode(res.room.room_code);
        return res.room;
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to join room.");
        setSavedActiveRoom(null);
        setRoomCodeState(null);
        setRoom(null);
        return null;
      } finally {
        setLoading(false);
      }
    },
    [playerId, playerName, setActiveRoomCode, updatePlayerName]
  );

  const createNewRoom = useCallback(
    async (params: {
      game_type: any;
      mode?: string;
      difficulty?: string;
      options?: Record<string, unknown>;
    }) => {
      setLoading(true);
      setError(null);
      try {
        const res = await gamesApi.createRoom({
          ...params,
          player_id: playerId,
          player_name: playerName,
        });
        setRoom(res.room);
        setActiveRoomCode(res.room.room_code);
        return res.room;
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to create room.");
        return null;
      } finally {
        setLoading(false);
      }
    },
    [playerId, playerName, setActiveRoomCode]
  );

  const leaveRoom = useCallback(() => {
    if (roomCode) {
      gamesApi.leaveRoom(roomCode, playerId).catch(() => {});
    }
    setActiveRoomCode(null);
  }, [roomCode, playerId, setActiveRoomCode]);

  const sendAction = useCallback(
    async (action: string, payload: Record<string, unknown> = {}) => {
      if (!roomCode) return;
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: "action", action, payload }));
        return;
      }
      try {
        const res = await gamesApi.sendAction(roomCode, {
          player_id: playerId,
          player_name: playerName,
          action,
          payload,
        });
        setRoom(res.room);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Action failed.");
      }
    },
    [roomCode, playerId, playerName]
  );

  const sendCursor = useCallback(
    (payload: Record<string, unknown>) => {
      if (!roomCode) return;
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: "cursor", payload }));
      }
    },
    [roomCode]
  );

  return {
    playerId,
    playerName,
    updatePlayerName,
    roomCode,
    room,
    wsConnected,
    loading,
    error,
    setError,
    createNewRoom,
    joinExistingRoom,
    leaveRoom,
    sendAction,
    sendCursor,
  };
}
