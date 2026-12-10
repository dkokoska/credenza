from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from ..ai import generate_news_digest, get_cached_news_digest
from ....core.database import get_connection
from ..models import AiBriefRequest, NewsDigestResponse, NewsFeedResponse
from ..news import get_wsj_news

router = APIRouter(prefix="/api/news", tags=["news"])


@router.get("", response_model=NewsFeedResponse)
def read_wsj_news(force_refresh: bool = Query(default=False)):
    conn = get_connection()
    try:
        return get_wsj_news(conn=conn, force_refresh=force_refresh)
    finally:
        conn.close()


@router.get("/digest", response_model=Optional[NewsDigestResponse])
def read_cached_news_digest():
    conn = get_connection()
    try:
        return get_cached_news_digest(conn)
    finally:
        conn.close()


@router.post("/digest", response_model=NewsDigestResponse)
def create_news_digest(payload: AiBriefRequest = AiBriefRequest()):
    conn = get_connection()
    try:
        return generate_news_digest(
            conn,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
