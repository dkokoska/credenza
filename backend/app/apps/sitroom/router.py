from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, HTTPException, Query

from ...core.database import get_connection
from ...core.llm import require_gemini_key
from .ai_brief import (
    analyze_sitroom_video,
    generate_global_brief,
    generate_theater_sitrep,
    get_cached_global_brief,
    get_cached_osint_triage,
    get_cached_sitrep,
    run_local_osint_triage,
)
from .watches import (
    add_watch_rule,
    delete_watch_rule,
    evaluate_watch_alerts,
    toggle_watch_rule,
)
from .intel import (
    _get_rss_updated_at,
    add_rss_feed,
    delete_rss_feed,
    fetch_osint_news,
    get_flashpoints_radar,
    get_map_payload,
    get_market_impact,
    get_sitroom_refresh_status,
    get_theater_detail,
    get_theater_summaries,
    invalidate_sitroom_intel_caches,
    start_sitroom_refresh,
    toggle_rss_feed,
)
from .models import (
    CustomTheaterCreate,
    CustomTheaterItem,
    FlashpointsResponse,
    GlobalBriefResponse,
    GlobalBriefStatusResponse,
    LocalOsintTriageResponse,
    LocalOsintTriageStatusResponse,
    MapResponse,
    MarketImpactResponse,
    NewsResponse,
    PredictionMarketsResponse,
    RssFeedCreate,
    RssFeedItem,
    RssFeedToggle,
    SitRepResponse,
    SitRoomRefreshStatusResponse,
    TheaterDetailResponse,
    TheaterSummary,
    VideoAnalysisResponse,
    VideoAnalyzeRequest,
    WatchAlertsResponse,
    WatchRuleCreate,
    WatchRuleItem,
    WatchRuleToggle,
    YouTubeChannelCreate,
    YouTubeChannelItem,
    YouTubeFeedResponse,
)
from .polymarket import get_polymarket_payload
from .theaters import create_custom_theater, delete_custom_theater, get_theater_map
from .youtube_feed import (
    add_sitroom_channel,
    delete_sitroom_channel,
    get_sitroom_youtube_feed,
    list_sitroom_channels,
)

router = APIRouter(prefix="/api/sitroom", tags=["sitroom"])


def _has_gemini(conn) -> bool:
    try:
        return bool(require_gemini_key(conn))
    except Exception:
        return False


@router.get("/map", response_model=MapResponse)
def read_map(
    theater: str = Query("global"),
    window: str = Query("72h"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_map_payload(conn, theater=theater, window=window, force=force)
    finally:
        conn.close()


@router.get("/theaters", response_model=List[TheaterSummary])
def read_theaters(force: bool = Query(False)):
    conn = get_connection()
    try:
        return get_theater_summaries(conn, force=force)
    finally:
        conn.close()


@router.post("/theaters/custom", response_model=CustomTheaterItem)
def create_custom_theater_endpoint(payload: CustomTheaterCreate):
    conn = get_connection()
    try:
        created = create_custom_theater(
            conn,
            name=payload.name,
            short_name=payload.short_name,
            description=payload.description,
            center_lat=payload.center_lat,
            center_lng=payload.center_lng,
            zoom=payload.zoom,
            keywords=payload.keywords,
            gdelt_query=payload.gdelt_query,
            market_channels=payload.market_channels,
            theater_id=payload.theater_id,
        )
        invalidate_sitroom_intel_caches()
        return created
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/theaters/custom/{theater_id}")
def delete_custom_theater_endpoint(theater_id: str):
    conn = get_connection()
    try:
        if not delete_custom_theater(conn, theater_id):
            raise HTTPException(status_code=404, detail=f"Custom theater '{theater_id}' not found.")
        invalidate_sitroom_intel_caches()
        return {"deleted": True, "id": theater_id}
    finally:
        conn.close()


@router.get("/theaters/{theater_id}", response_model=TheaterDetailResponse)
def read_theater_detail(theater_id: str, force: bool = Query(False)):
    conn = get_connection()
    try:
        if theater_id not in get_theater_map(conn):
            raise HTTPException(status_code=404, detail=f"Theater '{theater_id}' not found.")
        detail = get_theater_detail(conn, theater_id, force=force)
        detail["prediction_markets"] = get_polymarket_payload(
            conn, theater=theater_id, limit=8, force=False
        )["markets"]
        detail["sitrep"] = get_cached_sitrep(conn, theater_id)
        detail["has_gemini_key"] = _has_gemini(conn)
        return detail
    finally:
        conn.close()


@router.post("/theaters/{theater_id}/sitrep", response_model=SitRepResponse)
def create_theater_sitrep(theater_id: str, force: bool = Query(False)):
    conn = get_connection()
    try:
        if theater_id not in get_theater_map(conn):
            raise HTTPException(status_code=404, detail=f"Theater '{theater_id}' not found.")
        return generate_theater_sitrep(conn, theater_id, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/flashpoints", response_model=FlashpointsResponse)
def read_flashpoints(force: bool = Query(False)):
    conn = get_connection()
    try:
        return get_flashpoints_radar(conn, force=force)
    finally:
        conn.close()


@router.get("/market-impact", response_model=MarketImpactResponse)
def read_market_impact(force: bool = Query(False)):
    conn = get_connection()
    try:
        return get_market_impact(conn, force=force)
    finally:
        conn.close()


@router.get("/prediction-markets", response_model=PredictionMarketsResponse)
def read_prediction_markets(
    theater: str = Query("all"),
    limit: int = Query(24, ge=1, le=60),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_polymarket_payload(conn, theater=theater, limit=limit, force=force)
    finally:
        conn.close()


@router.get("/news", response_model=NewsResponse)
def read_news(
    theater: str = Query("all"),
    category: str = Query("all"),
    q: str = Query(""),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        articles, feeds, _ = fetch_osint_news(
            conn,
            theater=theater,
            category=category,
            q=q,
            force=force,
        )
        return {
            "articles": articles[:80],
            "feeds": feeds,
            "total": len(articles),
            "updated_at": _get_rss_updated_at(conn) or datetime.now(timezone.utc).isoformat(),
        }
    finally:
        conn.close()


@router.post("/refresh", response_model=SitRoomRefreshStatusResponse)
def trigger_sitroom_refresh(
    include_gdelt: bool = Query(False),
    include_market: bool = Query(True),
):
    start_sitroom_refresh(include_gdelt=include_gdelt, include_market=include_market)
    conn = get_connection()
    try:
        return get_sitroom_refresh_status(conn)
    finally:
        conn.close()


@router.get("/refresh-status", response_model=SitRoomRefreshStatusResponse)
def read_sitroom_refresh_status():
    conn = get_connection()
    try:
        return get_sitroom_refresh_status(conn)
    finally:
        conn.close()


@router.get("/rss-feeds", response_model=List[RssFeedItem])
def read_rss_feeds():
    from .intel import list_rss_feeds

    conn = get_connection()
    try:
        return list_rss_feeds(conn)
    finally:
        conn.close()


@router.post("/rss-feeds", response_model=RssFeedItem)
def create_rss_feed(payload: RssFeedCreate):
    conn = get_connection()
    try:
        return add_rss_feed(conn, payload.name, payload.url, payload.theater, payload.category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.patch("/rss-feeds/{feed_id}", response_model=RssFeedItem)
def update_rss_feed(feed_id: int, payload: RssFeedToggle):
    conn = get_connection()
    try:
        updated = toggle_rss_feed(conn, feed_id, payload.enabled)
        if not updated:
            raise HTTPException(status_code=404, detail="RSS feed not found.")
        return updated
    finally:
        conn.close()


@router.delete("/rss-feeds/{feed_id}")
def remove_rss_feed(feed_id: int):
    conn = get_connection()
    try:
        if not delete_rss_feed(conn, feed_id):
            raise HTTPException(status_code=404, detail="RSS feed not found.")
        return {"deleted": True, "id": feed_id}
    finally:
        conn.close()


@router.get("/youtube", response_model=YouTubeFeedResponse)
def read_youtube_feed(
    theater: str = Query("all"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_sitroom_youtube_feed(conn, theater=theater, force=force)
    finally:
        conn.close()


@router.get("/youtube/channels", response_model=List[YouTubeChannelItem])
def read_youtube_channels():
    conn = get_connection()
    try:
        return list_sitroom_channels(conn)
    finally:
        conn.close()


@router.post("/youtube/channels", response_model=YouTubeChannelItem)
def create_youtube_channel(payload: YouTubeChannelCreate):
    conn = get_connection()
    try:
        return add_sitroom_channel(conn, payload.query, focus=payload.focus)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/youtube/channels/{channel_id}")
def remove_youtube_channel(channel_id: str):
    conn = get_connection()
    try:
        if not delete_sitroom_channel(conn, channel_id):
            raise HTTPException(status_code=404, detail="YouTube channel not found.")
        return {"deleted": True, "channel_id": channel_id}
    finally:
        conn.close()


@router.post("/youtube/analyze", response_model=VideoAnalysisResponse)
def create_video_analysis(payload: VideoAnalyzeRequest):
    conn = get_connection()
    try:
        return analyze_sitroom_video(
            conn,
            payload.url_or_id,
            title=payload.title,
            channel_name=payload.channel_name,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/global-brief", response_model=GlobalBriefStatusResponse)
def read_global_brief():
    conn = get_connection()
    try:
        return {
            "brief": get_cached_global_brief(conn),
            "has_gemini_key": _has_gemini(conn),
        }
    finally:
        conn.close()


@router.post("/global-brief", response_model=GlobalBriefResponse)
def create_global_brief(force: bool = Query(False)):
    conn = get_connection()
    try:
        return generate_global_brief(conn, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/watches", response_model=WatchAlertsResponse)
def read_watch_alerts(force: bool = Query(False)):
    conn = get_connection()
    try:
        articles, _, _ = fetch_osint_news(conn, theater="all", category="all", q="", force=force)
        return evaluate_watch_alerts(conn, articles)
    finally:
        conn.close()


@router.post("/watches", response_model=WatchRuleItem)
def create_watch_rule(payload: WatchRuleCreate):
    conn = get_connection()
    try:
        return add_watch_rule(conn, payload.keyword, theater=payload.theater, min_severity=payload.min_severity)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.patch("/watches/{rule_id}", response_model=WatchRuleItem)
def update_watch_rule(rule_id: int, payload: WatchRuleToggle):
    conn = get_connection()
    try:
        updated = toggle_watch_rule(conn, rule_id, payload.enabled)
        if not updated:
            raise HTTPException(status_code=404, detail="Watch rule not found.")
        return updated
    finally:
        conn.close()


@router.delete("/watches/{rule_id}")
def remove_watch_rule(rule_id: int):
    conn = get_connection()
    try:
        if not delete_watch_rule(conn, rule_id):
            raise HTTPException(status_code=404, detail="Watch rule not found.")
        return {"deleted": True, "id": rule_id}
    finally:
        conn.close()


@router.get("/local-triage", response_model=LocalOsintTriageStatusResponse)
def read_local_osint_triage():
    conn = get_connection()
    try:
        return {"triage": get_cached_osint_triage(conn)}
    finally:
        conn.close()


@router.post("/local-triage", response_model=LocalOsintTriageResponse)
def trigger_local_osint_triage(force: bool = Query(True)):
    conn = get_connection()
    try:
        return run_local_osint_triage(conn, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()
