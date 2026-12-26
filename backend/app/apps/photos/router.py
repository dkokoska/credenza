from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import json
import mimetypes
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from PIL import Image, ImageOps

from ...core.database import get_connection as get_core_connection, save_core_settings
from .ai_studio import (
    analyze_photos_vision,
    pick_burst_winner_with_vision,
    run_generative_photo_edit,
    verify_document_candidates_local,
)
from .db import (
    get_configured_photos_root,
    get_photos_auto_trash_on_scan,
    get_photos_connection,
    init_photos_db,
    list_albums,
    permanent_delete_photo_by_id,
    photos_faces_thumbs_dir,
    photos_thumbs_dir,
    resolve_photos_root,
    restore_photo_by_id,
    row_to_photo_item,
    attach_people_names,
    sync_photo_fts,
    trash_photo_by_id,
)
from .explore import (
    _escape_like_json_tag,
    create_smart_topic,
    delete_smart_topic,
    get_curated_memories,
    get_places_and_trips,
    get_subjects_summary,
)
from .faces import (
    auto_tag_faces_to_named_people,
    consolidate_duplicate_named_people,
    get_face_scan_progress,
    get_last_face_autotag_batch,
    get_photo_faces,
    list_people,
    list_person_faces,
    merge_people,
    reassign_face,
    scan_faces_batch,
    start_background_face_scan,
    undo_face_autotag,
    update_person,
)
from .quality import classify_auto_trash_candidate, evaluate_photo_showcase_quality, scan_document_clutter
from .similarity import (
    find_similar_photos,
    get_visual_index_status,
    index_visual_embeddings_batch,
    start_background_visual_index,
)
from .imaging import (
    _open_display_image,
    apply_edit_recipe_pil,
    generate_thumbnails,
    has_ffmpeg_video_support,
)
from .indexer import (
    _parse_iso_dt_fields,
    find_duplicate_and_burst_groups,
    get_import_progress,
    get_scan_progress,
    import_takeout_archive_or_dir,
    infer_datetime_from_path,
    ingest_uploaded_file,
    scan_photos_library,
    start_background_scan,
    start_background_takeout_import,
)
from .integrations import (
    build_parlor_pack_from_photos,
    build_phone_drop_qr,
    cast_slideshow_to_tv,
    create_album_from_trip,
    match_photos_for_trip,
)
from .models import (
    DocumentClutterScanRequest,
    DocumentClutterScanResponse,
    DocumentLocalVerifyRequest,
    FaceAutoTagRequest,
    FaceAutoTagResponse,
    FaceAutoTagUndoRequest,
    FaceReassignRequest,
    FaceScanRequest,
    ParlorPhotoPackRequest,
    ParlorPhotoPackResponse,
    PersonMergeRequest,
    PersonUpdateRequest,
    PhoneDropInfoResponse,
    PhotoAiGenerateRequest,
    PhotoAlbum,
    PhotoAlbumCreate,
    PhotoAlbumItemsModify,
    PhotoAlbumUpdate,
    PhotoAutoTrashRequest,
    PhotoAutoTrashResponse,
    PhotoBatchUpdateRequest,
    PhotoBurstAiPickRequest,
    PhotoBurstAiPickResponse,
    PhotoDateRepairRequest,
    PhotoDuplicateResolveRequest,
    PhotoDuplicatesResponse,
    PhotoEditRecipe,
    PhotoExportRequest,
    PhotoFacetBucket,
    PhotoFacetsResponse,
    PhotoFolderNode,
    PhotoItem,
    PhotoItemPatch,
    PhotoLibraryStats,
    PhotoListResponse,
    PhotoMemoriesResponse,
    PhotosSettingsUpdate,
    PhotoVisionAnalyzeRequest,
    SimilarPhotosResponse,
    SmartTopicCreateRequest,
    TakeoutImportRequest,
    TimelineBucket,
    TripPhotoMatchesResponse,
    TvCastPhotosRequest,
    TvCastPhotosResponse,
    TvDeviceCreateRequest,
    TvPinPairRequest,
    TvSessionControlRequest,
    TvSessionStartRequest,
    VisualIndexStartRequest,
)
from ...apps.watchroom.firetv import add_tv_device, delete_tv_device
from .tv_cast import (
    control_cast_session,
    discover_lan_tv_devices,
    finish_appletv_pairing,
    get_cast_session_state,
    list_darkroom_tv_devices,
    start_appletv_pairing,
    start_cast_session,
)

router = APIRouter(prefix="/api/photos", tags=["photos"])

_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


def _vault_ctx():
    core_conn = get_core_connection()
    try:
        configured = get_configured_photos_root(core_conn)
        active_root, is_fallback = resolve_photos_root(core_conn)
        return configured, active_root, is_fallback
    finally:
        core_conn.close()


@router.get("/status", response_model=PhotoLibraryStats)
def read_photos_status():
    configured, active_root, is_fallback = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        today_md = datetime.now(timezone.utc).strftime("%m-%d")
        row = conn.execute(
            """
            SELECT
                COUNT(CASE WHEN trashed = 0 THEN 1 END) AS total_items,
                COUNT(CASE WHEN trashed = 0 AND media_type = 'photo' THEN 1 END) AS photo_count,
                COUNT(CASE WHEN trashed = 0 AND media_type = 'raw' THEN 1 END) AS raw_count,
                COUNT(CASE WHEN trashed = 0 AND media_type = 'video' THEN 1 END) AS video_count,
                COUNT(CASE WHEN trashed = 0 AND favorite = 1 THEN 1 END) AS favorite_count,
                COUNT(CASE WHEN trashed = 0 AND has_edits = 1 THEN 1 END) AS edited_count,
                COUNT(CASE WHEN trashed = 0 AND parent_id IS NOT NULL THEN 1 END) AS creations_count,
                COUNT(CASE WHEN trashed = 0 AND gps_lat IS NOT NULL THEN 1 END) AS geotagged_count,
                COUNT(CASE WHEN trashed = 0 AND ai_analyzed_at IS NOT NULL AND ai_analyzed_at != '' THEN 1 END) AS analyzed_count,
                COUNT(CASE WHEN trashed = 1 THEN 1 END) AS trashed_count,
                COUNT(CASE WHEN trashed = 0 AND month_day = ? THEN 1 END) AS on_this_day_count,
                COALESCE(SUM(CASE WHEN trashed = 0 THEN file_size ELSE 0 END), 0) AS total_bytes
            FROM photos
            """,
            (today_md,),
        ).fetchone()
        album_cnt = int(conn.execute("SELECT COUNT(*) FROM photo_albums").fetchone()[0])
        return PhotoLibraryStats(
            configured_root=configured,
            active_root=str(active_root),
            using_fallback_root=is_fallback,
            total_items=int(row["total_items"] or 0),
            photo_count=int(row["photo_count"] or 0),
            raw_count=int(row["raw_count"] or 0),
            video_count=int(row["video_count"] or 0),
            favorite_count=int(row["favorite_count"] or 0),
            edited_count=int(row["edited_count"] or 0),
            creations_count=int(row["creations_count"] or 0),
            geotagged_count=int(row["geotagged_count"] or 0),
            analyzed_count=int(row["analyzed_count"] or 0),
            trashed_count=int(row["trashed_count"] or 0),
            on_this_day_count=int(row["on_this_day_count"] or 0),
            album_count=album_cnt,
            total_bytes=int(row["total_bytes"] or 0),
            auto_trash_on_scan=get_photos_auto_trash_on_scan(),
        )
    finally:
        conn.close()


@router.put("/settings", response_model=PhotoLibraryStats)
def update_photos_settings(payload: PhotosSettingsUpdate):
    if payload.photos_library_root is None and payload.auto_trash_on_scan is None:
        raise HTTPException(
            status_code=400,
            detail="Provide photos_library_root or auto_trash_on_scan.",
        )

    if payload.auto_trash_on_scan is not None:
        core_conn = get_core_connection()
        try:
            save_core_settings(
                core_conn,
                {"photos_auto_trash_on_scan": bool(payload.auto_trash_on_scan)},
            )
        finally:
            core_conn.close()

    if payload.photos_library_root is not None:
        target_str = (payload.photos_library_root or "").strip()
        if not target_str:
            raise HTTPException(status_code=400, detail="photos_library_root is required.")
        target_path = Path(target_str).expanduser()
        try:
            init_photos_db(target_path)
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"Cannot initialize vault at '{target_str}': {exc}") from exc

        core_conn = get_core_connection()
        try:
            save_core_settings(core_conn, {"photos_library_root": str(target_path)})
        finally:
            core_conn.close()

        scan_photos_library(target_path)

    return read_photos_status()


@router.post("/scan")
@router.post("/update-vault")
def trigger_photos_scan(
    force_rehash: bool = Query(default=False),
    background: bool = Query(default=False),
):
    _, active_root, _ = _vault_ctx()
    if background:
        return start_background_scan(active_root, force_rehash=force_rehash)
    res = scan_photos_library(active_root, force_rehash=force_rehash)
    return {"ok": True, **res}


@router.get("/scan/status")
def read_scan_status():
    return get_scan_progress()


@router.get("/facets", response_model=PhotoFacetsResponse)
def read_photos_facets():
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        cam_rows = conn.execute(
            """
            SELECT camera_model, COUNT(*) AS cnt
            FROM photos
            WHERE trashed = 0
            GROUP BY camera_model
            ORDER BY cnt DESC, camera_model ASC
            LIMIT 25
            """
        ).fetchall()
        cameras = [
            PhotoFacetBucket(
                value=str(r["camera_model"]) if str(r["camera_model"] or "").strip() else "__unknown__",
                label=str(r["camera_model"]).strip() or "No Camera EXIF",
                count=int(r["cnt"]),
            )
            for r in cam_rows
        ]

        loc_rows = conn.execute(
            """
            SELECT location_label, COUNT(*) AS cnt
            FROM photos
            WHERE trashed = 0
            GROUP BY location_label
            ORDER BY cnt DESC, location_label ASC
            LIMIT 25
            """
        ).fetchall()
        locations = [
            PhotoFacetBucket(
                value=str(r["location_label"]) if str(r["location_label"] or "").strip() else "__unknown__",
                label=str(r["location_label"]).strip() or "No Location",
                count=int(r["cnt"]),
            )
            for r in loc_rows
        ]

        flag_rows = conn.execute(
            "SELECT flag, COUNT(*) AS cnt FROM photos WHERE trashed = 0 GROUP BY flag"
        ).fetchall()
        flags = {"pick": 0, "reject": 0, "unflagged": 0}
        for r in flag_rows:
            k = str(r["flag"] or "unflagged")
            flags[k] = int(r["cnt"])

        mt_rows = conn.execute(
            "SELECT media_type, COUNT(*) AS cnt FROM photos WHERE trashed = 0 GROUP BY media_type"
        ).fetchall()
        media_types = {str(r["media_type"] or "photo"): int(r["cnt"]) for r in mt_rows}

        counts_row = conn.execute(
            """
            SELECT
                COUNT(CASE WHEN trashed = 0 AND (gps_lat IS NULL OR gps_lon IS NULL) THEN 1 END) AS no_gps,
                COUNT(CASE WHEN trashed = 0 AND camera_make = '' AND camera_model = '' THEN 1 END) AS no_cam,
                COUNT(CASE WHEN trashed = 1 THEN 1 END) AS trashed_cnt
            FROM photos
            """
        ).fetchone()
        scene_rows = conn.execute(
            """
            SELECT LOWER(TRIM(ai_scene)) AS scene_key, COUNT(*) AS cnt
            FROM photos
            WHERE trashed = 0 AND TRIM(ai_scene) != ''
            GROUP BY scene_key
            ORDER BY cnt DESC, scene_key ASC
            LIMIT 25
            """
        ).fetchall()
        scenes = [
            PhotoFacetBucket(
                value=str(r["scene_key"]),
                label=str(r["scene_key"]).replace("_", " ").title(),
                count=int(r["cnt"]),
            )
            for r in scene_rows
        ]

        people_rows = conn.execute(
            """
            SELECT pp.id, pp.name, COUNT(DISTINCT pf.photo_id) AS cnt
            FROM photo_people pp
            JOIN photo_faces pf ON pf.person_id = pp.id
            JOIN photos p ON p.id = pf.photo_id
            WHERE p.trashed = 0 AND pp.hidden = 0 AND TRIM(pp.name) != ''
            GROUP BY pp.id
            ORDER BY cnt DESC, pp.name COLLATE NOCASE ASC
            LIMIT 25
            """
        ).fetchall()
        people = [
            PhotoFacetBucket(
                value=str(int(r["id"])),
                label=str(r["name"]),
                count=int(r["cnt"]),
            )
            for r in people_rows
        ]

        return PhotoFacetsResponse(
            cameras=cameras,
            locations=locations,
            scenes=scenes,
            people=people,
            flags=flags,
            media_types=media_types,
            no_gps_count=int(counts_row["no_gps"] or 0),
            no_exif_camera_count=int(counts_row["no_cam"] or 0),
            trashed_count=int(counts_row["trashed_cnt"] or 0),
        )
    finally:
        conn.close()


@router.get("/timeline-buckets", response_model=List[TimelineBucket])
def read_timeline_buckets(
    media_type: Optional[str] = Query(default=None),
    favorites_only: bool = Query(default=False),
):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        where = ["trashed = 0"]
        params: List[Any] = []
        if media_type and media_type in ("photo", "raw", "video"):
            where.append("media_type = ?")
            params.append(media_type)
        if favorites_only:
            where.append("favorite = 1")
        rows = conn.execute(
            f"""
            SELECT year_month, COUNT(*) AS cnt
            FROM photos
            WHERE {' AND '.join(where)}
            GROUP BY year_month
            ORDER BY year_month DESC
            """,
            params,
        ).fetchall()
        return [
            TimelineBucket(
                year_month=str(r["year_month"]),
                year=str(r["year_month"])[:4],
                month=str(r["year_month"])[5:7],
                count=int(r["cnt"]),
            )
            for r in rows
            if r["year_month"]
        ]
    finally:
        conn.close()


@router.get("/folders", response_model=List[PhotoFolderNode])
def read_folder_tree():
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        rows = conn.execute(
            """
            SELECT folder_rel, COUNT(*) AS cnt
            FROM photos
            WHERE trashed = 0
            GROUP BY folder_rel
            ORDER BY folder_rel ASC
            """
        ).fetchall()
        return [
            PhotoFolderNode(
                folder_rel=str(r["folder_rel"] or ""),
                label=str(r["folder_rel"] or "") or "(Vault Root)",
                count=int(r["cnt"]),
            )
            for r in rows
        ]
    finally:
        conn.close()


def _build_fts_match_expr(raw_q: str) -> str:
    tokens = _FTS_TOKEN_RE.findall(raw_q or "")
    if not tokens:
        return ""
    return " ".join(f"{t}*" for t in tokens[:8])


@router.get("/items", response_model=PhotoListResponse)
def list_photos_items(
    q: Optional[str] = Query(default=None),
    album_id: Optional[int] = Query(default=None),
    folder: Optional[str] = Query(default=None),
    year_month: Optional[str] = Query(default=None),
    anchor_year_month: Optional[str] = Query(default=None),
    on_this_day: bool = Query(default=False),
    favorites_only: bool = Query(default=False),
    min_rating: int = Query(default=0, ge=0, le=5),
    flag: Optional[str] = Query(default=None),
    media_type: Optional[str] = Query(default=None),
    has_gps: Optional[bool] = Query(default=None),
    has_edits: Optional[bool] = Query(default=None),
    creations_only: bool = Query(default=False),
    parent_id: Optional[int] = Query(default=None),
    trashed: bool = Query(default=False),
    trash_reason_only: bool = Query(default=False),
    camera_model: Optional[str] = Query(default=None),
    location_label: Optional[str] = Query(default=None),
    person_id: Optional[int] = Query(default=None),
    scene: Optional[str] = Query(default=None),
    tag: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    no_camera_exif: bool = Query(default=False),
    hide_rejects: bool = Query(default=False),
    clean_showcase: bool = Query(default=False),
    sort_by: str = Query(default="captured_at"),
    sort_dir: str = Query(default="desc"),
    random_seed: int = Query(default=1),
    limit: int = Query(default=120, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        joins: List[str] = []
        where: List[str] = ["p.trashed = ?"]
        params: List[Any] = [1 if trashed else 0]

        if trashed and trash_reason_only:
            where.append("COALESCE(p.trash_reason, '') != ''")

        if q and q.strip():
            match_expr = _build_fts_match_expr(q.strip())
            if match_expr:
                joins.append("JOIN photos_fts fts ON fts.rowid = p.id")
                where.append("photos_fts MATCH ?")
                params.append(match_expr)

        if album_id is not None:
            joins.append("JOIN photo_album_items ai ON ai.photo_id = p.id")
            where.append("ai.album_id = ?")
            params.append(int(album_id))

        if folder is not None:
            clean_folder = folder.strip()
            if clean_folder == "__root__":
                where.append("p.folder_rel = ''")
            else:
                where.append("(p.folder_rel = ? OR p.folder_rel LIKE ?)")
                params.extend([clean_folder, f"{clean_folder}/%"])

        if year_month and year_month.strip():
            where.append("p.year_month = ?")
            params.append(year_month.strip())

        if on_this_day:
            today_md = datetime.now(timezone.utc).strftime("%m-%d")
            where.append("p.month_day = ?")
            params.append(today_md)

        if favorites_only:
            where.append("p.favorite = 1")

        if min_rating > 0:
            where.append("p.rating >= ?")
            params.append(int(min_rating))

        if flag and flag in ("unflagged", "pick", "reject"):
            where.append("p.flag = ?")
            params.append(flag)
        elif hide_rejects or clean_showcase:
            where.append("p.flag != 'reject'")

        if media_type and media_type in ("photo", "raw", "video"):
            where.append("p.media_type = ?")
            params.append(media_type)
        elif clean_showcase:
            where.append("p.media_type = 'photo'")

        if has_gps is True:
            where.append("p.gps_lat IS NOT NULL AND p.gps_lon IS NOT NULL")
        elif has_gps is False:
            where.append("p.gps_lat IS NULL")

        if has_edits is True:
            where.append("p.has_edits = 1")

        if creations_only:
            where.append("p.parent_id IS NOT NULL")

        if parent_id is not None:
            where.append("p.parent_id = ?")
            params.append(int(parent_id))

        if camera_model is not None and camera_model.strip():
            if camera_model.strip() == "__unknown__":
                where.append("p.camera_model = ''")
            else:
                where.append("p.camera_model = ?")
                params.append(camera_model.strip())

        if location_label is not None and location_label.strip():
            if location_label.strip() == "__unknown__":
                where.append("p.location_label = ''")
            else:
                where.append("p.location_label = ?")
                params.append(location_label.strip())

        if no_camera_exif:
            where.append("p.camera_make = '' AND p.camera_model = ''")

        if person_id is not None:
            joins.append("JOIN photo_faces pf_f ON pf_f.photo_id = p.id")
            where.append("pf_f.person_id = ?")
            params.append(int(person_id))

        if scene is not None and scene.strip():
            where.append("LOWER(TRIM(p.ai_scene)) = LOWER(?)")
            params.append(scene.strip())

        if tag is not None and tag.strip():
            pat = _escape_like_json_tag(tag.strip())
            where.append(
                "(LOWER(p.ai_tags_json) LIKE ? ESCAPE '\\' OR LOWER(p.user_tags_json) LIKE ? ESCAPE '\\')"
            )
            params.extend([pat, pat])

        if date_from is not None and date_from.strip():
            where.append("p.captured_date >= ?")
            params.append(date_from.strip())

        if date_to is not None and date_to.strip():
            where.append("p.captured_date <= ?")
            params.append(date_to.strip())

        direction = "ASC" if (sort_dir or "").strip().lower() == "asc" else "DESC"
        sb = (sort_by or "captured_at").strip().lower()
        order_params: List[Any] = []
        if sb == "imported_at":
            order_sql = f"p.created_at {direction}, p.id {direction}"
        elif sb == "file_mtime":
            order_sql = f"p.file_mtime {direction}, p.id {direction}"
        elif sb == "filename":
            order_sql = f"p.filename COLLATE NOCASE {direction}, p.id {direction}"
        elif sb == "folder":
            order_sql = f"p.folder_rel COLLATE NOCASE {direction}, p.filename COLLATE NOCASE {direction}, p.id {direction}"
        elif sb == "rating":
            order_sql = f"p.rating {direction}, p.favorite {direction}, p.captured_at DESC, p.id DESC"
        elif sb == "sharpness":
            order_sql = f"p.sharpness {direction}, p.id {direction}"
        elif sb == "file_size":
            order_sql = f"p.file_size {direction}, p.id {direction}"
        elif sb == "resolution":
            order_sql = f"(p.width * p.height) {direction}, p.file_size {direction}, p.id {direction}"
        elif sb == "random":
            seed_val = (abs(int(random_seed)) + 1) & 0x7FFFFFFF
            order_sql = "((p.id * 1103515245 + ?) & 2147483647) ASC, p.id ASC"
            order_params.append(seed_val)
        else:
            order_sql = f"p.captured_at {direction}, p.id {direction}"

        join_sql = " ".join(joins)
        where_sql = " AND ".join(where)
        total = int(
            conn.execute(f"SELECT COUNT(DISTINCT p.id) FROM photos p {join_sql} WHERE {where_sql}", params).fetchone()[0]
        )
        anchor_ym = (anchor_year_month or "").strip()
        effective_offset = int(offset)
        if anchor_ym and not (year_month and year_month.strip()) and effective_offset == 0 and total > 0:
            cmp_op = "<" if direction == "ASC" else ">"
            preceding = int(
                conn.execute(
                    f"SELECT COUNT(DISTINCT p.id) FROM photos p {join_sql} WHERE {where_sql} AND p.year_month {cmp_op} ?",
                    [*params, anchor_ym],
                ).fetchone()[0]
            )
            effective_offset = min(preceding, max(0, total - 1))

        if clean_showcase:
            scan_limit = max(
                min(1500, max(limit * 4, int(offset) + limit * 3)),
                int(offset) + limit,
            )
            candidate_rows = conn.execute(
                f"""
                SELECT DISTINCT p.*,
                       (SELECT COUNT(*) FROM photo_faces f WHERE f.photo_id = p.id) AS face_count
                FROM photos p {join_sql}
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ?
                """,
                [*params, *order_params, scan_limit],
            ).fetchall()
            eligible_rows = [r for r in candidate_rows if evaluate_photo_showcase_quality(r)[0]]
            eligible_total = len(eligible_rows)
            paged_rows = eligible_rows[int(offset) : int(offset) + limit]
            items = attach_people_names(conn, [row_to_photo_item(r) for r in paged_rows])
            return PhotoListResponse(
                items=items,
                total=eligible_total,
                offset=int(offset),
                limit=limit,
                has_more=(int(offset) + len(items)) < eligible_total,
            )

        rows = conn.execute(
            f"""
            SELECT DISTINCT p.*
            FROM photos p {join_sql}
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            [*params, *order_params, limit, effective_offset],
        ).fetchall()
        items = attach_people_names(conn, [row_to_photo_item(r) for r in rows])
        return PhotoListResponse(
            items=items,
            total=total,
            offset=effective_offset,
            limit=limit,
            has_more=(effective_offset + len(items)) < total,
        )
    finally:
        conn.close()


@router.get("/items/{photo_id}", response_model=PhotoItem)
def read_photo_item(photo_id: int):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        row = conn.execute("SELECT * FROM photos WHERE id = ?", (int(photo_id),)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Photo not found.")
        return attach_people_names(conn, [row_to_photo_item(row)])[0]
    finally:
        conn.close()


@router.patch("/items/{photo_id}", response_model=PhotoItem)
def patch_photo_item(photo_id: int, payload: PhotoItemPatch):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        row = conn.execute("SELECT * FROM photos WHERE id = ?", (int(photo_id),)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Photo not found.")

        updates: List[str] = []
        params: List[Any] = []
        if payload.rating is not None:
            updates.append("rating = ?")
            params.append(int(payload.rating))
        if payload.flag is not None:
            if payload.flag not in ("unflagged", "pick", "reject"):
                raise HTTPException(status_code=400, detail="flag must be unflagged, pick, or reject.")
            updates.append("flag = ?")
            params.append(payload.flag)
        if payload.favorite is not None:
            updates.append("favorite = ?")
            params.append(1 if payload.favorite else 0)
        if payload.user_tags is not None:
            cleaned = [str(t).strip()[:40] for t in payload.user_tags if str(t).strip()]
            updates.append("user_tags_json = ?")
            params.append(json.dumps(list(dict.fromkeys(cleaned))))
        if payload.notes is not None:
            updates.append("notes = ?")
            params.append(payload.notes.strip())
        if payload.location_label is not None:
            updates.append("location_label = ?")
            params.append(payload.location_label.strip())
        if payload.captured_at is not None and payload.captured_at.strip():
            raw_cap = payload.captured_at.strip()
            if len(raw_cap) == 10:
                raw_cap = f"{raw_cap}T12:00:00+00:00"
            cap_iso, cap_date, cap_ym, cap_md = _parse_iso_dt_fields(raw_cap)
            updates.extend(["captured_at = ?", "captured_date = ?", "year_month = ?", "month_day = ?"])
            params.extend([cap_iso, cap_date, cap_ym, cap_md])

        if updates:
            now_iso = datetime.now(timezone.utc).isoformat()
            updates.append("updated_at = ?")
            params.append(now_iso)
            params.append(int(photo_id))
            conn.execute(f"UPDATE photos SET {', '.join(updates)} WHERE id = ?", params)
            sync_photo_fts(conn, int(photo_id))
            conn.commit()

        fresh = conn.execute("SELECT * FROM photos WHERE id = ?", (int(photo_id),)).fetchone()
        return attach_people_names(conn, [row_to_photo_item(fresh)])[0]
    finally:
        conn.close()


@router.post("/items/repair-dates")
def repair_photo_dates(payload: PhotoDateRepairRequest):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        ids = [int(x) for x in payload.photo_ids if int(x) > 0][:2000]
        if not ids:
            raise HTTPException(status_code=400, detail="photo_ids cannot be empty.")

        mode = (payload.mode or "infer_from_path").strip().lower()
        if mode not in ("infer_from_path", "set_date", "shift_hours"):
            raise HTTPException(status_code=400, detail="Unsupported repair mode.")

        base_dt: Optional[datetime] = None
        if mode == "set_date":
            raw_c = (payload.captured_at or "").strip()
            if not raw_c:
                raise HTTPException(status_code=400, detail="captured_at is required for set_date mode.")
            if len(raw_c) == 10:
                raw_c = f"{raw_c}T12:00:00+00:00"
            try:
                base_dt = datetime.fromisoformat(raw_c.replace("Z", "+00:00"))
                if base_dt.tzinfo is None:
                    base_dt = base_dt.replace(tzinfo=timezone.utc)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Invalid captured_at: {raw_c}") from exc
        elif mode == "shift_hours":
            if payload.shift_hours is None:
                raise HTTPException(status_code=400, detail="shift_hours is required for shift_hours mode.")

        loc_override = payload.location_label.strip() if payload.location_label is not None else None
        now_iso = datetime.now(timezone.utc).isoformat()
        updated = 0
        skipped = 0

        for idx, pid in enumerate(ids):
            row = conn.execute(
                "SELECT id, rel_path, filename, captured_at FROM photos WHERE id = ?",
                (pid,),
            ).fetchone()
            if row is None:
                skipped += 1
                continue

            new_iso: Optional[str] = None
            if mode == "infer_from_path":
                new_iso = infer_datetime_from_path(str(row["rel_path"] or ""), str(row["filename"] or ""))
            elif mode == "set_date" and base_dt is not None:
                new_iso = (base_dt + timedelta(seconds=idx)).isoformat()
            elif mode == "shift_hours" and payload.shift_hours is not None:
                try:
                    cur_dt = datetime.fromisoformat(str(row["captured_at"]).replace("Z", "+00:00"))
                    if cur_dt.tzinfo is None:
                        cur_dt = cur_dt.replace(tzinfo=timezone.utc)
                    new_iso = (cur_dt + timedelta(hours=float(payload.shift_hours))).isoformat()
                except Exception:
                    new_iso = None

            did_change = False
            if new_iso is not None:
                cap_iso, cap_date, cap_ym, cap_md = _parse_iso_dt_fields(new_iso)
                conn.execute(
                    """
                    UPDATE photos
                    SET captured_at = ?, captured_date = ?, year_month = ?, month_day = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (cap_iso, cap_date, cap_ym, cap_md, now_iso, pid),
                )
                did_change = True

            if loc_override:
                conn.execute(
                    "UPDATE photos SET location_label = ?, updated_at = ? WHERE id = ?",
                    (loc_override, now_iso, pid),
                )
                did_change = True

            if did_change:
                sync_photo_fts(conn, pid)
                updated += 1
            else:
                skipped += 1

        conn.commit()
        return {"ok": True, "mode": mode, "updated": updated, "skipped": skipped}
    finally:
        conn.close()


@router.post("/items/batch")
def batch_update_photos(payload: PhotoBatchUpdateRequest):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        ids = [int(x) for x in payload.photo_ids if int(x) > 0][:500]
        if not ids:
            raise HTTPException(status_code=400, detail="photo_ids cannot be empty.")

        act = (payload.action or "update").strip().lower()
        affected = 0
        now_iso = datetime.now(timezone.utc).isoformat()

        if act == "trash":
            clean_reason = (payload.trash_reason or "").strip()[:64]
            for pid in ids:
                if trash_photo_by_id(conn, active_root, pid, reason=clean_reason):
                    affected += 1
        elif act == "restore":
            for pid in ids:
                if restore_photo_by_id(conn, active_root, pid):
                    affected += 1
        elif act == "permanent_delete":
            for pid in ids:
                if permanent_delete_photo_by_id(conn, active_root, pid):
                    affected += 1
        elif act == "exempt_cull":
            ph = ",".join("?" for _ in ids)
            cur = conn.execute(
                f"UPDATE photos SET auto_cull_exempt = 1, updated_at = ? WHERE id IN ({ph})",
                [now_iso, *ids],
            )
            conn.commit()
            affected = int(cur.rowcount or 0)
        else:
            for pid in ids:
                row = conn.execute("SELECT * FROM photos WHERE id = ?", (pid,)).fetchone()
                if row is None:
                    continue
                if payload.rating is not None:
                    conn.execute("UPDATE photos SET rating = ?, updated_at = ? WHERE id = ?", (int(payload.rating), now_iso, pid))
                if payload.flag in ("unflagged", "pick", "reject"):
                    conn.execute("UPDATE photos SET flag = ?, updated_at = ? WHERE id = ?", (payload.flag, now_iso, pid))
                if payload.favorite is not None:
                    conn.execute("UPDATE photos SET favorite = ?, updated_at = ? WHERE id = ?", (1 if payload.favorite else 0, now_iso, pid))
                if payload.add_tag and payload.add_tag.strip():
                    existing_tags = json.loads(str(row["user_tags_json"] or "[]"))
                    t_clean = payload.add_tag.strip()[:40]
                    if t_clean not in existing_tags:
                        existing_tags.append(t_clean)
                        conn.execute(
                            "UPDATE photos SET user_tags_json = ?, updated_at = ? WHERE id = ?",
                            (json.dumps(existing_tags), now_iso, pid),
                        )
                if payload.album_id is not None:
                    conn.execute(
                        "INSERT OR IGNORE INTO photo_album_items (album_id, photo_id, sort_order, added_at) VALUES (?, ?, 0, ?)",
                        (int(payload.album_id), pid, now_iso),
                    )
                    conn.execute("UPDATE photo_albums SET updated_at = ? WHERE id = ?", (now_iso, int(payload.album_id)))
                sync_photo_fts(conn, pid)
                affected += 1
            conn.commit()
        return {"ok": True, "action": act, "affected": affected}
    finally:
        conn.close()


@router.put("/items/{photo_id}/recipe", response_model=PhotoItem)
def save_photo_edit_recipe(photo_id: int, payload: PhotoEditRecipe):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        row = conn.execute("SELECT * FROM photos WHERE id = ? AND trashed = 0", (int(photo_id),)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Photo not found.")
        recipe_dict = payload.model_dump()
        is_non_default = bool(
            recipe_dict.get("preset", "original") != "original"
            or any(abs(float(recipe_dict.get(k) or 0)) > 1e-3 for k in (
                "exposure", "contrast", "highlights", "shadows", "warmth", "tint",
                "vibrance", "saturation", "sharpness", "vignette", "rotate_deg", "straighten_deg"
            ))
            or recipe_dict.get("flip_h")
            or recipe_dict.get("crop") is not None
        )
        src = active_root / str(row["rel_path"])
        if not src.exists():
            raise HTTPException(status_code=404, detail="Source media file missing on disk.")

        w, h, _, _, _, _ = generate_thumbnails(
            src,
            str(row["media_type"] or "photo"),
            photos_thumbs_dir(active_root),
            int(photo_id),
            recipe=recipe_dict if is_non_default else None,
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        next_ver = int(row["thumb_version"] or 1) + 1
        conn.execute(
            """
            UPDATE photos
            SET has_edits = ?, edit_recipe_json = ?, width = ?, height = ?, thumb_version = ?, updated_at = ?
            WHERE id = ?
            """,
            (1 if is_non_default else 0, json.dumps(recipe_dict if is_non_default else {}), w, h, next_ver, now_iso, int(photo_id)),
        )
        conn.commit()
        fresh = conn.execute("SELECT * FROM photos WHERE id = ?", (int(photo_id),)).fetchone()
        return attach_people_names(conn, [row_to_photo_item(fresh)])[0]
    finally:
        conn.close()


@router.post("/items/{photo_id}/export")
def export_edited_photo(photo_id: int, payload: PhotoExportRequest):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        row = conn.execute("SELECT * FROM photos WHERE id = ? AND trashed = 0", (int(photo_id),)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Photo not found.")
        if row["media_type"] == "video":
            raise HTTPException(status_code=400, detail="Darkroom export applies to images/RAW files only.")
        src = active_root / str(row["rel_path"])
        if not src.exists():
            raise HTTPException(status_code=404, detail="Source image missing on disk.")

        recipe = json.loads(str(row["edit_recipe_json"] or "{}"))
        base_img = _open_display_image(src, str(row["media_type"] or "photo"))
        rendered = apply_edit_recipe_pil(base_img, recipe if recipe else None)

        fmt = (payload.format or "jpeg").strip().lower()
        pil_fmt = {"jpeg": "JPEG", "jpg": "JPEG", "png": "PNG", "webp": "WEBP"}.get(fmt, "JPEG")
        ext = ".jpg" if pil_fmt == "JPEG" else f".{pil_fmt.lower()}"
        buf = io.BytesIO()
        save_kwargs: Dict[str, Any] = {}
        if pil_fmt in ("JPEG", "WEBP"):
            save_kwargs["quality"] = int(payload.quality)
        rendered.save(buf, format=pil_fmt, **save_kwargs)
        out_bytes = buf.getvalue()

        if payload.save_to_creations:
            ym = datetime.now(timezone.utc).strftime("%Y-%m")
            out_name = f"{Path(str(row['filename'])).stem}_edit{ext}"
            ingested = ingest_uploaded_file(
                active_root,
                out_name,
                out_bytes,
                captured_override=str(row["captured_at"]),
                gps_override=(float(row["gps_lat"]), float(row["gps_lon"]))
                if row["gps_lat"] is not None and row["gps_lon"] is not None
                else None,
                notes=f"Darkroom derivative from #{photo_id}",
                parent_id=int(photo_id),
                target_subdir=f"Creations/{ym}",
            )
            return {"ok": True, "item": ingested["item"]}

        mime = "image/jpeg" if pil_fmt == "JPEG" else f"image/{pil_fmt.lower()}"
        return Response(
            content=out_bytes,
            media_type=mime,
            headers={"Content-Disposition": f'attachment; filename="{Path(str(row["filename"])).stem}_edit{ext}"'},
        )
    finally:
        conn.close()


@router.get("/items/{photo_id}/thumb")
def read_photo_thumb(photo_id: int, size: str = Query(default="sm")):
    sz = "lg" if (size or "").strip().lower() == "lg" else "sm"
    _, active_root, _ = _vault_ctx()
    thumbs_dir = photos_thumbs_dir(active_root)
    thumb_path = thumbs_dir / sz / f"{int(photo_id)}.webp"

    conn = get_photos_connection(active_root)
    try:
        row = conn.execute(
            "SELECT id, rel_path, media_type, edit_recipe_json FROM photos WHERE id = ?",
            (int(photo_id),),
        ).fetchone()
        if row is None:
            for sub in ("sm", "lg"):
                try:
                    (thumbs_dir / sub / f"{int(photo_id)}.webp").unlink(missing_ok=True)
                except OSError:
                    pass
            raise HTTPException(status_code=404, detail="Photo not found.")
        src = active_root / str(row["rel_path"])
        if not src.exists():
            raise HTTPException(status_code=404, detail="Source media missing on disk.")
        if not thumb_path.exists():
            recipe = json.loads(str(row["edit_recipe_json"] or "{}"))
            generate_thumbnails(
                src,
                str(row["media_type"] or "photo"),
                thumbs_dir,
                int(photo_id),
                recipe=recipe if recipe else None,
            )
    finally:
        conn.close()

    return FileResponse(
        path=str(thumb_path),
        media_type="image/webp",
        headers={"Cache-Control": "private, no-cache"},
    )


@router.get("/items/{photo_id}/tv-image.jpg")
def read_photo_tv_jpeg(photo_id: int):
    """Render & cache a 4K JPEG (EXIF-oriented + edit recipe) for Chromecast, Apple TV & TV frames."""
    _, active_root, _ = _vault_ctx()
    tv_dir = photos_thumbs_dir(active_root) / "tv"
    tv_dir.mkdir(parents=True, exist_ok=True)

    conn = get_photos_connection(active_root)
    try:
        row = conn.execute(
            "SELECT id, rel_path, media_type, edit_recipe_json, thumb_version FROM photos WHERE id = ?",
            (int(photo_id),),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Photo not found.")
        src = active_root / str(row["rel_path"])
        if not src.exists():
            raise HTTPException(status_code=404, detail="Source media missing on disk.")
        ver = int(row["thumb_version"] or 1)
        out_path = tv_dir / f"{int(photo_id)}_{ver}.jpg"
        if not out_path.exists():
            recipe = json.loads(str(row["edit_recipe_json"] or "{}"))
            base_img = _open_display_image(src, str(row["media_type"] or "photo"))
            base_img = ImageOps.exif_transpose(base_img)
            rendered = apply_edit_recipe_pil(base_img, recipe if recipe else None)
            if rendered.mode != "RGB":
                rendered = rendered.convert("RGB")
            rendered.thumbnail((3840, 2160), Image.Resampling.LANCZOS)
            rendered.save(out_path, format="JPEG", quality=90, optimize=True)
    finally:
        conn.close()

    return FileResponse(
        path=str(out_path),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/items/{photo_id}/media")
def stream_or_read_photo_media(photo_id: int, request: Request):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        row = conn.execute("SELECT * FROM photos WHERE id = ?", (int(photo_id),)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Photo not found.")
        src = (active_root / str(row["rel_path"])).resolve()
        if active_root.resolve() not in src.parents or not src.exists() or not src.is_file():
            raise HTTPException(status_code=404, detail="Original media file missing on disk.")
        media_type_row = str(row["media_type"] or "photo")
    finally:
        conn.close()

    # For RAW/HEIC preview inside browser lightbox, serve the high-res cached WebP unless video/native image
    ext = src.suffix.lower()
    if media_type_row == "raw" or ext in (".heic", ".heif", ".tif", ".tiff"):
        return read_photo_thumb(photo_id, size="lg")

    mime, _ = mimetypes.guess_type(str(src))
    mime = mime or "application/octet-stream"
    file_size = src.stat().st_size
    range_header = request.headers.get("range") or request.headers.get("Range")

    if range_header:
        m = _RANGE_RE.match(range_header.strip())
        if m:
            start_s, end_s = m.group(1), m.group(2)
            start = int(start_s) if start_s else 0
            end = int(end_s) if end_s else file_size - 1
            if start >= file_size or end < start:
                raise HTTPException(status_code=416, detail="Requested Range Not Satisfiable")
            end = min(end, file_size - 1)
            chunk_len = end - start + 1

            def _iter_range(path: Path, offset: int, length: int):
                remaining = length
                with open(path, "rb") as fp:
                    fp.seek(offset)
                    while remaining > 0:
                        data = fp.read(min(262_144, remaining))
                        if not data:
                            break
                        remaining -= len(data)
                        yield data

            return StreamingResponse(
                _iter_range(src, start, chunk_len),
                status_code=206,
                media_type=mime,
                headers={
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(chunk_len),
                },
            )

    return FileResponse(
        path=str(src),
        media_type=mime,
        headers={"Accept-Ranges": "bytes"},
    )


@router.post("/upload")
async def upload_photos(
    files: List[UploadFile] = File(...),
    album_id: Optional[int] = Form(default=None),
):
    _, active_root, _ = _vault_ctx()
    init_photos_db(active_root)
    imported: List[Dict[str, Any]] = []
    duplicates: List[Dict[str, Any]] = []
    errors: List[str] = []

    for uf in files[:100]:
        try:
            raw = await uf.read()
            res = ingest_uploaded_file(active_root, uf.filename or "upload.jpg", raw, album_id=album_id)
            if res["status"] == "imported":
                imported.append(res["item"])
            else:
                duplicates.append(res["item"])
        except Exception as exc:
            errors.append(f"{uf.filename}: {exc}")

    return {
        "ok": True,
        "imported_count": len(imported),
        "duplicate_count": len(duplicates),
        "items": imported,
        "duplicates": duplicates,
        "errors": errors,
    }


@router.get("/import-status")
def read_import_status():
    return get_import_progress()


@router.post("/import-takeout")
async def import_takeout_endpoint(
    request: Request,
    background: bool = Query(default=False),
    file: Optional[UploadFile] = File(default=None),
):
    _, active_root, _ = _vault_ctx()
    init_photos_db(active_root)
    if file is not None:
        raw = await file.read()
        label = file.filename or "Takeout ZIP"
        if background:
            return start_background_takeout_import(active_root, zip_bytes=raw, source_label=label)
        try:
            stats = import_takeout_archive_or_dir(active_root, zip_bytes=raw, source_label=label)
            return {"ok": True, **stats}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Takeout ZIP import failed: {exc}") from exc

    try:
        body = await request.json()
    except Exception:
        body = {}
    parsed = TakeoutImportRequest(**body)
    src = Path(parsed.source_dir).expanduser()
    if background:
        try:
            return start_background_takeout_import(active_root, source_dir=src, source_label=str(src))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        stats = import_takeout_archive_or_dir(active_root, source_dir=src, source_label=str(src))
        return {"ok": True, **stats}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/phone-drop-info", response_model=PhoneDropInfoResponse)
def read_phone_drop_info(port: int = Query(default=8080)):
    return PhoneDropInfoResponse(**build_phone_drop_qr(port=port))


@router.get("/duplicates", response_model=PhotoDuplicatesResponse)
def read_duplicates():
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        return PhotoDuplicatesResponse(**find_duplicate_and_burst_groups(conn))
    finally:
        conn.close()


@router.post("/duplicates/resolve")
def resolve_duplicate_group(payload: PhotoDuplicateResolveRequest):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE photos SET flag = 'pick', updated_at = ? WHERE id = ?",
            (now_iso, int(payload.keep_id)),
        )
        removed = 0
        for rid in payload.remove_ids:
            if int(rid) == int(payload.keep_id):
                continue
            if (payload.mode or "trash").strip().lower() == "reject":
                conn.execute("UPDATE photos SET flag = 'reject', updated_at = ? WHERE id = ?", (now_iso, int(rid)))
                removed += 1
            else:
                if trash_photo_by_id(conn, active_root, int(rid)):
                    removed += 1
        conn.commit()
        return {"ok": True, "keep_id": int(payload.keep_id), "removed": removed}
    finally:
        conn.close()


@router.post("/duplicates/ai-pick", response_model=PhotoBurstAiPickResponse)
def ai_pick_burst_winner(payload: PhotoBurstAiPickRequest):
    _, active_root, _ = _vault_ctx()
    core_conn = get_core_connection()
    pconn = get_photos_connection(active_root)
    try:
        try:
            res = pick_burst_winner_with_vision(core_conn, pconn, active_root, payload.photo_ids)
            return PhotoBurstAiPickResponse(**res)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        pconn.close()
        core_conn.close()


@router.post("/cull/auto-trash", response_model=PhotoAutoTrashResponse)
def auto_trash_blurry_blank(payload: PhotoAutoTrashRequest):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        rows = conn.execute(
            "SELECT * FROM photos WHERE trashed = 0 AND media_type = 'photo' ORDER BY sharpness ASC, id ASC"
        ).fetchall()
        counts: Dict[str, int] = {"blank_dark": 0, "severe_blur": 0, "ai_blur": 0}
        matched: List[Tuple[int, str]] = []
        for r in rows:
            cand = classify_auto_trash_candidate(
                r,
                include_ai_blur=payload.include_ai_blur,
                severe_blur_threshold=payload.severe_blur_threshold,
                ai_blur_max_sharpness=payload.ai_blur_max_sharpness,
            )
            if cand is None:
                continue
            reason_key = cand[0]
            counts[reason_key] = counts.get(reason_key, 0) + 1
            matched.append((int(r["id"]), reason_key))

        trashed_cnt = 0
        if not payload.dry_run:
            for pid, reason_key in matched:
                if trash_photo_by_id(conn, active_root, pid, reason=reason_key):
                    trashed_cnt += 1

        return PhotoAutoTrashResponse(
            ok=True,
            dry_run=payload.dry_run,
            matched_count=len(matched),
            trashed_count=trashed_cnt,
            counts_by_reason=counts,
            sample_ids=[pid for pid, _ in matched[:24]],
        )
    finally:
        conn.close()


@router.post("/trash/empty")
def empty_photos_trash():
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        rows = conn.execute("SELECT id FROM photos WHERE trashed = 1").fetchall()
        deleted = 0
        for r in rows:
            if permanent_delete_photo_by_id(conn, active_root, int(r["id"])):
                deleted += 1
        return {"ok": True, "deleted": deleted}
    finally:
        conn.close()


@router.get("/albums", response_model=List[PhotoAlbum])
def read_albums():
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        return [PhotoAlbum(**a) for a in list_albums(conn)]
    finally:
        conn.close()


@router.post("/albums", response_model=PhotoAlbum)
def create_album(payload: PhotoAlbumCreate):
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Album name is required.")
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            "INSERT INTO photo_albums (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (name, (payload.description or "").strip(), now_iso, now_iso),
        )
        aid = int(cur.lastrowid)
        for idx, pid in enumerate(payload.photo_ids):
            conn.execute(
                "INSERT OR IGNORE INTO photo_album_items (album_id, photo_id, sort_order, added_at) VALUES (?, ?, ?, ?)",
                (aid, int(pid), idx, now_iso),
            )
        conn.commit()
        alb = next(a for a in list_albums(conn) if a["id"] == aid)
        return PhotoAlbum(**alb)
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise HTTPException(status_code=400, detail=f"Album '{name}' already exists.") from exc
        raise
    finally:
        conn.close()


@router.patch("/albums/{album_id}", response_model=PhotoAlbum)
def update_album(album_id: int, payload: PhotoAlbumUpdate):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        row = conn.execute("SELECT * FROM photo_albums WHERE id = ?", (int(album_id),)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Album not found.")
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE photo_albums
            SET name = COALESCE(?, name),
                description = COALESCE(?, description),
                cover_photo_id = COALESCE(?, cover_photo_id),
                updated_at = ?
            WHERE id = ?
            """,
            (
                payload.name.strip() if payload.name is not None else None,
                payload.description.strip() if payload.description is not None else None,
                payload.cover_photo_id,
                now_iso,
                int(album_id),
            ),
        )
        conn.commit()
        alb = next(a for a in list_albums(conn) if a["id"] == int(album_id))
        return PhotoAlbum(**alb)
    finally:
        conn.close()


@router.delete("/albums/{album_id}")
def delete_album(album_id: int):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        cur = conn.execute("DELETE FROM photo_albums WHERE id = ?", (int(album_id),))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Album not found.")
        return {"ok": True}
    finally:
        conn.close()


@router.post("/albums/{album_id}/items")
def modify_album_items(album_id: int, payload: PhotoAlbumItemsModify):
    _, active_root, _ = _vault_ctx()
    conn = get_photos_connection(active_root)
    try:
        exists = conn.execute("SELECT id FROM photo_albums WHERE id = ?", (int(album_id),)).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="Album not found.")
        now_iso = datetime.now(timezone.utc).isoformat()
        act = (payload.action or "add").strip().lower()
        for idx, pid in enumerate(payload.photo_ids):
            if act == "remove":
                conn.execute(
                    "DELETE FROM photo_album_items WHERE album_id = ? AND photo_id = ?",
                    (int(album_id), int(pid)),
                )
            else:
                conn.execute(
                    "INSERT OR IGNORE INTO photo_album_items (album_id, photo_id, sort_order, added_at) VALUES (?, ?, ?, ?)",
                    (int(album_id), int(pid), idx, now_iso),
                )
        conn.execute("UPDATE photo_albums SET updated_at = ? WHERE id = ?", (now_iso, int(album_id)))
        conn.commit()
        return {"ok": True, "album_id": int(album_id)}
    finally:
        conn.close()


@router.post("/ai/vision")
def run_vision_tagging(payload: PhotoVisionAnalyzeRequest):
    _, active_root, _ = _vault_ctx()
    core_conn = get_core_connection()
    pconn = get_photos_connection(active_root)
    try:
        ids = list(payload.photo_ids)
        if not ids:
            if has_ffmpeg_video_support():
                rows = pconn.execute(
                    "SELECT id FROM photos WHERE trashed = 0 AND (ai_analyzed_at IS NULL OR ai_analyzed_at = '') ORDER BY captured_at DESC LIMIT 6"
                ).fetchall()
            else:
                rows = pconn.execute(
                    "SELECT id FROM photos WHERE trashed = 0 AND media_type != 'video' AND (ai_analyzed_at IS NULL OR ai_analyzed_at = '') ORDER BY captured_at DESC LIMIT 6"
                ).fetchall()
            ids = [int(r["id"]) for r in rows]
        if not ids:
            return {"analyzed": 0, "items": [], "errors": [], "skipped_videos": 0}
        try:
            return analyze_photos_vision(core_conn, pconn, active_root, ids, provider=payload.provider)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        pconn.close()
        core_conn.close()


@router.post("/ai/generate")
def run_ai_lab_generate(payload: PhotoAiGenerateRequest):
    _, active_root, _ = _vault_ctx()
    core_conn = get_core_connection()
    pconn = get_photos_connection(active_root)
    try:
        try:
            res = run_generative_photo_edit(
                core_conn,
                pconn,
                active_root,
                photo_id=payload.photo_id,
                prompt=payload.prompt,
                preset=payload.preset,
                model=payload.model,
                aspect_ratio=payload.aspect_ratio,
                use_previous_interaction=payload.use_previous_interaction,
            )
            return {"ok": True, **res}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        pconn.close()
        core_conn.close()


@router.get("/trip-matches/{trip_id}", response_model=TripPhotoMatchesResponse)
def read_trip_photo_matches(trip_id: int):
    _, active_root, _ = _vault_ctx()
    try:
        return TripPhotoMatchesResponse(**match_photos_for_trip(trip_id, root=active_root))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/trip-matches/{trip_id}/create-album")
def create_trip_album_endpoint(trip_id: int):
    _, active_root, _ = _vault_ctx()
    try:
        return {"ok": True, **create_album_from_trip(trip_id, root=active_root)}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/parlor-pack", response_model=ParlorPhotoPackResponse)
def create_parlor_pack_endpoint(payload: ParlorPhotoPackRequest):
    _, active_root, _ = _vault_ctx()
    core_conn = get_core_connection()
    try:
        res = build_parlor_pack_from_photos(
            core_conn,
            active_root,
            game_type=payload.game_type,
            title=payload.title,
            album_id=payload.album_id,
            photo_ids=payload.photo_ids,
            use_gemini=payload.use_gemini,
        )
        return ParlorPhotoPackResponse(**res)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        core_conn.close()


@router.post("/cast-tv", response_model=TvCastPhotosResponse)
async def cast_photos_tv_endpoint(payload: TvCastPhotosRequest):
    core_conn = get_core_connection()
    try:
        res = await cast_slideshow_to_tv(
            core_conn,
            device_id=payload.device_id,
            source=payload.source,
            port=payload.port,
        )
        return TvCastPhotosResponse(**res)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        core_conn.close()


@router.get("/tv/devices")
def read_tv_devices_endpoint():
    core_conn = get_core_connection()
    try:
        return list_darkroom_tv_devices(core_conn)
    finally:
        core_conn.close()


@router.post("/tv/discover")
async def discover_tv_devices_endpoint(timeout_s: float = Query(default=3.5, ge=1.0, le=10.0)):
    core_conn = get_core_connection()
    try:
        devices = await discover_lan_tv_devices(core_conn, timeout_s=timeout_s)
        return {"devices": devices}
    finally:
        core_conn.close()


@router.post("/tv/devices")
def add_tv_device_endpoint(payload: TvDeviceCreateRequest):
    core_conn = get_core_connection()
    try:
        return add_tv_device(
            core_conn,
            name=payload.name,
            host=payload.host,
            port=payload.port,
            device_type=payload.device_type,
            is_default=payload.is_default,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        core_conn.close()


@router.delete("/tv/devices/{device_id}")
def delete_tv_device_endpoint(device_id: int):
    core_conn = get_core_connection()
    try:
        deleted = delete_tv_device(core_conn, device_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="TV device not found.")
        return {"ok": True}
    finally:
        core_conn.close()


@router.post("/tv/appletv/{device_id}/pair/start")
async def start_appletv_pair_endpoint(device_id: int):
    core_conn = get_core_connection()
    try:
        return await start_appletv_pairing(core_conn, device_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        core_conn.close()


@router.post("/tv/appletv/{device_id}/pair/finish")
async def finish_appletv_pair_endpoint(device_id: int, payload: TvPinPairRequest):
    core_conn = get_core_connection()
    try:
        return await finish_appletv_pairing(core_conn, device_id, payload.pin)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        core_conn.close()


@router.post("/tv/cast")
async def start_tv_cast_endpoint(payload: TvSessionStartRequest):
    _, active_root, _ = _vault_ctx()
    core_conn = get_core_connection()
    pconn = get_photos_connection(active_root)
    try:
        return await start_cast_session(
            core_conn,
            pconn,
            device_id=payload.device_id,
            source=payload.source,
            photo_ids=payload.photo_ids,
            person_id=payload.person_id,
            location_label=payload.location_label,
            scene=payload.scene,
            tag=payload.tag,
            date_from=payload.date_from,
            date_to=payload.date_to,
            favorites_only=payload.favorites_only,
            interval_sec=payload.interval_sec,
            shuffle=payload.shuffle,
            port=payload.port,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, PermissionError, ConnectionError, OSError, TimeoutError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        pconn.close()
        core_conn.close()


@router.get("/tv/session")
def read_tv_cast_session_endpoint():
    return get_cast_session_state()


@router.post("/tv/session/control")
async def control_tv_cast_session_endpoint(payload: TvSessionControlRequest):
    return await control_cast_session(
        payload.action,
        index=payload.index,
        interval_sec=payload.interval_sec,
    )


@router.get("/explore/subjects")
def read_explore_subjects_endpoint():
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return get_subjects_summary(pconn)
    finally:
        pconn.close()


@router.post("/explore/topics")
def create_explore_topic_endpoint(payload: SmartTopicCreateRequest):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return create_smart_topic(pconn, payload.name, payload.query)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        pconn.close()


@router.delete("/explore/topics/{topic_id}")
def delete_explore_topic_endpoint(topic_id: int):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        deleted = delete_smart_topic(pconn, topic_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Smart topic not found.")
        return {"ok": True}
    finally:
        pconn.close()


@router.get("/explore/places")
def read_explore_places_endpoint():
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return get_places_and_trips(pconn)
    finally:
        pconn.close()


@router.get("/memories", response_model=PhotoMemoriesResponse)
def read_memories_endpoint(limit: int = Query(default=6, ge=1, le=12)):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return {"memories": get_curated_memories(pconn, max_memories=limit)}
    finally:
        pconn.close()


@router.get("/people")
def read_people_endpoint(include_hidden: bool = Query(default=False)):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return list_people(pconn, include_hidden=include_hidden)
    finally:
        pconn.close()


@router.post("/people/scan")
def trigger_face_scan_endpoint(payload: FaceScanRequest):
    _, active_root, _ = _vault_ctx()
    if payload.background:
        return start_background_face_scan(
            active_root,
            limit=payload.limit,
            rescan=payload.rescan,
        )
    try:
        res = scan_faces_batch(active_root, limit=payload.limit, rescan=payload.rescan)
        return {"ok": True, **res}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/people/scan/status")
def read_face_scan_status_endpoint():
    return get_face_scan_progress()


@router.patch("/people/{person_id}")
def patch_person_endpoint(person_id: int, payload: PersonUpdateRequest):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return update_person(
            pconn,
            person_id,
            name=payload.name,
            hidden=payload.hidden,
            cover_face_id=payload.cover_face_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        pconn.close()


@router.get("/people/{person_id}/faces")
def read_person_faces_endpoint(
    person_id: int,
    limit: int = Query(default=48, ge=1, le=120),
    offset: int = Query(default=0, ge=0),
):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return list_person_faces(pconn, person_id, limit=limit, offset=offset)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        pconn.close()


@router.post("/people/merge")
def merge_people_endpoint(payload: PersonMergeRequest):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return merge_people(pconn, payload.source_ids, payload.target_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        pconn.close()


@router.post("/people/consolidate-names")
def consolidate_people_names_endpoint():
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return consolidate_duplicate_named_people(pconn)
    finally:
        pconn.close()


@router.get("/faces/{face_id}/thumb")
def read_face_thumb_endpoint(face_id: int):
    _, active_root, _ = _vault_ctx()
    thumb_path = photos_faces_thumbs_dir(active_root) / f"{int(face_id)}.webp"
    if not thumb_path.exists():
        raise HTTPException(status_code=404, detail="Face thumbnail not found.")
    return FileResponse(thumb_path, media_type="image/webp")


@router.get("/items/{photo_id}/faces")
def read_photo_faces_endpoint(photo_id: int):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return {"faces": get_photo_faces(pconn, photo_id)}
    finally:
        pconn.close()


@router.post("/people/auto-tag", response_model=FaceAutoTagResponse)
def auto_tag_faces_endpoint(payload: FaceAutoTagRequest):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return auto_tag_faces_to_named_people(
            pconn,
            threshold=payload.threshold,
            dry_run=payload.dry_run,
        )
    finally:
        pconn.close()


@router.get("/people/auto-tag/last")
def read_last_autotag_endpoint():
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return {"last_batch": get_last_face_autotag_batch(pconn)}
    finally:
        pconn.close()


@router.post("/people/auto-tag/undo")
def undo_autotag_endpoint(payload: Optional[FaceAutoTagUndoRequest] = None):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        bid = payload.batch_id if payload is not None else None
        return undo_face_autotag(pconn, batch_id=bid)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        pconn.close()


@router.patch("/faces/{face_id}")
def patch_face_assignment_endpoint(face_id: int, payload: FaceReassignRequest):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return reassign_face(
            pconn,
            face_id,
            person_id=payload.person_id,
            unassign=payload.unassign,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        pconn.close()


@router.get("/items/{photo_id}/similar", response_model=SimilarPhotosResponse)
def read_similar_photos_endpoint(
    photo_id: int,
    mode: str = Query(default="hybrid"),
    limit: int = Query(default=36, ge=1, le=100),
    min_score: float = Query(default=0.22, ge=0.0, le=0.95),
):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return find_similar_photos(
            pconn,
            photo_id,
            mode=mode,
            limit=limit,
            min_score=min_score,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        pconn.close()


@router.get("/similarity/status")
def read_similarity_index_status_endpoint():
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return get_visual_index_status(pconn)
    finally:
        pconn.close()


@router.post("/similarity/index")
def trigger_similarity_index_endpoint(payload: VisualIndexStartRequest):
    _, active_root, _ = _vault_ctx()
    if payload.background:
        return start_background_visual_index(
            active_root,
            limit=payload.limit,
            recompute=payload.recompute,
        )
    try:
        res = index_visual_embeddings_batch(
            active_root,
            limit=payload.limit,
            recompute=payload.recompute,
        )
        return {"ok": True, **res}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/cull/documents/scan", response_model=DocumentClutterScanResponse)
def scan_document_clutter_endpoint(payload: DocumentClutterScanRequest):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return scan_document_clutter(
            pconn,
            root=active_root,
            categories=payload.categories,
            include_visual_heuristic=payload.include_visual_heuristic,
            limit=payload.limit,
        )
    finally:
        pconn.close()


@router.post("/cull/documents/verify-local")
def verify_document_clutter_local_endpoint(payload: DocumentLocalVerifyRequest):
    _, active_root, _ = _vault_ctx()
    core_conn = get_core_connection()
    pconn = get_photos_connection(active_root)
    try:
        if not payload.photo_ids:
            raise HTTPException(status_code=400, detail="photo_ids cannot be empty.")
        return verify_document_candidates_local(core_conn, pconn, active_root, payload.photo_ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        pconn.close()
        core_conn.close()


# ── SigLIP Semantic Photo Search & LAN Album Share Links ────────────────────

from pydantic import BaseModel, Field


class AlbumShareCreateRequest(BaseModel):
    label: str = ""
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=365)


@router.get("/semantic-search")
def semantic_photo_search_endpoint(
    q: str = Query(default=""),
    limit: int = Query(default=48, ge=1, le=120),
):
    from .similarity import semantic_text_search

    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        return semantic_text_search(pconn, q, limit=limit)
    finally:
        pconn.close()


def _validate_share_token(pconn, token: str) -> Dict[str, Any]:
    from datetime import datetime, timezone

    clean = (token or "").strip()
    if not clean:
        raise HTTPException(status_code=404, detail="Share link not found.")
    row = pconn.execute(
        """
        SELECT s.token, s.album_id, s.label, s.expires_at, s.created_at, s.revoked,
               a.name AS album_name, a.description AS album_description
        FROM photo_album_shares s
        JOIN photo_albums a ON a.id = s.album_id
        WHERE s.token = ?
        """,
        (clean,),
    ).fetchone()
    if row is None or int(row["revoked"] or 0) == 1:
        raise HTTPException(status_code=404, detail="Share link is invalid or revoked.")
    exp = str(row["expires_at"] or "").strip()
    if exp:
        try:
            exp_dt = datetime.fromisoformat(exp.replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > exp_dt:
                raise HTTPException(status_code=410, detail="Share link has expired.")
        except HTTPException:
            raise
        except Exception:
            pass
    return dict(row)


@router.get("/albums/{album_id}/shares")
def list_album_shares_endpoint(album_id: int):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        rows = pconn.execute(
            """
            SELECT token, album_id, label, expires_at, created_at, revoked
            FROM photo_album_shares
            WHERE album_id = ? AND revoked = 0
            ORDER BY created_at DESC
            """,
            (int(album_id),),
        ).fetchall()
        return {
            "shares": [
                {
                    **dict(r),
                    "revoked": bool(r["revoked"]),
                    "share_hash": f"#/shared/album/{r['token']}",
                }
                for r in rows
            ]
        }
    finally:
        pconn.close()


@router.post("/albums/{album_id}/shares")
def create_album_share_endpoint(album_id: int, payload: AlbumShareCreateRequest):
    from datetime import datetime, timedelta, timezone
    import secrets

    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        album = pconn.execute("SELECT id, name FROM photo_albums WHERE id = ?", (int(album_id),)).fetchone()
        if album is None:
            raise HTTPException(status_code=404, detail="Album not found.")
        token = secrets.token_urlsafe(18)
        now_dt = datetime.now(timezone.utc)
        expires_at = (
            (now_dt + timedelta(days=int(payload.expires_in_days))).isoformat()
            if payload.expires_in_days
            else ""
        )
        pconn.execute(
            """
            INSERT INTO photo_album_shares (token, album_id, label, expires_at, created_at, revoked)
            VALUES (?, ?, ?, ?, ?, 0)
            """,
            (token, int(album_id), (payload.label or "").strip()[:120], expires_at, now_dt.isoformat()),
        )
        pconn.commit()
        return {
            "token": token,
            "album_id": int(album_id),
            "label": (payload.label or "").strip()[:120],
            "expires_at": expires_at,
            "created_at": now_dt.isoformat(),
            "revoked": False,
            "share_hash": f"#/shared/album/{token}",
        }
    finally:
        pconn.close()


@router.delete("/albums/{album_id}/shares/{token}")
def revoke_album_share_endpoint(album_id: int, token: str):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        cur = pconn.execute(
            "UPDATE photo_album_shares SET revoked = 1 WHERE album_id = ? AND token = ?",
            (int(album_id), (token or "").strip()),
        )
        pconn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Share link not found.")
        return {"ok": True, "token": token}
    finally:
        pconn.close()


@router.get("/shared/{token}")
def read_shared_album_endpoint(token: str):
    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        share = _validate_share_token(pconn, token)
        rows = pconn.execute(
            """
            SELECT p.*
            FROM photo_album_items ai
            JOIN photos p ON p.id = ai.photo_id
            WHERE ai.album_id = ? AND p.trashed = 0
            ORDER BY COALESCE(NULLIF(p.captured_at, ''), p.created_at) ASC, p.id ASC
            """,
            (int(share["album_id"]),),
        ).fetchall()
        items = []
        for r in rows:
            it = row_to_photo_item(r)
            pid = int(it["id"])
            it["thumb_url"] = f"/api/photos/shared/{share['token']}/thumb/{pid}?size=sm"
            it["thumb_lg_url"] = f"/api/photos/shared/{share['token']}/thumb/{pid}?size=lg"
            it["media_url"] = f"/api/photos/shared/{share['token']}/media/{pid}"
            items.append(it)
        return {
            "album": {
                "id": int(share["album_id"]),
                "name": str(share["album_name"] or ""),
                "description": str(share["album_description"] or ""),
                "label": str(share["label"] or ""),
                "photo_count": len(items),
                "expires_at": str(share["expires_at"] or ""),
            },
            "photos": items,
        }
    finally:
        pconn.close()


@router.get("/shared/{token}/thumb/{photo_id}")
def read_shared_album_thumb_endpoint(token: str, photo_id: int, size: str = Query(default="sm")):
    from .imaging import generate_thumbnail

    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        share = _validate_share_token(pconn, token)
        row = pconn.execute(
            """
            SELECT p.* FROM photo_album_items ai
            JOIN photos p ON p.id = ai.photo_id
            WHERE ai.album_id = ? AND p.id = ? AND p.trashed = 0
            """,
            (int(share["album_id"]), int(photo_id)),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Photo not in shared album.")
        bucket = "lg" if size == "lg" else "sm"
        thumb_path = photos_thumbs_dir(active_root) / bucket / f"{int(photo_id)}.webp"
        if not thumb_path.is_file():
            src_path = active_root / str(row["rel_path"] or "")
            if not src_path.is_file():
                raise HTTPException(status_code=404, detail="Source media missing.")
            generate_thumbnail(src_path, thumb_path, max_dim=1280 if bucket == "lg" else 480)
        return FileResponse(path=str(thumb_path), media_type="image/webp")
    finally:
        pconn.close()


@router.get("/shared/{token}/media/{photo_id}")
def read_shared_album_media_endpoint(token: str, photo_id: int):
    import mimetypes

    _, active_root, _ = _vault_ctx()
    pconn = get_photos_connection(active_root)
    try:
        share = _validate_share_token(pconn, token)
        row = pconn.execute(
            """
            SELECT p.* FROM photo_album_items ai
            JOIN photos p ON p.id = ai.photo_id
            WHERE ai.album_id = ? AND p.id = ? AND p.trashed = 0
            """,
            (int(share["album_id"]), int(photo_id)),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Photo not in shared album.")
        src_path = (active_root / str(row["rel_path"] or "")).resolve()
        if not src_path.is_file() or active_root.resolve() not in src_path.parents:
            raise HTTPException(status_code=404, detail="Source media missing.")
        mime, _ = mimetypes.guess_type(str(src_path))
        return FileResponse(path=str(src_path), media_type=mime or "application/octet-stream")
    finally:
        pconn.close()
