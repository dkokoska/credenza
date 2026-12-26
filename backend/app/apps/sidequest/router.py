from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import struct
import sys
from typing import Any, Dict, List, Optional, Tuple
import uuid

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from ...core.database import get_connection
from .ai_builder import ask_sidequest_copilot, generate_game_companion_pack
from .db import (
    add_journal_entry,
    add_shopping_item,
    build_generic_compendium_entries,
    compute_crafting_plan,
    compute_shopping_list_bom,
    create_game,
    create_pin,
    create_quest,
    create_recipe,
    create_tech_node,
    delete_game,
    delete_journal_entry,
    delete_pin,
    delete_shopping_item,
    export_game_pack,
    find_nearest_resources,
    get_game_data,
    get_sidequest_connection,
    get_workspace,
    list_games,
    search_game_content,
    set_game_data,
    update_game,
    update_pin,
    update_quest,
    update_shopping_item,
    update_tech_node,
)
from .importer import ai_suggest_import_mapping, commit_import_file, preview_import_file
from .models import (
    SidequestAchievementsSyncRequest,
    SidequestAiGenerateRequest,
    SidequestAiMapRequest,
    SidequestAiMapResponse,
    SidequestAskRequest,
    SidequestAskResponse,
    SidequestCraftCalcRequest,
    SidequestCraftCalcResponse,
    SidequestEnrichJobStartRequest,
    SidequestEnrichRequest,
    SidequestGameCreate,
    SidequestGameSummary,
    SidequestGameUpdate,
    SidequestIgdbEnrichRequest,
    SidequestImportCommitOptions,
    SidequestImportCommitResponse,
    SidequestImportPreviewResponse,
    SidequestInventoryPayload,
    SidequestJournalCreate,
    SidequestJournalItem,
    SidequestLibraryBulkRequest,
    SidequestLibraryCreateRequest,
    SidequestLibraryUpdateRequest,
    SidequestLivePositionPushRequest,
    SidequestOrganizeRequest,
    SidequestPinCreate,
    SidequestPinItem,
    SidequestPinUpdate,
    SidequestPlayTonightRequest,
    SidequestPromoteRequest,
    SidequestQuestCreate,
    SidequestQuestItem,
    SidequestQuestUpdate,
    SidequestQuestVideosToggleRequest,
    SidequestRecipeCreate,
    SidequestRecipeItem,
    SidequestReconRequest,
    SidequestResourceFinderRequest,
    SidequestResourceFinderResponse,
    SidequestSaveSyncRequest,
    SidequestSaveSyncResponse,
    SidequestSearchResponse,
    SidequestShoppingBomResponse,
    SidequestShoppingCreate,
    SidequestShoppingItem,
    SidequestShoppingUpdate,
    SidequestSteamGameItem,
    SidequestSteamProbeRequest,
    SidequestSteamProbeResponse,
    SidequestSteamScanResponse,
    SidequestSteamSettingsSaveRequest,
    SidequestSteamSyncRequest,
    SidequestTasteDiscoverRequest,
    SidequestTasteHydrateRequest,
    SidequestTechCreate,
    SidequestTechItem,
    SidequestTechUpdate,
    SidequestVideoChannelCreate,
    SidequestVideoChannelUpdate,
    SidequestWatchLaterCreate,
    SidequestWishlistCreateRequest,
    SidequestWishlistUpdateRequest,
    SidequestWorkspaceResponse,
)
from .taste_matrix import (
    compute_taste_profile,
    discover_by_mechanics,
    hydrate_library_mechanics,
)
from .video_zone import (
    add_video_channel,
    add_watch_later,
    delete_video_channel,
    find_quest_walkthrough_videos,
    get_game_videos,
    get_quest_videos_enabled,
    get_video_zone_feed,
    list_video_channels,
    list_watch_later,
    remove_watch_later,
    set_quest_videos_enabled,
    update_video_channel,
)

from .live_position import (
    clear_pushed_position,
    push_live_position,
    resolve_live_position,
)
from .save_sync import get_save_sync_provider
from .steam_hub import (
    add_manual_wishlist_item,
    bulk_update_library_games,
    clear_igdb_credentials,
    clear_steam_api_key,
    create_manual_library_game,
    delete_library_game,
    delete_wishlist_item,
    enrich_library_igdb,
    enrich_library_metadata,
    get_enrichment_job_status,
    get_game_intel,
    get_hub_recent_news,
    get_library_overview,
    get_steam_hub_settings,
    list_library_games,
    list_wishlist_items,
    promote_library_game_to_companion,
    recommend_play_tonight,
    save_steam_hub_settings,
    start_enrichment_job,
    stop_enrichment_job,
    suggest_backlog_organization,
    sync_library_achievements_batch,
    sync_steam_library,
    sync_steam_wishlist,
    update_library_game,
    update_wishlist_item,
)

router = APIRouter(prefix="/api/sidequest", tags=["sidequest"])

SIDEQUEST_MAPS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "sidequest_maps"
SIDEQUEST_ICONS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "sidequest_icons"
_MAX_MAP_IMAGE_BYTES = 32 * 1024 * 1024
_MAX_IMPORT_BYTES = 25 * 1024 * 1024
_MAP_EXT_BY_MIME = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}
_MAP_MIME_BY_EXT = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}
_SAFE_MAP_FILENAME_RE = re.compile(r"^[a-zA-Z0-9_-]+\.(png|jpg|jpeg|webp)$")
_SAFE_GAME_ID_RE = re.compile(r"^[a-z0-9_-]+$")
_SAFE_ICON_FILENAME_RE = re.compile(r"^[a-zA-Z0-9_.-]+\.(webp|png)$")


def _sniff_image_mime(raw: bytes) -> Optional[str]:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith(b"RIFF") and len(raw) >= 12 and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.get("", response_model=SidequestWorkspaceResponse)
def read_sidequest_workspace(game_id: Optional[str] = Query(default=None)):
    conn = get_sidequest_connection()
    try:
        return get_workspace(conn, game_id=game_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.get("/games", response_model=List[SidequestGameSummary])
def read_sidequest_games():
    conn = get_sidequest_connection()
    try:
        return list_games(conn)
    finally:
        conn.close()


@router.post("/games", response_model=SidequestWorkspaceResponse)
def create_sidequest_game(payload: SidequestGameCreate):
    conn = get_sidequest_connection()
    try:
        summary = create_game(
            conn,
            name=payload.name,
            world_name=payload.world_name,
            genre=payload.genre,
            accent=payload.accent,
            map_mode=payload.map_mode,
            map_image_url=payload.map_image_url,
            map_embed_url=payload.map_embed_url,
            regions=payload.regions,
        )
        return get_workspace(conn, game_id=summary.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/ai-generate", response_model=SidequestWorkspaceResponse)
def generate_sidequest_game_ai(payload: SidequestAiGenerateRequest):
    core_conn = get_connection()
    sq_conn = get_sidequest_connection()
    try:
        out = generate_game_companion_pack(
            core_conn,
            sq_conn,
            game_name=payload.game_name,
            genre=payload.genre,
            focus_notes=payload.focus_notes,
            guide_url=payload.guide_url,
            local_only=payload.local_only,
        )
        return out["workspace"]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI generator error: {exc}")
    finally:
        core_conn.close()
        sq_conn.close()


@router.patch("/games/{game_id}", response_model=SidequestGameSummary)
def patch_sidequest_game(game_id: str, payload: SidequestGameUpdate):
    conn = get_sidequest_connection()
    try:
        return update_game(conn, game_id, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/games/{game_id}")
def remove_sidequest_game(game_id: str) -> Dict[str, bool]:
    conn = get_sidequest_connection()
    try:
        delete_game(conn, game_id)
        return {"deleted": True}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/map-upload", response_model=SidequestGameSummary)
async def upload_sidequest_map(game_id: str, file: UploadFile = File(...)):
    raw = await file.read(_MAX_MAP_IMAGE_BYTES + 1)
    if len(raw) > _MAX_MAP_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Map image exceeds 32 MB limit.")
    mime = _sniff_image_mime(raw)
    if not mime:
        raise HTTPException(status_code=400, detail="Map image must be a valid PNG, JPEG, or WebP file.")
    ext = _MAP_EXT_BY_MIME[mime]
    safe_gid = re.sub(r"[^a-zA-Z0-9_-]", "-", game_id)[:40] or "game"
    filename = f"{safe_gid}_{uuid.uuid4().hex[:10]}.{ext}"

    conn = get_sidequest_connection()
    try:
        # Clean up previous disk-backed map file if one existed for this game
        old_row = conn.execute("SELECT map_image_url FROM sq_games WHERE id = ?", (game_id,)).fetchone()
        if not old_row:
            raise ValueError(f"Game '{game_id}' not found.")

        SIDEQUEST_MAPS_DIR.mkdir(parents=True, exist_ok=True)
        target_path = SIDEQUEST_MAPS_DIR / filename
        target_path.write_bytes(raw)

        old_url = str(old_row["map_image_url"] or "")
        if old_url.startswith("/api/sidequest/maps/"):
            old_name = old_url.rsplit("/", 1)[-1]
            if _SAFE_MAP_FILENAME_RE.fullmatch(old_name):
                try:
                    (SIDEQUEST_MAPS_DIR / old_name).unlink(missing_ok=True)
                except OSError:
                    pass

        local_url = f"/api/sidequest/maps/{filename}"
        return update_game(conn, game_id, {"map_image_url": local_url, "map_mode": "custom_image"})
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.get("/maps/{filename}")
def get_sidequest_uploaded_map(filename: str):
    if not _SAFE_MAP_FILENAME_RE.fullmatch(filename):
        raise HTTPException(status_code=400, detail="Invalid map filename.")
    target = SIDEQUEST_MAPS_DIR / filename
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Map image not found.")
    ext = filename.rsplit(".", 1)[-1].lower()
    media_type = _MAP_MIME_BY_EXT.get(ext, "application/octet-stream")
    return FileResponse(target, media_type=media_type, headers={"Cache-Control": "public, max-age=86400"})


@router.get("/icons/{game_id}/{filename}")
def get_sidequest_game_icon(game_id: str, filename: str):
    if not _SAFE_GAME_ID_RE.fullmatch(game_id) or not _SAFE_ICON_FILENAME_RE.fullmatch(filename):
        raise HTTPException(status_code=400, detail="Invalid icon path.")
    icons_root = SIDEQUEST_ICONS_DIR.resolve()
    target = (icons_root / game_id / filename).resolve()
    if not target.is_relative_to(icons_root) or not target.is_file():
        raise HTTPException(status_code=404, detail="Icon not found.")
    ext = filename.rsplit(".", 1)[-1].lower()
    media_type = _MAP_MIME_BY_EXT.get(ext, "image/webp")
    return FileResponse(target, media_type=media_type, headers={"Cache-Control": "public, max-age=86400"})


@router.post("/games/{game_id}/import/preview", response_model=SidequestImportPreviewResponse)
async def preview_sidequest_import(
    game_id: str,
    file: UploadFile = File(...),
    target_kind: str = Form("auto"),
):
    raw = await file.read(_MAX_IMPORT_BYTES + 1)
    if len(raw) > _MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="Import file exceeds 25 MB limit.")
    conn = get_sidequest_connection()
    try:
        games = {g.id: g for g in list_games(conn)}
        if game_id not in games:
            raise ValueError(f"Game '{game_id}' not found.")
        return preview_import_file(
            raw_bytes=raw,
            filename=file.filename or "import.json",
            target_kind=target_kind,
            calibration=games[game_id].coord_calibration,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/import/ai-map", response_model=SidequestAiMapResponse)
def ai_map_sidequest_import(game_id: str, payload: SidequestAiMapRequest):
    core_conn = get_connection()
    sq_conn = get_sidequest_connection()
    try:
        if not sq_conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
        mapping, model_used = ai_suggest_import_mapping(
            core_conn,
            target_kind=payload.target_kind,
            available_fields=payload.available_fields,
            sample_rows=payload.sample_rows,
            local_only=payload.local_only,
        )
        return SidequestAiMapResponse(mapping=mapping, model_used=model_used)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI field mapper error: {exc}")
    finally:
        core_conn.close()
        sq_conn.close()


@router.post("/games/{game_id}/import/commit", response_model=SidequestImportCommitResponse)
async def commit_sidequest_import(
    game_id: str,
    file: UploadFile = File(...),
    options_json: str = Form("{}"),
):
    raw = await file.read(_MAX_IMPORT_BYTES + 1)
    if len(raw) > _MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="Import file exceeds 25 MB limit.")
    try:
        raw_opts = json.loads(options_json or "{}")
        options = SidequestImportCommitOptions(**raw_opts)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid import options JSON: {exc}")

    conn = get_sidequest_connection()
    try:
        games = {g.id: g for g in list_games(conn)}
        if game_id not in games:
            raise ValueError(f"Game '{game_id}' not found.")
        return commit_import_file(
            conn,
            game_id=game_id,
            raw_bytes=raw,
            filename=file.filename or "import.json",
            options=options,
            calibration=games[game_id].coord_calibration,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/pins", response_model=SidequestPinItem)
def create_sidequest_pin(game_id: str, payload: SidequestPinCreate):
    conn = get_sidequest_connection()
    try:
        return create_pin(conn, game_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/pins/{pin_id}", response_model=SidequestPinItem)
def patch_sidequest_pin(pin_id: str, payload: SidequestPinUpdate):
    conn = get_sidequest_connection()
    try:
        return update_pin(conn, pin_id, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/pins/{pin_id}")
def remove_sidequest_pin(pin_id: str) -> Dict[str, bool]:
    conn = get_sidequest_connection()
    try:
        delete_pin(conn, pin_id)
        return {"deleted": True}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/resource-finder", response_model=SidequestResourceFinderResponse)
def run_sidequest_resource_finder(game_id: str, payload: SidequestResourceFinderRequest):
    conn = get_sidequest_connection()
    try:
        return find_nearest_resources(
            conn,
            game_id=game_id,
            base_x=payload.base_x,
            base_y=payload.base_y,
            categories=payload.categories,
            radius=payload.radius,
            include_found=payload.include_found,
            map_layer=payload.map_layer,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/recipes", response_model=SidequestRecipeItem)
def create_sidequest_recipe(game_id: str, payload: SidequestRecipeCreate):
    conn = get_sidequest_connection()
    try:
        return create_recipe(conn, game_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/craft-calc", response_model=SidequestCraftCalcResponse)
def run_sidequest_craft_calc(game_id: str, payload: SidequestCraftCalcRequest):
    conn = get_sidequest_connection()
    try:
        return compute_crafting_plan(
            conn,
            game_id=game_id,
            recipe_id=payload.recipe_id,
            quantity=payload.quantity,
            owned_raw=payload.owned_raw,
            owned_intermediate=payload.owned_intermediate,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.get("/games/{game_id}/shopping-bom", response_model=SidequestShoppingBomResponse)
def read_sidequest_shopping_bom(game_id: str):
    conn = get_sidequest_connection()
    try:
        return compute_shopping_list_bom(conn, game_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/shopping-list", response_model=SidequestShoppingItem)
def create_sidequest_shopping_item(game_id: str, payload: SidequestShoppingCreate):
    conn = get_sidequest_connection()
    try:
        return add_shopping_item(
            conn,
            game_id=game_id,
            item_name=payload.item_name,
            quantity=payload.quantity,
            recipe_id=payload.recipe_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/shopping-list/{item_id}", response_model=SidequestShoppingItem)
def patch_sidequest_shopping_item(item_id: int, payload: SidequestShoppingUpdate):
    conn = get_sidequest_connection()
    try:
        return update_shopping_item(conn, item_id, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/shopping-list/{item_id}")
def remove_sidequest_shopping_item(item_id: int) -> Dict[str, bool]:
    conn = get_sidequest_connection()
    try:
        delete_shopping_item(conn, item_id)
        return {"deleted": True}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/tech", response_model=SidequestTechItem)
def create_sidequest_tech(game_id: str, payload: SidequestTechCreate):
    conn = get_sidequest_connection()
    try:
        return create_tech_node(conn, game_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/tech/{tech_id}", response_model=SidequestTechItem)
def patch_sidequest_tech(tech_id: str, payload: SidequestTechUpdate):
    conn = get_sidequest_connection()
    try:
        return update_tech_node(conn, tech_id, bool(payload.unlocked))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/quests", response_model=SidequestQuestItem)
def create_sidequest_quest(game_id: str, payload: SidequestQuestCreate):
    conn = get_sidequest_connection()
    try:
        return create_quest(conn, game_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/quests/{quest_id}", response_model=SidequestQuestItem)
def patch_sidequest_quest(quest_id: str, payload: SidequestQuestUpdate):
    conn = get_sidequest_connection()
    try:
        return update_quest(conn, quest_id, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/journal", response_model=SidequestJournalItem)
def create_sidequest_journal(game_id: str, payload: SidequestJournalCreate):
    conn = get_sidequest_connection()
    try:
        return add_journal_entry(conn, game_id, payload.title, payload.body, tags=payload.tags)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/journal/{entry_id}")
def remove_sidequest_journal(entry_id: int) -> Dict[str, bool]:
    conn = get_sidequest_connection()
    try:
        delete_journal_entry(conn, entry_id)
        return {"deleted": True}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.get("/games/{game_id}/search", response_model=SidequestSearchResponse)
def search_sidequest_game(game_id: str, q: str = Query(default=""), limit: int = Query(default=24, ge=1, le=50)):
    conn = get_sidequest_connection()
    try:
        hits = search_game_content(conn, game_id, q, limit=limit)
        return SidequestSearchResponse(query=q, hits=hits)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/games/{game_id}/ask", response_model=SidequestAskResponse)
def ask_sidequest_ai(game_id: str, payload: SidequestAskRequest):
    core_conn = get_connection()
    sq_conn = get_sidequest_connection()
    try:
        return ask_sidequest_copilot(
            core_conn,
            sq_conn,
            game_id=game_id,
            question=payload.question,
            spoiler_free=payload.spoiler_free,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI companion error: {exc}")
    finally:
        core_conn.close()
        sq_conn.close()


@router.get("/games/{game_id}/compendium")
def read_sidequest_compendium(game_id: str) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        if not conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
        comp = get_game_data(conn, game_id, "compendium") or {}
        pal_captures = get_game_data(conn, game_id, "pal_captures") or {}
        owned_pals = get_game_data(conn, game_id, "owned_pals") or []
        saved_inv = get_game_data(conn, game_id, "saved_inventory") or {}
        lab_done = get_game_data(conn, game_id, "lab_research_done") or []
        return {
            "game_id": game_id,
            "pals": comp.get("pals") or [],
            "breeding_specials": comp.get("breeding_specials") or [],
            "habitats": comp.get("habitats") or {},
            "item_sources": comp.get("item_sources") or {},
            "passives": comp.get("passives") or {},
            "lab_research": comp.get("lab_research") or [],
            "pal_captures": pal_captures if isinstance(pal_captures, dict) else {},
            "owned_pals": owned_pals if isinstance(owned_pals, list) else [],
            "saved_inventory": saved_inv if isinstance(saved_inv, dict) else {},
            "lab_research_done": lab_done if isinstance(lab_done, list) else [],
            "entries": build_generic_compendium_entries(conn, game_id),
        }
    finally:
        conn.close()


_DEFAULT_STEAM_COMMON_DIRS = (
    [
        r"D:\SteamLibrary\steamapps\common",
        r"C:\Program Files (x86)\Steam\steamapps\common",
        r"E:\SteamLibrary\steamapps\common",
    ]
    if sys.platform == "win32"
    else [
        str(Path.home() / ".local/share/Steam/steamapps/common"),
        str(Path.home() / ".steam/steam/steamapps/common"),
        str(Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common"),
    ]
)
_STEAM_VDF_PATH = (
    Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf")
    if sys.platform == "win32"
    else Path.home() / ".local/share/Steam/steamapps/libraryfolders.vdf"
)
_STEAM_SKIP_FOLDERS = {
    "steamworks shared",
    "steam controller configs",
    "steamvr",
}


def _scan_installed_steam_games(conn, extra_paths: str = "") -> SidequestSteamScanResponse:
    """Detect installed Steam games and identify Unreal Engine / Unity / Godot titles."""
    existing_rows = conn.execute("SELECT id, name FROM sq_games").fetchall()
    existing_lookup = {str(r["name"]).strip().lower(): str(r["id"]) for r in existing_rows}
    existing_ids = {str(r["id"]).strip().lower(): str(r["id"]) for r in existing_rows}

    candidate_roots: List[Path] = [Path(p) for p in _DEFAULT_STEAM_COMMON_DIRS]
    for raw_extra in (extra_paths or "").split(";"):
        cleaned = raw_extra.strip()
        if cleaned:
            candidate_roots.append(Path(cleaned))

    # Also read libraryfolders.vdf from standard Steam installation if present
    vdf_path = _STEAM_VDF_PATH
    if isinstance(vdf_path, Path) and vdf_path.is_file():
        try:
            vdf_text = vdf_path.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf_text):
                lib_path = Path(m.group(1).replace("\\\\", "\\")) / "steamapps" / "common"
                candidate_roots.append(lib_path)
        except Exception:
            pass

    seen_roots: set[str] = set()
    seen_folders: set[str] = set()
    libraries_checked: List[str] = []
    detected: List[SidequestSteamGameItem] = []

    for root in candidate_roots:
        norm = str(root).rstrip("\\/").lower()
        if not norm or norm in seen_roots:
            continue
        seen_roots.add(norm)
        if not root.is_dir():
            continue
        libraries_checked.append(str(root))
        try:
            children = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except Exception:
            continue
        for folder in children:
            if not folder.is_dir():
                continue
            fname_low = folder.name.strip().lower()
            if fname_low in _STEAM_SKIP_FOLDERS or fname_low.startswith("proton") or fname_low in seen_folders:
                continue
            seen_folders.add(fname_low)

            engine = "Other"
            ue_pak_count = 0
            try:
                paks_matches = list(folder.glob("*/Content/Paks/*.pak")) + list(folder.glob("Content/Paks/*.pak"))
                if paks_matches:
                    engine = "Unreal Engine"
                    ue_pak_count = len(paks_matches)
                elif (folder / "UnityPlayer.dll").is_file() or any(folder.glob("*_Data")):
                    engine = "Unity"
                elif any(folder.glob("*.pck")):
                    engine = "Godot"
            except Exception:
                pass

            slug = re.sub(r"[^a-z0-9]+", "-", fname_low).strip("-")
            matched_id = existing_lookup.get(fname_low) or existing_ids.get(slug)
            if not matched_id:
                for g_name_low, gid in existing_lookup.items():
                    if g_name_low in fname_low or fname_low in g_name_low:
                        matched_id = gid
                        break

            detected.append(
                SidequestSteamGameItem(
                    name=folder.name,
                    folder_name=folder.name,
                    install_path=str(folder),
                    library_root=str(root),
                    engine=engine,
                    ue_pak_count=ue_pak_count,
                    already_added=bool(matched_id),
                    matched_game_id=matched_id,
                )
            )

    detected.sort(key=lambda g: g.name.lower())
    return SidequestSteamScanResponse(libraries_checked=libraries_checked, games=detected)


@router.get("/steam-games", response_model=SidequestSteamScanResponse)
def scan_sidequest_steam_games(extra_paths: str = Query(default="")):
    conn = get_sidequest_connection()
    try:
        return _scan_installed_steam_games(conn, extra_paths=extra_paths)
    finally:
        conn.close()


_EXPORTS_DIR = Path(__file__).resolve().parents[4] / "tools" / "sidequest-ue-extract" / "exports"


def _inspect_pak_footer(pak_path: Path) -> Tuple[Optional[bool], Optional[int]]:
    """Read Unreal .pak trailer magic to detect bEncryptedIndex and pak format version."""
    try:
        sz = pak_path.stat().st_size
        if sz < 48:
            return None, None
        read_sz = min(256, sz)
        with pak_path.open("rb") as fh:
            fh.seek(sz - read_sz)
            tail = fh.read(read_sz)
        pos = tail.find(b"\xe1\x12\x6f\x5a")
        if pos < 1 or pos + 8 > len(tail):
            return None, None
        encrypted_idx = bool(tail[pos - 1])
        pak_ver = struct.unpack_from("<I", tail, pos + 4)[0]
        return encrypted_idx, int(pak_ver)
    except Exception:
        return None, None


def _inspect_utoc_header(utoc_path: Path) -> Tuple[Optional[bool], Optional[int]]:
    """Read Unreal IoStore .utoc header for version and EIoContainerFlags::Encrypted (0x02)."""
    try:
        with utoc_path.open("rb") as fh:
            hdr = fh.read(144)
        if len(hdr) < 32 or hdr[:16] != b"-==--==--==--==-":
            return None, None
        utoc_ver = int(hdr[16])
        encrypted = bool(hdr[80] & 0x02) if (utoc_ver >= 3 and len(hdr) >= 84) else None
        return encrypted, utoc_ver
    except Exception:
        return None, None


def _find_best_shipping_exe(root: Path) -> str:
    skip = ("crashreportclient", "epicwebhelper", "unrealcefsubprocess", "prereq", "unins", "setup")
    candidates: List[Tuple[int, int, str]] = []
    try:
        for exe in root.glob("*/Binaries/Win64/*.exe"):
            low = exe.name.lower()
            if any(tok in low for tok in skip):
                continue
            try:
                sz = exe.stat().st_size
            except Exception:
                sz = 0
            prio = 0 if "shipping" in low else 1
            candidates.append((prio, -sz, str(exe)))
    except Exception:
        pass
    if not candidates:
        try:
            for exe in root.glob("*.exe"):
                low = exe.name.lower()
                if any(tok in low for tok in skip):
                    continue
                try:
                    sz = exe.stat().st_size
                except Exception:
                    sz = 0
                candidates.append((2, -sz, str(exe)))
        except Exception:
            pass
    if not candidates:
        return ""
    candidates.sort()
    return candidates[0][2]


def _find_save_dirs(tokens: List[str]) -> Tuple[List[str], int]:
    roots: List[Path] = []
    for env_key in ("LOCALAPPDATA", "APPDATA"):
        val = os.environ.get(env_key)
        if val:
            roots.append(Path(val))
    roots.append(Path.home() / "Documents" / "My Games")

    clean_tokens = [t.lower() for t in tokens if len(t) >= 4]
    found: List[str] = []
    seen: set[str] = set()
    save_files = 0
    for base in roots:
        try:
            if not base.is_dir():
                continue
            children = list(base.iterdir())
        except Exception:
            continue
        for child in children:
            if not child.is_dir():
                continue
            cname = child.name.lower()
            if not any(tok in cname for tok in clean_tokens):
                continue
            save_sub = child / "Saved" / "SaveGames"
            target = save_sub if save_sub.is_dir() else child
            norm = str(target)
            if norm.lower() in seen:
                continue
            seen.add(norm.lower())
            found.append(norm)
            try:
                for f in target.rglob("*"):
                    if f.is_file() and f.suffix.lower() in (".sav", ".meta"):
                        save_files += 1
            except Exception:
                pass
    return found[:6], save_files


def _probe_steam_game_install(install_path: str, game_name: str = "") -> SidequestSteamProbeResponse:
    root = Path(install_path.strip())
    if not root.is_dir():
        return SidequestSteamProbeResponse(
            install_path=install_path,
            exists=False,
            readiness="manual",
            summary="Install directory is not accessible on disk.",
            next_steps=["Verify the game install path or use MapGenie / Image Upload in Sidequest."],
        )

    paks_files: List[Path] = []
    utoc_files: List[Path] = []
    ucas_files: List[Path] = []
    paks_dir = ""
    try:
        paks_files = list(root.glob("*/Content/Paks/*.pak")) + list(root.glob("Content/Paks/*.pak"))
        utoc_files = list(root.glob("*/Content/Paks/*.utoc")) + list(root.glob("Content/Paks/*.utoc"))
        ucas_files = list(root.glob("*/Content/Paks/*.ucas")) + list(root.glob("Content/Paks/*.ucas"))
        if paks_files:
            paks_dir = str(paks_files[0].parent)
        elif utoc_files:
            paks_dir = str(utoc_files[0].parent)
    except Exception:
        pass

    engine = "Other"
    if paks_files or utoc_files:
        engine = "Unreal Engine"
    else:
        try:
            if (root / "UnityPlayer.dll").is_file() or any(root.glob("*_Data")):
                engine = "Unity"
            elif any(root.glob("*.pck")):
                engine = "Godot"
        except Exception:
            pass

    total_bytes = 0
    for f in [*paks_files, *ucas_files]:
        try:
            total_bytes += f.stat().st_size
        except Exception:
            pass
    total_gb = round(total_bytes / (1024 ** 3), 2)

    if engine != "Unreal Engine":
        tokens = [game_name or root.name, root.name]
        save_dirs, save_cnt = _find_save_dirs(tokens)
        return SidequestSteamProbeResponse(
            install_path=str(root),
            exists=True,
            engine=engine,
            save_dirs_found=save_dirs,
            save_file_count=save_cnt,
            readiness="unity_or_godot" if engine in ("Unity", "Godot") else "manual",
            summary=f"{engine} install detected (no Unreal .pak/.utoc archives).",
            next_steps=[
                "Use AI Auto-Build + MapGenie embed URL, or upload a map image and use 2-Point Calibration.",
                f"Found {save_cnt} local save file(s)." if save_cnt else "Check PCGamingWiki / AssetRipper if extracting sprites or icons.",
            ],
        )

    encrypted: Optional[bool] = None
    pak_ver: Optional[int] = None
    utoc_ver: Optional[int] = None
    enc_parts: List[str] = []

    if paks_files:
        largest_pak = max(paks_files, key=lambda p: p.stat().st_size if p.exists() else 0)
        pak_enc, pak_ver = _inspect_pak_footer(largest_pak)
        if pak_enc is not None:
            encrypted = pak_enc
            enc_parts.append(f"PAK bEncryptedIndex={int(pak_enc)} (v{pak_ver})")

    if utoc_files:
        largest_utoc = max(utoc_files, key=lambda p: p.stat().st_size if p.exists() else 0)
        utoc_enc, utoc_ver = _inspect_utoc_header(largest_utoc)
        if utoc_enc is not None:
            if encrypted is None:
                encrypted = utoc_enc
            elif utoc_enc:
                encrypted = True
            enc_parts.append(f"IoStore UTOC v{utoc_ver} encrypted={int(utoc_enc)}")
        elif utoc_ver is not None:
            enc_parts.append(f"IoStore UTOC v{utoc_ver}")

    if utoc_ver is not None and utoc_ver >= 8:
        ue_hint = "UE 5.4 / 5.5+"
    elif utoc_ver is not None and utoc_ver >= 5:
        ue_hint = "UE 5.1–5.3"
    elif utoc_ver is not None:
        ue_hint = "UE 4.26–5.0"
    elif pak_ver is not None and pak_ver >= 11:
        ue_hint = "UE 4.27 / UE 5.x"
    else:
        ue_hint = "Unreal Engine"

    shipping_exe = _find_best_shipping_exe(root)
    proj_dir_name = Path(paks_dir).parents[1].name if paks_dir and len(Path(paks_dir).parents) >= 2 else ""

    raw_slugs = [game_name, root.name, proj_dir_name]
    tokens = list(dict.fromkeys([t.strip() for s in raw_slugs if s for t in re.split(r"[^A-Za-z0-9]+", s) if t] + [s for s in raw_slugs if s]))
    usmap_path = ""
    if _EXPORTS_DIR.is_dir():
        try:
            for cand in sorted(_EXPORTS_DIR.glob("*.usmap")):
                c_low = cand.stem.lower()
                if any(tok.lower() in c_low or c_low in tok.lower() for tok in tokens if len(tok) >= 4):
                    usmap_path = str(cand)
                    break
        except Exception:
            pass

    save_dirs, save_cnt = _find_save_dirs([s for s in raw_slugs if s])

    if encrypted is True:
        readiness = "needs_aes_key"
        summary = f"{ue_hint} IoStore/PAK install ({len(paks_files)} pak, {len(utoc_files)} utoc, {total_gb} GB) — AES encrypted."
        steps = [
            "Obtain the community 64-hex AES key for this title before scanning with SidequestUeExtract.",
            "Generate .usmap from the Shipping .exe (skip if already generated)." if shipping_exe and not usmap_path else "Run SidequestUeExtract scan/export-json with --usmap and --aes.",
            "Check ST_Mappins / DataTables / WBP_Map and stitch map tiles before ingesting.",
            "Check MapGenie (mapgenie.io) for curated categories (Manuals, Legendary Equipment, Collectibles) to pair with game-file data.",
        ]
    else:
        readiness = "ready_unencrypted"
        state_lbl = "unencrypted index" if encrypted is False else "index unverified"
        summary = f"{ue_hint} install ({len(paks_files)} pak, {len(utoc_files)} utoc, {total_gb} GB) — {state_lbl}."
        steps = [
            "Ready for direct SidequestUeExtract gen-usmap -> scan -> export-json pipeline (no AES key needed)." if encrypted is False else "Test SidequestUeExtract scan with empty key first.",
            f"Save folder detected ({save_cnt} save files) — potential Save Sync candidate." if save_dirs else "No local AppData save folder matched yet.",
            "Check MapGenie (mapgenie.io) for curated categories (Manuals, Legendary Equipment, Collectibles) to pair with game-file data.",
        ]

    return SidequestSteamProbeResponse(
        install_path=str(root),
        exists=True,
        engine=engine,
        paks_dir=paks_dir,
        pak_count=len(paks_files),
        utoc_count=len(utoc_files),
        ucas_count=len(ucas_files),
        total_pak_size_gb=total_gb,
        encrypted=encrypted,
        encryption_detail=" · ".join(enc_parts),
        pak_version=pak_ver,
        utoc_version=utoc_ver,
        ue_version_hint=ue_hint,
        shipping_exe=shipping_exe,
        usmap_exists=bool(usmap_path),
        usmap_path=usmap_path,
        save_dirs_found=save_dirs,
        save_file_count=save_cnt,
        readiness=readiness,
        summary=summary,
        next_steps=steps,
    )


@router.post("/steam-games/probe", response_model=SidequestSteamProbeResponse)
def probe_sidequest_steam_game(req: SidequestSteamProbeRequest):
    return _probe_steam_game_install(req.install_path, req.game_name)


@router.post("/library/mapgenie-sweep")
def run_sidequest_mapgenie_sweep(overwrite: bool = Query(default=False)) -> Dict[str, Any]:
    from .mapgenie_catalog import sweep_library_mapgenie

    conn = get_sidequest_connection()
    try:
        return sweep_library_mapgenie(conn, overwrite=overwrite)
    finally:
        conn.close()


@router.post("/recon")
def run_sidequest_pre_import_recon(payload: SidequestReconRequest) -> Dict[str, Any]:
    from .recon import build_pre_import_recon

    conn = get_sidequest_connection()
    try:
        return build_pre_import_recon(
            conn,
            library_id=payload.library_id,
            game_name=payload.game_name,
            install_path=payload.install_path,
            deep_ue_peek=payload.deep_ue_peek,
            probe_fn=_probe_steam_game_install,
        )
    finally:
        conn.close()


@router.get("/games/{game_id}/export")
def export_sidequest_game_pack(game_id: str) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        if not conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
        return export_game_pack(conn, game_id)
    finally:
        conn.close()


@router.post("/games/{game_id}/lab-research")
def toggle_sidequest_lab_research(
    game_id: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    research_id = str(payload.get("research_id") or "").strip()
    if not research_id:
        raise HTTPException(status_code=400, detail="Missing research_id.")
    completed = bool(payload.get("completed", True))
    conn = get_sidequest_connection()
    try:
        if not conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
        cur = get_game_data(conn, game_id, "lab_research_done")
        done_list = [str(x) for x in cur] if isinstance(cur, list) else []
        if completed and research_id not in done_list:
            done_list.append(research_id)
        elif not completed and research_id in done_list:
            done_list = [x for x in done_list if x != research_id]
        set_game_data(conn, game_id, "lab_research_done", done_list)
        return {"game_id": game_id, "lab_research_done": done_list}
    finally:
        conn.close()


@router.get("/games/{game_id}/inventory")
def read_sidequest_inventory(game_id: str) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        if not conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
        saved_inv = get_game_data(conn, game_id, "saved_inventory") or {}
        by_name = saved_inv.get("by_name") if isinstance(saved_inv, dict) else {}
        return {
            "game_id": game_id,
            "by_name": by_name if isinstance(by_name, dict) else {},
            "count": len(by_name) if isinstance(by_name, dict) else 0,
            "updated_at": saved_inv.get("updated_at", "") if isinstance(saved_inv, dict) else "",
        }
    finally:
        conn.close()


@router.post("/games/{game_id}/inventory")
def update_sidequest_inventory(game_id: str, payload: SidequestInventoryPayload) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        if not conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
        existing = get_game_data(conn, game_id, "saved_inventory") or {}
        cleaned = {
            str(k).strip(): max(0, int(v))
            for k, v in payload.by_name.items()
            if str(k).strip() and int(v) > 0
        }
        now_iso = datetime.now(timezone.utc).isoformat()
        updated = {
            "by_name": cleaned,
            "by_static_id": existing.get("by_static_id", {}) if isinstance(existing, dict) else {},
            "updated_at": now_iso,
        }
        set_game_data(conn, game_id, "saved_inventory", updated)
        return {
            "game_id": game_id,
            "by_name": cleaned,
            "count": len(cleaned),
            "updated_at": now_iso,
        }
    finally:
        conn.close()


@router.get("/games/{game_id}/saves/discover")
def discover_sidequest_saves(game_id: str) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        if not conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
    finally:
        conn.close()

    provider = get_save_sync_provider(game_id)
    if not provider:
        return {
            "game_id": game_id,
            "supported": False,
            "save_root": "",
            "worlds": [],
        }

    return {
        "game_id": game_id,
        "supported": True,
        "save_root": str(provider["get_root"]()),
        "worlds": provider["discover"](),
    }


@router.post("/games/{game_id}/saves/sync", response_model=SidequestSaveSyncResponse)
def sync_sidequest_save(game_id: str, payload: SidequestSaveSyncRequest):
    provider = get_save_sync_provider(game_id)
    if not provider:
        raise HTTPException(status_code=400, detail="Live save sync is not enabled for this game.")
    conn = get_sidequest_connection()
    try:
        if not conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
        res = provider["sync"](
            conn,
            game_id=game_id,
            world_path=payload.world_path,
            options=payload.model_dump(),
        )
        return SidequestSaveSyncResponse(**res)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to parse save data: {exc}")
    finally:
        conn.close()


@router.get("/games/{game_id}/live-position")
@router.get("/games/{game_id}/saves/live-position")
def read_sidequest_live_position(
    game_id: str,
    world_path: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        if not conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
        last_sync = get_game_data(conn, game_id, "last_save_sync") or {}
    finally:
        conn.close()

    try:
        return resolve_live_position(game_id, last_sync=last_sync, world_path=world_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/games/{game_id}/live-position")
def push_sidequest_live_position(
    game_id: str,
    payload: SidequestLivePositionPushRequest,
) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        row = conn.execute(
            "SELECT coord_calibration_json FROM sq_games WHERE id = ?",
            (game_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
        try:
            cal = json.loads(row["coord_calibration_json"] or "{}")
        except Exception:
            cal = None
    finally:
        conn.close()

    try:
        pos = push_live_position(game_id, payload.model_dump(), coord_calibration=cal)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "game_id": game_id,
        "supported": True,
        "active": True,
        "mode": "telemetry_push",
        **pos,
    }


@router.delete("/games/{game_id}/live-position")
def clear_sidequest_live_position(game_id: str) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        if not conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Game '{game_id}' not found.")
    finally:
        conn.close()
    return {"ok": True, "cleared": clear_pushed_position(game_id)}


# ---------------------------------------------------------------------------
# Game Hub: Full Steam Catalog, Local Installed Manifests, Wishlist & AI Triage
# ---------------------------------------------------------------------------


@router.get("/hub/overview")
def read_sidequest_hub_overview() -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return get_library_overview(conn)
    finally:
        conn.close()


@router.get("/hub/news")
def read_sidequest_hub_news(
    limit_games: int = Query(default=6, ge=1, le=12),
    force: bool = Query(default=False),
) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return {"items": get_hub_recent_news(conn, limit_games=limit_games, force=force)}
    finally:
        conn.close()


@router.get("/library")
def read_sidequest_library(include_hidden: bool = Query(default=False)) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        items = list_library_games(conn, include_hidden=include_hidden)
        cols: set[str] = set()
        genres: set[str] = set()
        franchises: set[str] = set()
        for it in items:
            cols.update(it.get("collections") or [])
            genres.update(it.get("genres") or [])
            if it.get("franchise"):
                franchises.add(str(it["franchise"]))
        return {
            "games": items,
            "collections": sorted(cols, key=str.lower),
            "genres": sorted(genres, key=str.lower),
            "franchises": sorted(franchises, key=str.lower),
            "settings": get_steam_hub_settings(conn, include_secret=False),
        }
    finally:
        conn.close()


@router.post("/library/settings")
def update_sidequest_library_settings(payload: SidequestSteamSettingsSaveRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        if payload.clear_api_key:
            clear_steam_api_key(conn)
        if payload.clear_igdb:
            clear_igdb_credentials(conn)
        return save_steam_hub_settings(
            conn,
            steam_api_key=payload.steam_api_key,
            steam_id=payload.steam_id,
            extra_steam_paths=payload.extra_steam_paths,
            igdb_client_id=payload.igdb_client_id,
            igdb_client_secret=payload.igdb_client_secret,
        )
    finally:
        conn.close()


@router.post("/library/sync-steam")
def run_sidequest_steam_sync(payload: SidequestSteamSyncRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return sync_steam_library(
            conn,
            steam_api_key=payload.steam_api_key,
            steam_id=payload.steam_id,
            extra_steam_paths=payload.extra_steam_paths,
            include_web_api=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/library/sync-local")
def run_sidequest_local_manifest_sync(payload: SidequestSteamSyncRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return sync_steam_library(
            conn,
            extra_steam_paths=payload.extra_steam_paths,
            include_web_api=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/library/enrich")
def run_sidequest_library_enrich(payload: SidequestEnrichRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return enrich_library_metadata(conn, limit=payload.limit, appids=payload.appids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/library/sync-achievements")
def run_sidequest_achievements_sync(payload: SidequestAchievementsSyncRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return sync_library_achievements_batch(conn, limit=payload.limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/library/enrich-igdb")
def run_sidequest_igdb_enrich(payload: SidequestIgdbEnrichRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return enrich_library_igdb(
            conn,
            limit=payload.limit,
            client_id=payload.igdb_client_id,
            client_secret=payload.igdb_client_secret,
            appids=payload.appids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/library/enrich-job")
def read_sidequest_enrich_job() -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return get_enrichment_job_status(conn)
    finally:
        conn.close()


@router.post("/library/enrich-job/start")
def begin_sidequest_enrich_job(payload: SidequestEnrichJobStartRequest) -> Dict[str, Any]:
    return start_enrichment_job(
        include_steam=payload.include_steam,
        include_igdb=payload.include_igdb,
        include_achievements=payload.include_achievements,
    )


@router.post("/library/enrich-job/stop")
def halt_sidequest_enrich_job() -> Dict[str, Any]:
    return stop_enrichment_job()


@router.get("/library/{item_id}/intel")
def read_sidequest_library_intel(item_id: int, force: bool = Query(default=False)) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return get_game_intel(conn, item_id, force=force)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/library")
def create_sidequest_library_entry(payload: SidequestLibraryCreateRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return create_manual_library_game(
            conn,
            title=payload.title,
            platform=payload.platform,
            steam_appid=payload.steam_appid,
            status=payload.status,
            genres=payload.genres,
            tags=payload.tags,
            collections=payload.collections,
            installed=payload.installed,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/library/bulk")
def bulk_update_sidequest_library(payload: SidequestLibraryBulkRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        count = bulk_update_library_games(
            conn,
            item_ids=payload.item_ids,
            status=payload.status,
            add_collection=payload.add_collection,
            remove_collection=payload.remove_collection,
            add_tag=payload.add_tag,
            hidden=payload.hidden,
        )
        return {"updated_count": count}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/library/{item_id}")
def patch_sidequest_library_entry(item_id: int, payload: SidequestLibraryUpdateRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return update_library_game(
            conn,
            item_id,
            status=payload.status,
            priority=payload.priority,
            user_rating=payload.user_rating,
            tags=payload.tags,
            collections=payload.collections,
            notes=payload.notes,
            hidden=payload.hidden,
            mapgenie_url=payload.mapgenie_url,
            taste_stance=payload.taste_stance,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/library/{item_id}")
def remove_sidequest_library_entry(item_id: int) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        delete_library_game(conn, item_id)
        return {"deleted": True, "id": item_id}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/library/{item_id}/promote")
def promote_sidequest_library_entry(item_id: int, payload: SidequestPromoteRequest) -> Dict[str, Any]:
    core_conn = get_connection()
    sq_conn = get_sidequest_connection()
    try:
        return promote_library_game_to_companion(
            core_conn,
            sq_conn,
            item_id,
            mode=payload.mode,
            focus_notes=payload.focus_notes,
            guide_url=payload.guide_url,
            local_only=payload.local_only,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        sq_conn.close()
        core_conn.close()


@router.get("/wishlist")
def read_sidequest_wishlist() -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return {
            "items": list_wishlist_items(conn),
            "settings": get_steam_hub_settings(conn, include_secret=False),
        }
    finally:
        conn.close()


@router.post("/wishlist/sync")
def sync_sidequest_wishlist(payload: SidequestSteamSyncRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return sync_steam_wishlist(
            conn,
            steam_api_key=payload.steam_api_key,
            steam_id=payload.steam_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/wishlist")
def create_sidequest_wishlist_entry(payload: SidequestWishlistCreateRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return add_manual_wishlist_item(
            conn,
            title=payload.title,
            steam_appid=payload.steam_appid,
            release_date=payload.release_date,
            is_coming_soon=payload.is_coming_soon,
            price_formatted=payload.price_formatted,
            discount_pct=payload.discount_pct,
            notes=payload.notes,
            priority=payload.priority,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/wishlist/{steam_appid}")
def patch_sidequest_wishlist_entry(steam_appid: int, payload: SidequestWishlistUpdateRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return update_wishlist_item(
            conn,
            steam_appid,
            notes=payload.notes,
            priority=payload.priority,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/wishlist/{steam_appid}")
def remove_sidequest_wishlist_entry(steam_appid: int) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        delete_wishlist_item(conn, steam_appid)
        return {"deleted": True, "steam_appid": steam_appid}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/ai/tonight")
def run_sidequest_play_tonight(payload: SidequestPlayTonightRequest) -> Dict[str, Any]:
    core_conn = get_connection()
    sq_conn = get_sidequest_connection()
    try:
        return recommend_play_tonight(
            core_conn,
            sq_conn,
            mood=payload.mood,
            installed_only=payload.installed_only,
            unplayed_only=payload.unplayed_only,
            include_curated_lists=payload.include_curated_lists,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        sq_conn.close()
        core_conn.close()


@router.post("/ai/organize")
def run_sidequest_ai_organize(payload: SidequestOrganizeRequest) -> Dict[str, Any]:
    core_conn = get_connection()
    sq_conn = get_sidequest_connection()
    try:
        return suggest_backlog_organization(
            core_conn,
            sq_conn,
            scope=payload.scope,
            limit=payload.limit,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        sq_conn.close()
        core_conn.close()


# ---------------------------------------------------------------------------
# Video Zone & Contextual Game Videos
# ---------------------------------------------------------------------------


@router.get("/videos/feed")
def fetch_sidequest_video_feed(
    tab: str = Query(default="all"),
    my_games_only: bool = Query(default=False),
    trailer_scope: str = Query(default="mixed"),
    channel_id: str = Query(default=""),
    force: bool = Query(default=False),
) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return get_video_zone_feed(
            conn,
            tab=tab,
            my_games_only=my_games_only,
            trailer_scope=trailer_scope,
            channel_id=channel_id,
            force=force,
        )
    finally:
        conn.close()


@router.get("/videos/game")
def fetch_sidequest_game_videos(
    steam_appid: Optional[int] = Query(default=None),
    title: str = Query(default=""),
    library_id: Optional[int] = Query(default=None),
    force: bool = Query(default=False),
) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return get_game_videos(
            conn,
            steam_appid=steam_appid,
            title=title,
            library_id=library_id,
            force=force,
        )
    finally:
        conn.close()


@router.get("/videos/channels")
def list_sidequest_video_channels() -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return {"channels": list_video_channels(conn)}
    finally:
        conn.close()


@router.post("/videos/channels")
def create_sidequest_video_channel(payload: SidequestVideoChannelCreate) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return add_video_channel(conn, payload.query, category=payload.category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.patch("/videos/channels/{channel_id}")
def patch_sidequest_video_channel(
    channel_id: str,
    payload: SidequestVideoChannelUpdate,
) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return update_video_channel(
            conn,
            channel_id,
            enabled=payload.enabled,
            category=payload.category,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/videos/channels/{channel_id}")
def remove_sidequest_video_channel(channel_id: str) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        deleted = delete_video_channel(conn, channel_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Channel not found.")
        return {"deleted": True, "channel_id": channel_id}
    finally:
        conn.close()


@router.get("/videos/watch-later")
def list_sidequest_watch_later() -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return {"items": list_watch_later(conn)}
    finally:
        conn.close()


@router.post("/videos/watch-later")
def create_sidequest_watch_later(payload: SidequestWatchLaterCreate) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return add_watch_later(conn, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/videos/watch-later/{video_key:path}")
def delete_sidequest_watch_later(video_key: str) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        removed = remove_watch_later(conn, video_key)
        return {"deleted": removed, "video_key": video_key}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Quest-to-YouTube Walkthrough Guides (Per-Game Toggle + 7-Day Cache)
# ---------------------------------------------------------------------------


@router.get("/games/{game_id}/quest-videos/settings")
def read_sidequest_quest_videos_settings(game_id: str) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return {"game_id": game_id, "enabled": get_quest_videos_enabled(conn, game_id)}
    finally:
        conn.close()


@router.put("/games/{game_id}/quest-videos/settings")
def save_sidequest_quest_videos_settings(
    game_id: str,
    payload: SidequestQuestVideosToggleRequest,
) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        enabled = set_quest_videos_enabled(conn, game_id, payload.enabled)
        return {"game_id": game_id, "enabled": enabled}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.get("/games/{game_id}/quests/{quest_id}/videos")
def fetch_sidequest_quest_walkthrough_videos(
    game_id: str,
    quest_id: str,
    force: bool = Query(default=False),
) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return find_quest_walkthrough_videos(conn, game_id, quest_id, force=force)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Game Mechanics Matrix & Taste Lab
# ---------------------------------------------------------------------------


@router.get("/taste/profile")
def read_sidequest_taste_profile() -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return compute_taste_profile(conn)
    finally:
        conn.close()


@router.post("/taste/hydrate")
def run_sidequest_taste_hydrate(payload: SidequestTasteHydrateRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return hydrate_library_mechanics(
            conn,
            include_igdb=payload.include_igdb,
            include_steamspy=payload.include_steamspy,
            steamspy_limit=payload.steamspy_limit,
            force=payload.force,
        )
    finally:
        conn.close()


@router.post("/taste/discover")
def run_sidequest_taste_discover(payload: SidequestTasteDiscoverRequest) -> Dict[str, Any]:
    conn = get_sidequest_connection()
    try:
        return discover_by_mechanics(
            conn,
            want_mechanics=payload.want_mechanics,
            exclude_mechanics=payload.exclude_mechanics,
            scope=payload.scope,
            unplayed_only=payload.unplayed_only,
            installed_only=payload.installed_only,
            max_ttb_hr=payload.max_ttb_hr,
            min_rating=payload.min_rating,
            use_dna_boost=payload.use_dna_boost,
            limit=payload.limit,
        )
    finally:
        conn.close()


# ── Cross-Store Import & Gaming Wrapped ─────────────────────────────────────

from pydantic import BaseModel


class ExternalLibraryImportRequest(BaseModel):
    platform: str = "other"
    format: str = "auto"
    content: str = ""
    items: Optional[List[Dict[str, Any]]] = None


@router.post("/library/import-external")
def import_external_library_endpoint(payload: ExternalLibraryImportRequest) -> Dict[str, Any]:
    from .library_extras import import_external_library

    conn = get_sidequest_connection()
    try:
        return import_external_library(
            conn,
            platform=payload.platform,
            fmt=payload.format,
            content=payload.content,
            items=payload.items,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/library/wrapped")
def read_sidequest_wrapped_endpoint() -> Dict[str, Any]:
    from .library_extras import compute_sidequest_wrapped

    conn = get_sidequest_connection()
    try:
        return compute_sidequest_wrapped(conn)
    finally:
        conn.close()
