from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from ...core.database import get_connection
from ...core.media_feeds import resolve_youtube_channel
from ...core.metis_db import create_memory
from .audio import build_audio_stream_response, resolve_audio_stream
from .db import (
    add_to_queue,
    clear_queue,
    create_folder,
    create_saved_query,
    delete_channel,
    delete_folder,
    delete_saved_query,
    get_credenza_folder_map,
    get_public_status,
    get_reel_connection,
    get_setting,
    get_suite_pulse,
    get_topic_hubs,
    list_channels,
    list_continue_watching,
    list_folders,
    list_queue,
    list_saved_briefs,
    list_saved_queries,
    list_watch_history,
    load_credenza_suite_channels,
    local_search,
    query_feed_videos,
    remove_from_queue,
    reorder_queue,
    set_credenza_channel_folder,
    set_settings_bulk,
    update_channel,
    update_folder,
    update_video_state,
    upsert_channel,
)
from .extras import (
    apply_channel_categories,
    generate_video_ai_brief,
    get_sponsorblock_segments,
    get_transcript_and_chapters,
    propose_channel_categories,
)
from .models import (
    ReelAiBriefRequest,
    ReelAiBriefResponse,
    ReelApplyCategorizationRequest,
    ReelAutoCategorizeProposal,
    ReelAutoCategorizeRequest,
    ReelChannelCreate,
    ReelChannelItem,
    ReelChannelUpdate,
    ReelCommentsResponse,
    ReelCsvImportRequest,
    ReelFeedResponse,
    ReelFolderCreate,
    ReelFolderItem,
    ReelFolderUpdate,
    ReelLocalSearchResponse,
    ReelOAuthExchangeRequest,
    ReelOAuthUrlResponse,
    ReelPlaylistAddRequest,
    ReelPlaylistItem,
    ReelPlaylistItemsResponse,
    ReelQueueAddRequest,
    ReelQueueItem,
    ReelQueueReorderRequest,
    ReelResolveUrlRequest,
    ReelResolveUrlResponse,
    ReelSavedQueryCreate,
    ReelSavedQueryItem,
    ReelSearchResponse,
    ReelSettingsUpdate,
    ReelSponsorBlockResponse,
    ReelStatusResponse,
    ReelTopicHubsResponse,
    ReelTranscriptResponse,
    ReelVideoDetailResponse,
    ReelVideoRateRequest,
    ReelVideoStateUpdate,
)
from .youtube_client import (
    YouTubeApiError,
    add_video_to_playlist,
    build_oauth_authorize_url,
    disconnect_oauth,
    exchange_oauth_code,
    get_liked_videos,
    get_playlist_items,
    get_video_comments,
    get_video_detail,
    import_subscriptions_csv,
    list_my_playlists,
    rate_video,
    remove_playlist_item,
    resolve_any_youtube_url,
    search_youtube,
    subscribe_channel_oauth,
    sync_feed,
    sync_oauth_subscriptions,
    unsubscribe_channel_oauth,
)

router = APIRouter(prefix="/api/reel", tags=["reel"])

from .telegram_bridge import register_reel_telegram_hooks

register_reel_telegram_hooks()


def _handle_yt_err(exc: YouTubeApiError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


# ── Status & Settings ─────────────────────────────────────────────────────────


@router.get("/status", response_model=ReelStatusResponse)
def read_reel_status():
    conn = get_reel_connection()
    try:
        return get_public_status(conn)
    finally:
        conn.close()


@router.put("/settings", response_model=ReelStatusResponse)
def put_reel_settings(payload: ReelSettingsUpdate):
    conn = get_reel_connection()
    try:
        updates = {}
        if payload.clear_api_key:
            updates["api_key"] = ""
        elif payload.api_key is not None and payload.api_key.strip():
            updates["api_key"] = payload.api_key.strip()

        if payload.clear_oauth_client:
            updates["oauth_client_id"] = ""
            updates["oauth_client_secret"] = ""
        else:
            if payload.oauth_client_id is not None and payload.oauth_client_id.strip():
                updates["oauth_client_id"] = payload.oauth_client_id.strip()
            if payload.oauth_client_secret is not None and payload.oauth_client_secret.strip():
                updates["oauth_client_secret"] = payload.oauth_client_secret.strip()

        if payload.oauth_redirect_uri is not None and payload.oauth_redirect_uri.strip():
            updates["oauth_redirect_uri"] = payload.oauth_redirect_uri.strip()
        if payload.sponsorblock_enabled is not None:
            updates["sponsorblock_enabled"] = "1" if payload.sponsorblock_enabled else "0"
        if payload.sponsorblock_categories is not None:
            clean_cats = [c.strip().lower() for c in payload.sponsorblock_categories if c.strip()]
            updates["sponsorblock_categories_json"] = json.dumps(clean_cats)
        if payload.hide_shorts_default is not None:
            updates["hide_shorts_default"] = "1" if payload.hide_shorts_default else "0"
        if payload.include_credenza_channels is not None:
            updates["include_credenza_channels"] = "1" if payload.include_credenza_channels else "0"
        if payload.quota_daily_limit is not None:
            updates["quota_daily_limit"] = str(payload.quota_daily_limit)

        if updates:
            set_settings_bulk(conn, updates)
        return get_public_status(conn)
    finally:
        conn.close()


# ── OAuth 2.0 ─────────────────────────────────────────────────────────────────


@router.get("/oauth/url", response_model=ReelOAuthUrlResponse)
def get_oauth_url(redirect_uri: Optional[str] = Query(default=None)):
    conn = get_reel_connection()
    try:
        return build_oauth_authorize_url(conn, redirect_uri=redirect_uri)
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.get("/oauth/callback", response_class=HTMLResponse)
def oauth_callback(
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
):
    if error:
        return HTMLResponse(
            f"<html><body style='background:#0b1120;color:#fca5a5;font-family:sans-serif;padding:2rem;'>"
            f"<h2>Google OAuth cancelled</h2><p>{error}</p></body></html>",
            status_code=400,
        )
    if not code:
        return HTMLResponse(
            "<html><body style='background:#0b1120;color:#fca5a5;font-family:sans-serif;padding:2rem;'>"
            "<h2>Missing authorization code</h2></body></html>",
            status_code=400,
        )
    conn = get_reel_connection()
    try:
        res = exchange_oauth_code(conn, code, state_from_callback=state)
        acct = res.get("account_title") or "Google Account"
        return HTMLResponse(
            "<html><body style='background:#0b1120;color:#e2e8f0;font-family:sans-serif;padding:2rem;text-align:center;'>"
            f"<h2 style='color:#fb7185;'>Reel connected to {acct}</h2>"
            "<p>You can close this tab and return to Credenza.</p>"
            "<script>try{if(window.opener){window.opener.postMessage({type:'reel-oauth-connected'},'*');}}catch(e){}</script>"
            "</body></html>"
        )
    except YouTubeApiError as exc:
        return HTMLResponse(
            f"<html><body style='background:#0b1120;color:#fca5a5;font-family:sans-serif;padding:2rem;'>"
            f"<h2>OAuth failed</h2><p>{exc}</p></body></html>",
            status_code=400,
        )
    finally:
        conn.close()


@router.post("/oauth/exchange")
def post_oauth_exchange(payload: ReelOAuthExchangeRequest):
    conn = get_reel_connection()
    try:
        result = exchange_oauth_code(conn, payload.code_or_url, redirect_uri=payload.redirect_uri)
        return {**result, "status": get_public_status(conn)}
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.post("/oauth/disconnect", response_model=ReelStatusResponse)
def post_oauth_disconnect():
    conn = get_reel_connection()
    try:
        disconnect_oauth(conn)
        return get_public_status(conn)
    finally:
        conn.close()


# ── Folders ───────────────────────────────────────────────────────────────────


@router.get("/folders", response_model=List[ReelFolderItem])
def read_folders():
    conn = get_reel_connection()
    try:
        return list_folders(conn)
    finally:
        conn.close()


@router.post("/folders", response_model=ReelFolderItem)
def post_folder(payload: ReelFolderCreate):
    conn = get_reel_connection()
    try:
        return create_folder(conn, payload.name, payload.color)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.patch("/folders/{folder_id}", response_model=ReelFolderItem)
def patch_folder(folder_id: int, payload: ReelFolderUpdate):
    conn = get_reel_connection()
    try:
        updated = update_folder(conn, folder_id, name=payload.name, color=payload.color, sort_order=payload.sort_order)
        if not updated:
            raise HTTPException(status_code=404, detail="Folder not found.")
        return updated
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/folders/{folder_id}")
def remove_folder(folder_id: int):
    conn = get_reel_connection()
    try:
        if not delete_folder(conn, folder_id):
            raise HTTPException(status_code=404, detail="Folder not found.")
        return {"deleted": folder_id}
    finally:
        conn.close()


# ── Channels ──────────────────────────────────────────────────────────────────


@router.get("/channels", response_model=List[ReelChannelItem])
def read_channels(include_credenza: bool = Query(default=False)):
    conn = get_reel_connection()
    try:
        items = list_channels(conn)
        if include_credenza:
            existing_map = {c["channel_id"]: c for c in items}
            cf_map = get_credenza_folder_map(conn)
            virtual_only: List[Dict[str, Any]] = []
            for cch in load_credenza_suite_channels():
                cid = cch["channel_id"]
                if cid in existing_map:
                    existing_map[cid]["credenza_apps"] = cch.get("credenza_apps")
                else:
                    ov = cf_map.get(cid)
                    if ov:
                        cch["folder_id"] = ov["folder_id"]
                        cch["folder_name"] = ov["folder_name"]
                        cch["folder_color"] = ov["folder_color"]
                    else:
                        cch["folder_id"] = None
                        cch["folder_name"] = None
                        cch["folder_color"] = None
                    virtual_only.append(cch)
            if virtual_only:
                vcids = [c["channel_id"] for c in virtual_only]
                placeholders = ",".join("?" for _ in vcids)
                cnt_rows = conn.execute(
                    f"SELECT channel_id, COUNT(*) AS cnt FROM reel_videos WHERE channel_id IN ({placeholders}) GROUP BY channel_id",
                    vcids,
                ).fetchall()
                cnt_map = {r["channel_id"]: int(r["cnt"]) for r in cnt_rows}
                for cch in virtual_only:
                    cch["video_count"] = cnt_map.get(cch["channel_id"], 0)
                    items.append(cch)
        return items
    finally:
        conn.close()


@router.post("/channels", response_model=ReelChannelItem)
def post_channel(payload: ReelChannelCreate):
    try:
        cid, name, handle = resolve_youtube_channel(payload.channel_input)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    conn = get_reel_connection()
    try:
        sub_id = None
        source = "manual"
        if payload.subscribe_on_youtube:
            try:
                sub_id = subscribe_channel_oauth(conn, cid)
                source = "oauth"
            except YouTubeApiError as exc:
                raise _handle_yt_err(exc) from exc
        return upsert_channel(
            conn,
            channel_id=cid,
            title=name,
            handle=handle,
            folder_id=payload.folder_id,
            source=source,
            oauth_subscription_id=sub_id,
            preserve_folder=False,
        )
    finally:
        conn.close()


@router.patch("/channels/{channel_id}", response_model=ReelChannelItem)
def patch_channel(channel_id: str, payload: ReelChannelUpdate):
    conn = get_reel_connection()
    try:
        updated = update_channel(
            conn,
            channel_id,
            folder_id=payload.folder_id,
            clear_folder=payload.clear_folder,
            enabled=payload.enabled,
        )
        if updated:
            return updated
        cred_match = next(
            (c for c in load_credenza_suite_channels() if c["channel_id"] == channel_id),
            None,
        )
        if not cred_match:
            raise HTTPException(status_code=404, detail="Channel not found.")
        set_credenza_channel_folder(
            conn,
            channel_id,
            payload.folder_id,
            clear_folder=payload.clear_folder,
        )
        ov = get_credenza_folder_map(conn).get(channel_id)
        if ov:
            cred_match["folder_id"] = ov["folder_id"]
            cred_match["folder_name"] = ov["folder_name"]
            cred_match["folder_color"] = ov["folder_color"]
        else:
            cred_match["folder_id"] = None
            cred_match["folder_name"] = None
            cred_match["folder_color"] = None
        cnt = conn.execute(
            "SELECT COUNT(*) FROM reel_videos WHERE channel_id = ?",
            (channel_id,),
        ).fetchone()[0]
        cred_match["video_count"] = int(cnt)
        return cred_match
    finally:
        conn.close()


@router.delete("/channels/{channel_id}")
def remove_channel(channel_id: str, unsubscribe_on_youtube: bool = Query(default=False)):
    conn = get_reel_connection()
    try:
        row = conn.execute(
            "SELECT oauth_subscription_id FROM reel_channels WHERE channel_id = ?",
            (channel_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Channel not found.")
        sub_id = row["oauth_subscription_id"]
        if unsubscribe_on_youtube and sub_id:
            try:
                unsubscribe_channel_oauth(conn, sub_id)
            except YouTubeApiError as exc:
                raise _handle_yt_err(exc) from exc
        delete_channel(conn, channel_id)
        return {"deleted": channel_id, "unsubscribed": bool(unsubscribe_on_youtube and sub_id)}
    finally:
        conn.close()


@router.post("/channels/sync-oauth")
def post_sync_oauth_channels():
    conn = get_reel_connection()
    try:
        return sync_oauth_subscriptions(conn)
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.post("/channels/import-csv")
def post_import_channels_csv(payload: ReelCsvImportRequest):
    conn = get_reel_connection()
    try:
        return import_subscriptions_csv(conn, payload.csv_text, folder_id=payload.folder_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/channels/auto-categorize", response_model=ReelAutoCategorizeProposal)
def post_auto_categorize_channels(payload: Optional[ReelAutoCategorizeRequest] = None):
    conn = get_reel_connection()
    try:
        only_unfiled = bool(payload.only_unfiled) if payload is not None else True
        eff_credenza = (
            payload.include_credenza
            if (payload is not None and payload.include_credenza is not None)
            else (get_setting(conn, "include_credenza_channels", "0") == "1")
        )
        return propose_channel_categories(
            conn,
            only_unfiled=only_unfiled,
            include_credenza=eff_credenza,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/channels/apply-categorization")
def post_apply_channel_categorization(payload: ReelApplyCategorizationRequest):
    conn = get_reel_connection()
    try:
        return apply_channel_categories(
            conn,
            [a.model_dump() for a in payload.assignments],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


# ── Saved Topic Queries ───────────────────────────────────────────────────────


@router.get("/saved-queries", response_model=List[ReelSavedQueryItem])
def read_saved_queries():
    conn = get_reel_connection()
    try:
        return list_saved_queries(conn)
    finally:
        conn.close()


@router.post("/saved-queries", response_model=ReelSavedQueryItem)
def post_saved_query(payload: ReelSavedQueryCreate):
    conn = get_reel_connection()
    try:
        return create_saved_query(conn, payload.label or payload.query, payload.query)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/saved-queries/{query_id}")
def remove_saved_query(query_id: int):
    conn = get_reel_connection()
    try:
        if not delete_saved_query(conn, query_id):
            raise HTTPException(status_code=404, detail="Saved query not found.")
        return {"deleted": query_id}
    finally:
        conn.close()


# ── Feed & Search ─────────────────────────────────────────────────────────────


@router.get("/feed", response_model=ReelFeedResponse)
def read_feed(
    folder_id: Optional[str] = Query(default=None),
    channel_id: Optional[str] = Query(default=None),
    unwatched_only: bool = Query(default=False),
    hide_shorts: Optional[bool] = Query(default=None),
    include_credenza: Optional[bool] = Query(default=None),
    q: str = Query(default=""),
    duration_bucket: str = Query(default="all"),
    recency_days: Optional[int] = Query(default=None, ge=1, le=3650),
    sort_by: str = Query(default="newest"),
    limit: int = Query(default=60, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    refresh: bool = Query(default=False),
):
    conn = get_reel_connection()
    try:
        eff_hide_shorts = (
            hide_shorts if hide_shorts is not None else (get_setting(conn, "hide_shorts_default", "1") == "1")
        )
        eff_credenza = (
            include_credenza
            if include_credenza is not None
            else (get_setting(conn, "include_credenza_channels", "0") == "1")
        )
        sync_errors: List[str] = []
        enriched_count = 0
        if refresh:
            res = sync_feed(conn, include_credenza=eff_credenza)
            sync_errors = res["sync_errors"]
            enriched_count = res["enriched_count"]

        items, total = query_feed_videos(
            conn,
            folder_id=folder_id,
            channel_id=channel_id,
            unwatched_only=unwatched_only,
            hide_shorts=eff_hide_shorts,
            include_credenza=eff_credenza,
            search_q=q,
            duration_bucket=duration_bucket,
            recency_days=recency_days,
            sort_by=sort_by,
            limit=limit,
            offset=offset,
        )
        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "last_feed_sync_at": get_setting(conn, "last_feed_sync_at") or None,
            "enriched_count": enriched_count,
            "sync_errors": sync_errors,
        }
    finally:
        conn.close()


@router.get("/hubs", response_model=ReelTopicHubsResponse)
def read_topic_hubs(
    unwatched_only: bool = Query(default=True),
    hide_shorts: Optional[bool] = Query(default=None),
    include_credenza: Optional[bool] = Query(default=None),
    per_folder: int = Query(default=4, ge=1, le=12),
):
    conn = get_reel_connection()
    try:
        eff_hide_shorts = (
            hide_shorts if hide_shorts is not None else (get_setting(conn, "hide_shorts_default", "1") == "1")
        )
        eff_credenza = (
            include_credenza
            if include_credenza is not None
            else (get_setting(conn, "include_credenza_channels", "0") == "1")
        )
        shelves = get_topic_hubs(
            conn,
            unwatched_only=unwatched_only,
            hide_shorts=eff_hide_shorts,
            per_folder=per_folder,
            include_credenza=eff_credenza,
        )
        return {"shelves": shelves}
    finally:
        conn.close()


@router.get("/local-search", response_model=ReelLocalSearchResponse)
def get_local_search(
    q: str = Query(default=""),
    limit: int = Query(default=30, ge=1, le=100),
):
    conn = get_reel_connection()
    try:
        return local_search(conn, q, limit=limit)
    finally:
        conn.close()


@router.post("/feed/refresh")
def post_feed_refresh(include_credenza: Optional[bool] = Query(default=None)):
    conn = get_reel_connection()
    try:
        eff_credenza = (
            include_credenza
            if include_credenza is not None
            else (get_setting(conn, "include_credenza_channels", "0") == "1")
        )
        return sync_feed(conn, include_credenza=eff_credenza)
    finally:
        conn.close()


@router.get("/search", response_model=ReelSearchResponse)
def get_search(
    q: str = Query(default=""),
    type: str = Query(default="video"),
    order: str = Query(default="relevance"),
    duration: str = Query(default="any"),
    published_after: Optional[str] = Query(default=None),
    channel_id: Optional[str] = Query(default=None),
    page_token: Optional[str] = Query(default=None),
    max_results: int = Query(default=24, ge=1, le=50),
):
    conn = get_reel_connection()
    try:
        return search_youtube(
            conn,
            q,
            search_type=type,
            order=order,
            duration=duration,
            published_after=published_after,
            channel_id=channel_id,
            max_results=max_results,
            page_token=page_token,
        )
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.post("/resolve-url", response_model=ReelResolveUrlResponse)
def post_resolve_url(payload: ReelResolveUrlRequest):
    conn = get_reel_connection()
    try:
        return resolve_any_youtube_url(conn, payload.url)
    except (ValueError, YouTubeApiError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


# ── Videos, Transcript, SponsorBlock, Comments, AI Brief ──────────────────────


@router.get("/videos/{video_id}", response_model=ReelVideoDetailResponse)
def read_video_detail(video_id: str, refresh: bool = Query(default=False)):
    conn = get_reel_connection()
    try:
        return get_video_detail(conn, video_id, refresh=refresh)
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.patch("/videos/{video_id}/state")
def patch_video_state(video_id: str, payload: ReelVideoStateUpdate):
    conn = get_reel_connection()
    try:
        return update_video_state(
            conn,
            video_id,
            position_sec=payload.position_sec,
            duration_sec=payload.duration_sec,
            watched=payload.watched,
            touch_played=payload.touch_played,
        )
    finally:
        conn.close()


@router.post("/videos/{video_id}/rate")
def post_video_rate(video_id: str, payload: ReelVideoRateRequest):
    conn = get_reel_connection()
    try:
        return rate_video(conn, video_id, payload.rating)
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.get("/videos/{video_id}/transcript", response_model=ReelTranscriptResponse)
def read_video_transcript(video_id: str):
    conn = get_reel_connection()
    try:
        return get_transcript_and_chapters(conn, video_id)
    finally:
        conn.close()


@router.get("/videos/{video_id}/sponsorblock", response_model=ReelSponsorBlockResponse)
def read_video_sponsorblock(video_id: str, force: bool = Query(default=False)):
    conn = get_reel_connection()
    try:
        return get_sponsorblock_segments(conn, video_id, force=force)
    finally:
        conn.close()


@router.get("/videos/{video_id}/comments", response_model=ReelCommentsResponse)
def read_video_comments(
    video_id: str,
    order: str = Query(default="relevance"),
    max_results: int = Query(default=25, ge=1, le=50),
    force: bool = Query(default=False),
):
    conn = get_reel_connection()
    try:
        return get_video_comments(conn, video_id, order=order, max_results=max_results, force=force)
    finally:
        conn.close()


@router.post("/videos/{video_id}/ai-brief", response_model=ReelAiBriefResponse)
def post_video_ai_brief(video_id: str, payload: Optional[ReelAiBriefRequest] = None):
    conn = get_reel_connection()
    try:
        return generate_video_ai_brief(conn, video_id, force=bool(payload.force) if payload else False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/videos/{video_id}/audio-info")
async def read_video_audio_info(video_id: str, force: bool = Query(default=False)):
    try:
        meta = await asyncio.to_thread(resolve_audio_stream, video_id, force)
        return {
            "video_id": meta["video_id"],
            "available": True,
            "content_type": meta["content_type"],
            "content_length": meta["content_length"],
            "duration_sec": meta["duration_sec"],
            "title": meta["title"],
            "channel_title": meta["channel_title"],
            "thumbnail_url": meta["thumbnail_url"],
            "stream_url": f"/api/reel/videos/{meta['video_id']}/audio-stream",
        }
    except Exception as exc:
        return {
            "video_id": video_id,
            "available": False,
            "error": str(exc),
        }


@router.api_route("/videos/{video_id}/audio-stream", methods=["GET", "HEAD"])
async def stream_video_audio(video_id: str, request: Request):
    return await build_audio_stream_response(
        video_id,
        range_header=request.headers.get("range"),
        head_only=(request.method == "HEAD"),
    )


class ReelSaveZettelRequest(BaseModel):
    generate_brief: bool = True


@router.post("/videos/{video_id}/save-zettel")
def post_video_save_zettel(video_id: str, payload: Optional[ReelSaveZettelRequest] = None):
    gen_brief = True if payload is None else bool(payload.generate_brief)
    rconn = get_reel_connection()
    try:
        detail = get_video_detail(rconn, video_id)
        brief_data: Optional[Dict[str, Any]] = None
        if detail.get("has_brief") or gen_brief:
            try:
                brief_data = generate_video_ai_brief(rconn, video_id, force=False)
            except Exception:
                brief_data = None
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        rconn.close()

    vid_title = str(detail.get("title") or video_id).strip()
    channel_title = str(detail.get("channel_title") or "YouTube").strip()
    yt_url = f"https://www.youtube.com/watch?v={video_id}"
    lines: List[str] = []
    if brief_data and brief_data.get("summary"):
        lines.append(str(brief_data["summary"]).strip())
        takeaways = [str(t).strip() for t in (brief_data.get("takeaways") or []) if str(t).strip()]
        if takeaways:
            lines.append("")
            lines.append("Key Takeaways:")
            for t in takeaways[:8]:
                lines.append(f"- {t}")
    else:
        desc = str(detail.get("description") or "").strip()
        if desc:
            lines.append(desc[:900])
        else:
            lines.append(f"Saved video from {channel_title}.")
    lines.append("")
    lines.append(f"Source: {yt_url} ({channel_title})")
    content = "\n".join(lines)[:2000]

    channel_slug = re.sub(r"[^a-z0-9]+", "-", channel_title.lower()).strip("-")[:32]
    tags = ["reel", "youtube"]
    if channel_slug:
        tags.append(channel_slug)

    mconn = get_connection()
    try:
        mem = create_memory(
            mconn,
            category="note",
            title=f"Reel: {vid_title[:105]}",
            content=content,
            importance=3,
            pinned=False,
            source="reel",
            status="active",
            entity_tags=tags,
        )
        try:
            from ...core.metis_semantic import rebuild_memory_links

            rebuild_memory_links(mconn)
        except Exception:
            pass
        try:
            from ...core.metis_sleep_v2 import sync_mnemosyne_vault

            sync_mnemosyne_vault(mconn)
        except Exception:
            pass
        return {
            "ok": True,
            "memory_id": mem["id"],
            "title": mem["title"],
            "used_brief": bool(brief_data and brief_data.get("summary")),
            "target_hash": "#/metis?tab=zettel",
        }
    finally:
        mconn.close()


# ── Continue Watching & Suite Pulse ───────────────────────────────────────────


@router.get("/continue-watching")
def read_continue_watching(limit: int = Query(default=12, ge=1, le=50)):
    conn = get_reel_connection()
    try:
        return {"items": list_continue_watching(conn, limit=limit)}
    finally:
        conn.close()


@router.get("/suite-pulse")
def read_suite_pulse():
    conn = get_reel_connection()
    try:
        return get_suite_pulse(conn)
    finally:
        conn.close()


# ── Queue ─────────────────────────────────────────────────────────────────────


@router.get("/queue", response_model=List[ReelQueueItem])
def read_queue():
    conn = get_reel_connection()
    try:
        return list_queue(conn)
    finally:
        conn.close()


@router.post("/queue", response_model=ReelQueueItem)
def post_queue(payload: ReelQueueAddRequest):
    conn = get_reel_connection()
    try:
        title = payload.title
        ch_id = payload.channel_id
        ch_title = payload.channel_title
        thumb = payload.thumbnail_url
        dur = payload.duration_sec
        if not title:
            detail = get_video_detail(conn, payload.video_id)
            title = detail["title"]
            ch_id = ch_id or detail.get("channel_id")
            ch_title = ch_title or detail.get("channel_title")
            thumb = thumb or detail.get("thumbnail_url")
            dur = dur or detail.get("duration_sec")
        return add_to_queue(
            conn,
            video_id=payload.video_id,
            title=title or payload.video_id,
            channel_id=ch_id,
            channel_title=ch_title or "YouTube",
            thumbnail_url=thumb,
            duration_sec=dur,
        )
    finally:
        conn.close()


@router.post("/queue/reorder", response_model=List[ReelQueueItem])
def post_queue_reorder(payload: ReelQueueReorderRequest):
    conn = get_reel_connection()
    try:
        return reorder_queue(conn, payload.video_ids)
    finally:
        conn.close()


@router.delete("/queue/{video_id}")
def delete_queue_item(video_id: str):
    conn = get_reel_connection()
    try:
        if not remove_from_queue(conn, video_id):
            raise HTTPException(status_code=404, detail="Video not in queue.")
        return {"removed": video_id}
    finally:
        conn.close()


@router.delete("/queue")
def delete_all_queue():
    conn = get_reel_connection()
    try:
        count = clear_queue(conn)
        return {"cleared": count}
    finally:
        conn.close()


# ── Playlists & Library ───────────────────────────────────────────────────────


@router.get("/playlists", response_model=List[ReelPlaylistItem])
def read_playlists(force: bool = Query(default=False)):
    conn = get_reel_connection()
    try:
        return list_my_playlists(conn, force=force)
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.get("/playlists/{playlist_id}/items", response_model=ReelPlaylistItemsResponse)
def read_playlist_items(playlist_id: str, page_token: Optional[str] = Query(default=None)):
    conn = get_reel_connection()
    try:
        return get_playlist_items(conn, playlist_id, page_token=page_token)
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.post("/playlists/{playlist_id}/items")
def post_playlist_item(playlist_id: str, payload: ReelPlaylistAddRequest):
    conn = get_reel_connection()
    try:
        return add_video_to_playlist(conn, playlist_id, payload.video_id)
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.delete("/playlists/{playlist_id}/items/{playlist_item_id}")
def delete_playlist_item(playlist_id: str, playlist_item_id: str):
    conn = get_reel_connection()
    try:
        remove_playlist_item(conn, playlist_item_id, playlist_id=playlist_id)
        return {"removed": playlist_item_id}
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.get("/library/liked")
def read_library_liked(page_token: Optional[str] = Query(default=None)):
    conn = get_reel_connection()
    try:
        return get_liked_videos(conn, page_token=page_token)
    except YouTubeApiError as exc:
        raise _handle_yt_err(exc) from exc
    finally:
        conn.close()


@router.get("/library/history")
def read_library_history(limit: int = Query(default=80, ge=1, le=200)):
    conn = get_reel_connection()
    try:
        return {"items": list_watch_history(conn, limit=limit)}
    finally:
        conn.close()


@router.get("/library/briefs", response_model=List[ReelAiBriefResponse])
def read_library_briefs(limit: int = Query(default=80, ge=1, le=200)):
    conn = get_reel_connection()
    try:
        return list_saved_briefs(conn, limit=limit)
    finally:
        conn.close()
