import asyncio
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query

from ...core.database import get_connection
from .ai_concierge import generate_title_brief, recommend_tonight
from .catalog import (
    delete_queue_item,
    discover_catalog,
    get_airing_schedule,
    get_coming_soon,
    get_in_theaters,
    get_title_detail,
    get_tmdb_season_episodes,
    list_queue,
    list_subscriptions,
    search_catalog,
    toggle_subscription,
    update_queue_item,
    upsert_queue_item,
)
from .firetv import (
    add_tv_device,
    delete_tv_device,
    disconnect_firetv,
    get_device_or_raise,
    launch_firetv_app,
    list_tv_devices,
    play_trailer_on_firetv,
    send_firetv_key,
    send_firetv_text,
    test_firetv_connection,
)
from .googletv import (
    disconnect_googletv,
    finish_googletv_pairing,
    launch_googletv_app,
    play_trailer_on_googletv,
    send_googletv_key,
    send_googletv_text,
    start_googletv_pairing,
    test_googletv_connection,
)
from .media import (
    add_news_feed,
    add_trailer_channel,
    delete_news_feed,
    delete_trailer_channel,
    get_entertainment_news,
    get_trailers_feed,
    list_news_feeds,
    toggle_news_feed,
)
from .models import (
    AiringScheduleResponse,
    ComingSoonResponse,
    DiscoverResponse,
    EntertainmentNewsResponse,
    EpisodeItem,
    InTheatersResponse,
    NewsFeedCreate,
    NewsFeedItem,
    NewsFeedToggle,
    QueueItem,
    QueueUpdateRequest,
    QueueUpsertRequest,
    SearchResponse,
    SportsFavoriteCreate,
    SportsFavoriteItem,
    SportsGameCenterResponse,
    SportsLeagueInfo,
    SportsMyTeamsResponse,
    SportsScoreboardResponse,
    SportsTeamOption,
    SubscriptionItem,
    SubscriptionToggle,
    TitleBriefResponse,
    TitleDetailResponse,
    TonightRequest,
    TonightResponse,
    TrailerChannelCreate,
    TrailerChannelItem,
    TrailersResponse,
    TvActionResponse,
    TvDeviceCreate,
    TvDeviceItem,
    TvKeyRequest,
    TvLaunchAppRequest,
    TvPairFinishRequest,
    TvPlayTrailerRequest,
    TvTextRequest,
)
from .sports import (
    add_favorite_team,
    delete_favorite_team,
    get_game_center,
    get_league_scoreboard,
    get_league_teams,
    get_my_teams_slate,
    list_favorite_teams,
    list_sports_leagues,
)

router = APIRouter(prefix="/api/watchroom", tags=["watchroom"])


@router.get("/subscriptions", response_model=List[SubscriptionItem])
def read_subscriptions():
    conn = get_connection()
    try:
        return list_subscriptions(conn)
    finally:
        conn.close()


@router.patch("/subscriptions/{service_id}", response_model=SubscriptionItem)
def patch_subscription(service_id: str, payload: SubscriptionToggle):
    conn = get_connection()
    try:
        updated = toggle_subscription(
            conn,
            service_id,
            enabled=payload.enabled,
            monthly_cost=payload.monthly_cost,
        )
        if not updated:
            raise HTTPException(status_code=404, detail=f"Service '{service_id}' not found.")
        return updated
    finally:
        conn.close()


@router.get("/stats/wrapped")
def read_watch_wrapped():
    from .catalog import compute_watch_wrapped

    conn = get_connection()
    try:
        return compute_watch_wrapped(conn)
    finally:
        conn.close()


@router.get("/discover", response_model=DiscoverResponse)
def read_discover(
    media_type: str = Query("all"),
    service: str = Query("all"),
    genre: str = Query(""),
    sort_by: str = Query("popularity"),
    page: int = Query(1, ge=1, le=20),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return discover_catalog(
            conn,
            media_type=media_type,
            service=service,
            genre=genre,
            sort_by=sort_by,
            page=page,
            force=force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/airing", response_model=AiringScheduleResponse)
def read_airing(
    days: int = Query(7, ge=1, le=7),
    service: str = Query("all"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_airing_schedule(conn, days=days, service=service, force=force)
    finally:
        conn.close()


@router.get("/coming-soon", response_model=ComingSoonResponse)
def read_coming_soon(
    days: int = Query(45, ge=7, le=90),
    service: str = Query("all"),
    media_type: str = Query("all"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_coming_soon(
            conn,
            days=days,
            service=service,
            media_type=media_type,
            force=force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/theaters", response_model=InTheatersResponse)
def read_in_theaters(
    region: str = Query("US"),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_in_theaters(conn, region=region, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/search", response_model=SearchResponse)
def read_search(q: str = Query(""), media_type: str = Query("all")):
    conn = get_connection()
    try:
        return search_catalog(conn, q=q, media_type=media_type)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/title/{source}/{media_type}/{item_id}", response_model=TitleDetailResponse)
def read_title_detail(source: str, media_type: str, item_id: str):
    conn = get_connection()
    try:
        return get_title_detail(conn, source=source, media_type=media_type, item_id=item_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()



@router.get("/title/tmdb/tv/{tv_id}/season/{season_number}", response_model=List[EpisodeItem])
def read_tmdb_season(tv_id: str, season_number: int):
    conn = get_connection()
    try:
        return get_tmdb_season_episodes(conn, tv_id=tv_id, season_number=season_number)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()



@router.post("/title/{source}/{media_type}/{item_id}/ai-brief", response_model=TitleBriefResponse)
def create_title_brief(source: str, media_type: str, item_id: str, force: bool = Query(False)):
    conn = get_connection()
    try:
        return generate_title_brief(conn, source=source, media_type=media_type, item_id=item_id, force=force)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()



@router.get("/queue", response_model=List[QueueItem])
def read_queue(status: Optional[str] = Query(None)):
    conn = get_connection()
    try:
        return list_queue(conn, status=status)
    finally:
        conn.close()


@router.post("/queue", response_model=QueueItem)
def create_or_update_queue(payload: QueueUpsertRequest):
    conn = get_connection()
    try:
        return upsert_queue_item(conn, payload.model_dump())
    finally:
        conn.close()


@router.patch("/queue/{item_id}", response_model=QueueItem)
def patch_queue(item_id: int, payload: QueueUpdateRequest):
    conn = get_connection()
    try:
        updated = update_queue_item(conn, item_id, payload.model_dump(exclude_unset=True))
        if not updated:
            raise HTTPException(status_code=404, detail="Queue item not found.")
        return updated
    finally:
        conn.close()


@router.delete("/queue/{item_id}")
def remove_queue_item(item_id: int):
    conn = get_connection()
    try:
        if not delete_queue_item(conn, item_id):
            raise HTTPException(status_code=404, detail="Queue item not found.")
        return {"deleted": True, "id": item_id}
    finally:
        conn.close()


@router.post("/ai/tonight", response_model=TonightResponse)
def create_tonight_recommendations(payload: TonightRequest):
    conn = get_connection()
    try:
        return recommend_tonight(
            conn,
            mood=payload.mood,
            max_runtime_min=payload.max_runtime_min,
            media_type=payload.media_type,
            service=payload.service,
            include_curated_lists=payload.include_curated_lists,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()



@router.get("/trailers", response_model=TrailersResponse)
def read_trailers(service: str = Query("all"), force: bool = Query(False)):
    conn = get_connection()
    try:
        return get_trailers_feed(conn, service=service, force=force)
    finally:
        conn.close()


@router.post("/trailers/channels", response_model=TrailerChannelItem)
def create_trailer_channel(payload: TrailerChannelCreate):
    conn = get_connection()
    try:
        return add_trailer_channel(conn, payload.query, service=payload.service)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()



@router.delete("/trailers/channels/{channel_db_id}")
def remove_trailer_channel(channel_db_id: int):
    conn = get_connection()
    try:
        if not delete_trailer_channel(conn, channel_db_id):
            raise HTTPException(status_code=404, detail="Trailer channel not found.")
        return {"deleted": True, "id": channel_db_id}
    finally:
        conn.close()


@router.get("/news", response_model=EntertainmentNewsResponse)
def read_news(
    service: str = Query("all"),
    q: str = Query(""),
    queue_only: bool = Query(False),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_entertainment_news(conn, service=service, q=q, queue_only=queue_only, force=force)
    finally:
        conn.close()


@router.get("/news/feeds", response_model=List[NewsFeedItem])
def read_news_feeds():
    conn = get_connection()
    try:
        return list_news_feeds(conn)
    finally:
        conn.close()


@router.post("/news/feeds", response_model=NewsFeedItem)
def create_news_feed(payload: NewsFeedCreate):
    conn = get_connection()
    try:
        return add_news_feed(conn, payload.name, payload.url, category=payload.category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()



@router.patch("/news/feeds/{feed_id}", response_model=NewsFeedItem)
def patch_news_feed(feed_id: int, payload: NewsFeedToggle):
    conn = get_connection()
    try:
        updated = toggle_news_feed(conn, feed_id, payload.enabled)
        if not updated:
            raise HTTPException(status_code=404, detail="News feed not found.")
        return updated
    finally:
        conn.close()


@router.delete("/news/feeds/{feed_id}")
def remove_news_feed(feed_id: int):
    conn = get_connection()
    try:
        if not delete_news_feed(conn, feed_id):
            raise HTTPException(status_code=404, detail="News feed not found.")
        return {"deleted": True, "id": feed_id}
    finally:
        conn.close()


@router.get("/tv/devices", response_model=List[TvDeviceItem])
def read_tv_devices():
    conn = get_connection()
    try:
        return list_tv_devices(conn)
    finally:
        conn.close()


@router.post("/tv/devices", response_model=TvDeviceItem)
def create_tv_device(payload: TvDeviceCreate):
    conn = get_connection()
    try:
        return add_tv_device(
            conn,
            name=payload.name,
            host=payload.host,
            port=payload.port,
            device_type=payload.device_type,
            is_default=payload.is_default,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()



@router.delete("/tv/devices/{device_id}")
def remove_tv_device(device_id: int):
    conn = get_connection()
    try:
        if not delete_tv_device(conn, device_id):
            raise HTTPException(status_code=404, detail="TV device not found.")
        disconnect_firetv(device_id)
        disconnect_googletv(device_id)
        return {"deleted": True, "id": device_id}
    finally:
        conn.close()


@router.post("/tv/devices/{device_id}/pair/start", response_model=TvActionResponse)
async def start_tv_device_pairing(device_id: int):
    conn = get_connection()
    try:
        dev = get_device_or_raise(conn, device_id)
        if dev["device_type"] != "googletv":
            raise HTTPException(status_code=400, detail="PIN pairing is only used for Google TV Streamer.")
        return await start_googletv_pairing(conn, device_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/tv/devices/{device_id}/pair/finish", response_model=TvActionResponse)
async def finish_tv_device_pairing(device_id: int, payload: TvPairFinishRequest):
    conn = get_connection()
    try:
        dev = get_device_or_raise(conn, device_id)
        if dev["device_type"] != "googletv":
            raise HTTPException(status_code=400, detail="PIN pairing is only used for Google TV Streamer.")
        return await finish_googletv_pairing(conn, device_id, payload.code)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/tv/devices/{device_id}/test", response_model=TvActionResponse)
async def test_tv_device(device_id: int):
    conn = get_connection()
    try:
        dev = get_device_or_raise(conn, device_id)
        if dev["device_type"] == "googletv":
            return await test_googletv_connection(conn, device_id)
        return await asyncio.to_thread(test_firetv_connection, conn, device_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/tv/devices/{device_id}/key", response_model=TvActionResponse)
async def trigger_tv_key(device_id: int, payload: TvKeyRequest):
    conn = get_connection()
    try:
        dev = get_device_or_raise(conn, device_id)
        if dev["device_type"] == "googletv":
            return await send_googletv_key(conn, device_id, payload.key)
        return await asyncio.to_thread(send_firetv_key, conn, device_id, payload.key)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/tv/devices/{device_id}/launch-app", response_model=TvActionResponse)
async def trigger_tv_launch(device_id: int, payload: TvLaunchAppRequest):
    conn = get_connection()
    try:
        dev = get_device_or_raise(conn, device_id)
        if dev["device_type"] == "googletv":
            return await launch_googletv_app(conn, device_id, payload.service_id)
        return await asyncio.to_thread(launch_firetv_app, conn, device_id, payload.service_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/tv/devices/{device_id}/play-trailer", response_model=TvActionResponse)
async def trigger_tv_trailer(device_id: int, payload: TvPlayTrailerRequest):
    conn = get_connection()
    try:
        dev = get_device_or_raise(conn, device_id)
        if dev["device_type"] == "googletv":
            return await play_trailer_on_googletv(conn, device_id, payload.video_id)
        return await asyncio.to_thread(play_trailer_on_firetv, conn, device_id, payload.video_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/tv/devices/{device_id}/text", response_model=TvActionResponse)
async def trigger_tv_text(device_id: int, payload: TvTextRequest):
    conn = get_connection()
    try:
        dev = get_device_or_raise(conn, device_id)
        if dev["device_type"] == "googletv":
            return await send_googletv_text(conn, device_id, payload.text)
        return await asyncio.to_thread(send_firetv_text, conn, device_id, payload.text)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/sports/leagues", response_model=List[SportsLeagueInfo])
def read_sports_leagues():
    return list_sports_leagues()


@router.get("/sports/favorites", response_model=List[SportsFavoriteItem])
def read_sports_favorites():
    conn = get_connection()
    try:
        return list_favorite_teams(conn)
    finally:
        conn.close()


@router.post("/sports/favorites", response_model=SportsFavoriteItem)
def create_sports_favorite(payload: SportsFavoriteCreate):
    conn = get_connection()
    try:
        return add_favorite_team(
            conn,
            league=payload.league,
            team_id=payload.team_id,
            team_name=payload.team_name,
            team_abbr=payload.team_abbr,
            logo_url=payload.logo_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()



@router.delete("/sports/favorites/{favorite_id}")
def remove_sports_favorite(favorite_id: int):
    conn = get_connection()
    try:
        if not delete_favorite_team(conn, favorite_id):
            raise HTTPException(status_code=404, detail="Favorite team not found.")
        return {"deleted": True, "id": favorite_id}
    finally:
        conn.close()


@router.get("/sports/teams", response_model=List[SportsTeamOption])
def read_sports_teams(
    league: str = Query(...),
    q: str = Query(""),
    force: bool = Query(False),
):
    try:
        return get_league_teams(league=league, q=q, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"ESPN teams lookup failed: {exc}") from exc


@router.get("/sports/my-teams", response_model=SportsMyTeamsResponse)
def read_my_teams_sports(
    days: int = Query(14, ge=1, le=90),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_my_teams_slate(conn, days_ahead=days, force=force)
    finally:
        conn.close()


@router.get("/sports/scoreboard", response_model=SportsScoreboardResponse)
def read_sports_scoreboard(
    league: str = Query("all"),
    date: str = Query(""),
    top25_only: bool = Query(False),
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_league_scoreboard(
            conn,
            league=league,
            date_str=date,
            top25_only=top25_only,
            force=force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/sports/game/{league}/{event_id}", response_model=SportsGameCenterResponse)
def read_sports_game_center(
    league: str,
    event_id: str,
    force: bool = Query(False),
):
    conn = get_connection()
    try:
        return get_game_center(conn, league=league, event_id=event_id, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"ESPN GameCenter fetch failed: {exc}") from exc
    finally:
        conn.close()

