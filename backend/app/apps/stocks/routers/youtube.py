from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from ..db import get_alpha_connection as get_connection
from ..models import (
    YouTubeAnalysis,
    YouTubeAnalyzeRequest,
    YouTubeChannel,
    YouTubeChannelCreate,
    YouTubeFeedResponse,
)
from ..youtube import (
    analyze_youtube_video,
    get_cached_youtube_consensus,
    get_youtube_analyses_for_stock,
    get_youtube_feed,
    invalidate_youtube_cache,
    list_youtube_analyses,
    resolve_youtube_channel,
    synthesize_youtube_consensus,
)

router = APIRouter(prefix="/api/youtube", tags=["youtube"])


@router.get("/feed", response_model=YouTubeFeedResponse)
def read_youtube_feed(force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_youtube_feed(conn, force_refresh=force_refresh)
    finally:
        conn.close()


@router.post("/channels", response_model=YouTubeChannel)
def add_youtube_channel(payload: YouTubeChannelCreate):
    try:
        cid, name, handle = resolve_youtube_channel(payload.channel_input)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    now_iso = datetime.now(timezone.utc).isoformat()
    cat = (payload.category or "Macro & Markets").strip() or "Macro & Markets"
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO youtube_channels (channel_id, name, handle, category, added_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(channel_id) DO UPDATE SET
                name = excluded.name,
                handle = COALESCE(excluded.handle, youtube_channels.handle),
                category = excluded.category
            """,
            (cid, name, handle, cat, now_iso),
        )
        conn.commit()
        invalidate_youtube_cache(conn)
        row = conn.execute(
            "SELECT channel_id, name, handle, category, added_at FROM youtube_channels WHERE channel_id = ?",
            (cid,),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


@router.delete("/channels/{channel_id}")
def delete_youtube_channel(channel_id: str):
    cid = channel_id.strip()
    conn = get_connection()
    try:
        res = conn.execute("DELETE FROM youtube_channels WHERE channel_id = ?", (cid,))
        conn.commit()
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Channel {cid} not found")
        invalidate_youtube_cache(conn)
        return {"removed": cid}
    finally:
        conn.close()


@router.post("/analyze", response_model=YouTubeAnalysis)
def analyze_video(payload: YouTubeAnalyzeRequest):
    conn = get_connection()
    try:
        return analyze_youtube_video(
            conn,
            payload.url,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/analyses", response_model=List[YouTubeAnalysis])
def read_saved_analyses():
    conn = get_connection()
    try:
        return list_youtube_analyses(conn)
    finally:
        conn.close()


@router.get("/analyses/{symbol}", response_model=List[YouTubeAnalysis])
def read_saved_analyses_for_stock(symbol: str):
    conn = get_connection()
    try:
        return get_youtube_analyses_for_stock(conn, symbol)
    finally:
        conn.close()


@router.get("/consensus/{symbol}")
def read_youtube_consensus(symbol: str, days: int = Query(default=30, ge=7, le=90)):
    conn = get_connection()
    try:
        return get_cached_youtube_consensus(conn, symbol, days=days)
    finally:
        conn.close()


@router.post("/consensus/{symbol}")
def create_youtube_consensus(symbol: str, payload: Optional[Dict[str, Any]] = None):
    body = payload or {}
    days = int(body.get("days") or 30)
    force_refresh = bool(body.get("force_refresh", False))
    local_only = bool(body.get("local_only", False))
    conn = get_connection()
    try:
        return synthesize_youtube_consensus(
            conn,
            symbol,
            days=days,
            force_refresh=force_refresh,
            local_only=local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
