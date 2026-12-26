from __future__ import annotations

from datetime import datetime, timedelta
import re
import tempfile
from typing import Any, Dict, List, Optional
import uuid
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from ...core.database import get_connection, get_core_settings
from ...core.metis_telegram import send_telegram_push
from .ai_chef import (
    ask_chef_in_kitchen,
    autofill_meal_plan,
    estimate_recipe_nutrition,
    generate_full_recipe,
    generate_recipe_dish_photo,
    match_and_suggest_tonight,
    polish_recipe_with_ai,
    remix_recipe,
)
from .barcode import extract_barcode_from_photo, lookup_barcode_product
from .pantry_nutrition import backfill_pantry_nutrition, lookup_pantry_nutrition
from .dataset_import import (
    import_dataset_source,
    preview_dataset_source,
    preview_uploaded_dataset,
)
from . import db as chef_db
from .db import (
    add_cook_log,
    add_or_merge_grocery_item,
    add_or_merge_pantry_item,
    add_recipe_to_collection,
    add_recipe_to_grocery_list,
    clear_checked_groceries,
    create_collection,
    create_meal_plan_entry,
    create_recipe,
    deduct_recipe_from_pantry,
    delete_collection,
    delete_cook_log,
    delete_grocery_item,
    delete_meal_plan_entry,
    delete_pantry_item,
    delete_recipe,
    format_grocery_list_for_telegram,
    format_hopper_for_telegram,
    get_chef_connection,
    get_chef_settings,
    get_dinner_hopper,
    get_recipe,
    get_recipe_collection_ids,
    list_collections,
    list_grocery_items,
    list_meal_plan,
    list_pantry_items,
    list_recipes,
    mark_hopper_entry_cooked,
    move_checked_groceries_to_pantry,
    normalize_all_pantry_items,
    prune_orphan_chef_media,
    readd_hopper_entry,
    remove_recipe_from_collection,
    sync_hopper_to_grocery_list,
    sync_meal_plan_to_grocery_list,
    toggle_favorite,
    update_chef_settings,
    update_grocery_item,
    update_meal_plan_entry,
    update_pantry_item,
    update_recipe,
    upsert_cached_barcode,
)
from .ingest import (
    _image_bytes_to_jpeg,
    extract_ingredients_from_photo,
    extract_recipe_from_photo,
    import_recipe_from_youtube,
    scrape_recipe_from_url,
)
from .models import (
    AddRecipeGroceriesRequest,
    AiGenerateRecipeRequest,
    AskChefRequest,
    AutofillMealPlanRequest,
    BarcodeLookupResponse,
    BarcodeStockRequest,
    ChefChannelCreate,
    ChefGuideCreate,
    ChefGuideGenerateRequest,
    ChefGuideUpdate,
    ChefOverviewResponse,
    ChefSettingsResponse,
    ChefSettingsUpdate,
    ChefVideoExtractRequest,
    ChefVideoSaveRequest,
    CollectionCreate,
    CookDeductRequest,
    CookLogCreate,
    CookLogItem,
    DatasetImportRequest,
    DatasetPreviewRequest,
    GroceryItem,
    GroceryItemCreate,
    GroceryItemUpdate,
    HopperCookedRequest,
    HopperResponse,
    HopperToGroceriesRequest,
    ImportUrlRequest,
    ImportYouTubeRequest,
    LibraryEnrichRequest,
    MealPlanEntryCreate,
    MealPlanEntryItem,
    MealPlanEntryUpdate,
    MealPlanToGroceriesRequest,
    NutritionInfo,
    PantryItem,
    PantryItemCreate,
    PantryItemUpdate,
    PhotoBatchStartRequest,
    RecipeCreate,
    RecipeItem,
    RecipeUpdate,
    RemixRecipeRequest,
    RouletteRequest,
    TonightMatchRequest,
    ZeroWastePlanRequest,
)
from .nutrition_engine import run_vault_enrichment
from .photo_painter import (
    get_photo_batch_status,
    start_background_photo_batch,
    stop_background_photo_batch,
)
from .school import (
    add_chef_channel,
    create_guide,
    delete_chef_channel,
    delete_guide,
    delete_saved_video,
    extract_and_save_recipe_from_video,
    generate_guide_with_ai,
    get_chef_video_feed,
    get_guide,
    get_kitchen_reference,
    list_guides,
    save_video_bookmark,
    update_guide,
    validate_youtube_video_url,
)
from .pantry_matching import evaluate_recipe_pantry
from .search_engine import (
    build_zero_waste_week_plan,
    find_similar_recipes,
    get_discovery_shelves,
    get_library_stats,
    search_recipes_indexed,
    search_recipes_pantry_ready,
    spin_recipe_roulette,
)

router = APIRouter(prefix="/api/chef", tags=["chef"])

_SAFE_MEDIA_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _today_et_date() -> datetime:
    try:
        return datetime.now(ZoneInfo("America/New_York"))
    except Exception:
        return datetime.utcnow()


@router.get("/overview", response_model=ChefOverviewResponse)
def get_overview():
    conn = get_chef_connection()
    try:
        now_et = _today_et_date().date()
        today_str = now_et.isoformat()
        week_end = (now_et + timedelta(days=6)).isoformat()

        rec_cnt = conn.execute("SELECT COUNT(*) AS c FROM chef_recipes").fetchone()["c"]
        fav_cnt = conn.execute("SELECT COUNT(*) AS c FROM chef_recipes WHERE favorite = 1").fetchone()["c"]
        active_hopper = list_meal_plan(conn, status="active")
        plan_week = list_meal_plan(conn, start_date=today_str, end_date=week_end, status="active")
        tonight = [m for m in plan_week if m["plan_date"] == today_str]
        hopper_count = sum(
            1 for m in active_hopper if not m["plan_date"] or (today_str <= m["plan_date"] <= week_end)
        )
        unchecked_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM chef_grocery_items WHERE checked = 0"
        ).fetchone()["c"]
        pantry_items = list_pantry_items(conn)
        expiring_cnt = sum(
            1
            for it in pantry_items
            if it["expiry_status"] in ("soon", "expired")
        )
        settings = get_chef_settings(conn)
        recent = list_recipes(conn, limit=6)
        return {
            "recipe_count": int(rec_cnt),
            "favorite_count": int(fav_cnt),
            "planned_this_week_count": hopper_count,
            "unchecked_grocery_count": int(unchecked_cnt),
            "pantry_count": len(pantry_items),
            "expiring_soon_count": int(expiring_cnt),
            "settings": settings,
            "tonight_meals": tonight,
            "recent_recipes": recent,
        }
    finally:
        conn.close()


@router.get("/settings", response_model=ChefSettingsResponse)
def read_chef_settings():
    conn = get_chef_connection()
    try:
        return get_chef_settings(conn)
    finally:
        conn.close()


@router.put("/settings", response_model=ChefSettingsResponse)
def save_chef_settings(payload: ChefSettingsUpdate):
    conn = get_chef_connection()
    try:
        return update_chef_settings(
            conn,
            default_servings=payload.default_servings,
            dietary_notes=payload.dietary_notes,
            equipment=payload.equipment,
            pantry_staples=payload.pantry_staples,
            quick_add_ingredients=payload.quick_add_ingredients,
            kaggle_username=payload.kaggle_username,
            kaggle_key=payload.kaggle_key,
        )
    finally:
        conn.close()


@router.get("/library/stats")
def read_library_stats():
    conn = get_chef_connection()
    try:
        return get_library_stats(conn)
    finally:
        conn.close()


@router.post("/library/enrich")
def enrich_library_endpoint(payload: LibraryEnrichRequest):
    conn = get_chef_connection()
    try:
        return run_vault_enrichment(
            conn,
            compute_nutrition=payload.compute_nutrition,
            normalize_taxonomy=payload.normalize_taxonomy,
            deduplicate=payload.deduplicate,
            rebuild_index=payload.rebuild_index,
        )
    finally:
        conn.close()


@router.get("/discover")
def read_discovery_shelves():
    conn = get_chef_connection()
    try:
        return get_discovery_shelves(conn)
    finally:
        conn.close()


@router.post("/discover/roulette")
def roulette_endpoint(payload: RouletteRequest):
    conn = get_chef_connection()
    try:
        return spin_recipe_roulette(
            conn,
            category=payload.category,
            cuisine=payload.cuisine,
            max_minutes=payload.max_minutes,
            max_calories=payload.max_calories,
            quality_tier=payload.quality_tier,
            count=payload.count,
        )
    finally:
        conn.close()


@router.get("/collections")
def read_collections():
    conn = get_chef_connection()
    try:
        return list_collections(conn)
    finally:
        conn.close()


@router.post("/collections")
def create_collection_endpoint(payload: CollectionCreate):
    conn = get_chef_connection()
    try:
        return create_collection(
            conn,
            name=payload.name,
            description=payload.description,
            color=payload.color,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/collections/{collection_id}")
def delete_collection_endpoint(collection_id: int):
    conn = get_chef_connection()
    try:
        if not delete_collection(conn, collection_id):
            raise HTTPException(status_code=404, detail=f"Collection #{collection_id} not found")
        return {"deleted": collection_id}
    finally:
        conn.close()


@router.post("/collections/{collection_id}/recipes/{recipe_id}")
def add_recipe_collection_endpoint(collection_id: int, recipe_id: int):
    conn = get_chef_connection()
    try:
        ids = add_recipe_to_collection(conn, collection_id, recipe_id)
        return {"collection_ids": ids}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/collections/{collection_id}/recipes/{recipe_id}")
def remove_recipe_collection_endpoint(collection_id: int, recipe_id: int):
    conn = get_chef_connection()
    try:
        ids = remove_recipe_from_collection(conn, collection_id, recipe_id)
        return {"collection_ids": ids}
    finally:
        conn.close()


@router.get("/recipes", response_model=List[RecipeItem])
def read_recipes(
    q: str = Query(default=""),
    category: str = Query(default=""),
    cuisine: str = Query(default=""),
    source_domain: str = Query(default=""),
    quality_tier: str = Query(default="all"),
    scope: str = Query(default="all"),
    collection_id: Optional[int] = Query(default=None, ge=1),
    favorite_only: bool = Query(default=False),
    max_minutes: Optional[int] = Query(default=None, ge=1),
    max_calories: Optional[int] = Query(default=None, ge=1),
    min_protein: Optional[int] = Query(default=None, ge=0),
    pantry_ready: bool = Query(default=False),
    max_missing: Optional[int] = Query(default=None, ge=0, le=20),
    tag: str = Query(default=""),
    limit: int = Query(default=500, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
):
    conn = get_chef_connection()
    try:
        if pantry_ready:
            return search_recipes_pantry_ready(
                conn,
                q=q,
                scope=scope,
                category=category,
                cuisine=cuisine,
                favorite_only=favorite_only,
                max_minutes=max_minutes,
                max_calories=max_calories,
                min_protein=min_protein,
                max_missing=max_missing if max_missing is not None else 2,
                limit=min(limit, 60),
            )
        return search_recipes_indexed(
            conn,
            q=q,
            scope=scope,
            collection_id=collection_id,
            category=category,
            cuisine=cuisine,
            source_domain=source_domain,
            quality_tier=quality_tier,
            favorite_only=favorite_only,
            max_minutes=max_minutes,
            max_calories=max_calories,
            min_protein=min_protein,
            tag=tag,
            limit=limit,
            offset=offset,
        )
    finally:
        conn.close()


@router.post("/recipes", response_model=RecipeItem)
def create_recipe_endpoint(payload: RecipeCreate):
    conn = get_chef_connection()
    try:
        data = payload.model_dump()
        data["video_url"] = validate_youtube_video_url(data.get("video_url") or "")
        return create_recipe(conn, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/recipes/{recipe_id}", response_model=RecipeItem)
def read_recipe_detail(recipe_id: int):
    conn = get_chef_connection()
    try:
        rec = get_recipe(conn, recipe_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Recipe #{recipe_id} not found")
        return rec
    finally:
        conn.close()


@router.get("/recipes/{recipe_id}/pantry-check")
def read_recipe_pantry_check(
    recipe_id: int,
    include_staples: bool = Query(default=True),
):
    conn = get_chef_connection()
    try:
        rec = get_recipe(conn, recipe_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Recipe #{recipe_id} not found")
        return evaluate_recipe_pantry(conn, rec, include_pantry=True, include_staples=include_staples)
    finally:
        conn.close()


@router.get("/recipes/{recipe_id}/similar")
def read_similar_recipes(
    recipe_id: int,
    limit: int = Query(default=8, ge=1, le=24),
    include_staples: bool = Query(default=True),
):
    conn = get_chef_connection()
    try:
        res = find_similar_recipes(
            conn,
            recipe_id,
            limit=limit,
            use_pantry=True,
            include_staples=include_staples,
        )
        if res is None:
            raise HTTPException(status_code=404, detail=f"Recipe #{recipe_id} not found")
        return res
    finally:
        conn.close()


@router.put("/recipes/{recipe_id}", response_model=RecipeItem)
def update_recipe_endpoint(recipe_id: int, payload: RecipeUpdate):
    conn = get_chef_connection()
    try:
        updates = payload.model_dump(exclude_unset=True)
        if "video_url" in updates:
            updates["video_url"] = validate_youtube_video_url(updates.get("video_url") or "")
        updated = update_recipe(conn, recipe_id, updates)
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Recipe #{recipe_id} not found")
        return updated
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/recipes/{recipe_id}")
def delete_recipe_endpoint(recipe_id: int):
    conn = get_chef_connection()
    try:
        if not delete_recipe(conn, recipe_id):
            raise HTTPException(status_code=404, detail=f"Recipe #{recipe_id} not found")
        return {"deleted": recipe_id}
    finally:
        conn.close()


@router.post("/recipes/{recipe_id}/favorite", response_model=RecipeItem)
def toggle_favorite_endpoint(recipe_id: int):
    conn = get_chef_connection()
    try:
        rec = toggle_favorite(conn, recipe_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Recipe #{recipe_id} not found")
        return rec
    finally:
        conn.close()


@router.post("/recipes/{recipe_id}/photo", response_model=RecipeItem)
async def upload_recipe_photo(recipe_id: int, file: UploadFile = File(...)):
    raw = await file.read()
    try:
        jpeg_bytes = _image_bytes_to_jpeg(raw, max_dim=1400)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    conn = get_chef_connection()
    try:
        if get_recipe(conn, recipe_id) is None:
            raise HTTPException(status_code=404, detail=f"Recipe #{recipe_id} not found")
        chef_db.CHEF_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        fname = f"recipe_{recipe_id}_{uuid.uuid4().hex[:10]}.jpg"
        out_path = chef_db.CHEF_MEDIA_DIR / fname
        out_path.write_bytes(jpeg_bytes)
        updated = update_recipe(conn, recipe_id, {"image_url": f"/api/chef/media/{fname}"})
        return updated  # type: ignore[return-value]
    finally:
        conn.close()


@router.post("/recipes/{recipe_id}/generate-photo", response_model=RecipeItem)
def generate_recipe_photo_endpoint(
    recipe_id: int,
    provider: str = Query(default="auto"),
):
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return generate_recipe_dish_photo(
            chef_conn, core_conn, recipe_id=recipe_id, provider=provider
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.get("/photos/status")
def read_photo_batch_status():
    conn = get_chef_connection()
    core_conn = get_connection()
    try:
        core_cfg = get_core_settings(core_conn)
        return get_photo_batch_status(
            conn,
            scheduled_batch_size=int(core_cfg.get("chef_flux_batch_size") or 24),
            default_gpu_batch_size=int(core_cfg.get("chef_flux_gpu_batch_size") or 2),
        )
    finally:
        core_conn.close()
        conn.close()


@router.post("/photos/batch/start")
def start_photo_batch_endpoint(payload: PhotoBatchStartRequest = PhotoBatchStartRequest()):
    core_conn = get_connection()
    try:
        core_cfg = get_core_settings(core_conn)
        gpu_bs = (
            payload.gpu_batch_size
            if payload.gpu_batch_size is not None
            else int(core_cfg.get("chef_flux_gpu_batch_size") or 2)
        )
    finally:
        core_conn.close()
    try:
        return start_background_photo_batch(
            limit=payload.limit,
            tier=payload.tier,
            gpu_batch_size=gpu_bs,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/photos/batch/stop")
def stop_photo_batch_endpoint():
    return stop_background_photo_batch()


@router.get("/media/{filename}")
def serve_chef_media(filename: str):
    clean = (filename or "").strip()
    if not clean or not _SAFE_MEDIA_RE.match(clean):
        raise HTTPException(status_code=400, detail="Invalid filename")
    media_root = chef_db.CHEF_MEDIA_DIR.resolve()
    target = (media_root / clean).resolve()
    if not target.is_relative_to(media_root) or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")
    low = clean.lower()
    if low.endswith(".webp"):
        media_type = "image/webp"
    elif low.endswith(".png"):
        media_type = "image/png"
    else:
        media_type = "image/jpeg"
    return FileResponse(target, media_type=media_type)


@router.post("/media/prune")
def prune_orphan_media_endpoint(dry_run: bool = Query(default=False)):
    conn = get_chef_connection()
    try:
        return prune_orphan_chef_media(conn, dry_run=dry_run)
    finally:
        conn.close()


@router.post("/recipes/{recipe_id}/logs", response_model=CookLogItem)
def create_cook_log_endpoint(recipe_id: int, payload: CookLogCreate):
    conn = get_chef_connection()
    try:
        item = add_cook_log(
            conn,
            recipe_id,
            rating=payload.rating,
            notes=payload.notes,
            tweaks=payload.tweaks,
            photo_url=payload.photo_url,
        )
        if item is None:
            raise HTTPException(status_code=404, detail=f"Recipe #{recipe_id} not found")
        return item
    finally:
        conn.close()


@router.post("/recipes/{recipe_id}/cook-deduct")
def cook_deduct_pantry_endpoint(
    recipe_id: int,
    payload: CookDeductRequest = CookDeductRequest(),
):
    conn = get_chef_connection()
    try:
        return deduct_recipe_from_pantry(
            conn,
            recipe_id,
            servings=payload.servings,
            log_cook=payload.log_cook,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/recipes/{recipe_id}/logs/{log_id}")
def delete_cook_log_endpoint(recipe_id: int, log_id: int):
    conn = get_chef_connection()
    try:
        if not delete_cook_log(conn, recipe_id, log_id):
            raise HTTPException(status_code=404, detail="Cook log not found")
        return {"deleted": log_id}
    finally:
        conn.close()


@router.post("/recipes/{recipe_id}/estimate-nutrition", response_model=RecipeItem)
def estimate_nutrition_endpoint(recipe_id: int):
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        rec = get_recipe(chef_conn, recipe_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Recipe #{recipe_id} not found")
        est = estimate_recipe_nutrition(
            core_conn,
            title=rec["title"],
            servings=rec["servings"],
            ingredients=rec["ingredients"],
        )
        updated = update_recipe(
            chef_conn,
            recipe_id,
            {
                "calories": est.get("calories"),
                "protein_g": est.get("protein_g"),
                "carbs_g": est.get("carbs_g"),
                "fat_g": est.get("fat_g"),
            },
        )
        return updated  # type: ignore[return-value]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.get("/recipes/{recipe_id}/collections")
def read_recipe_collections_endpoint(recipe_id: int):
    conn = get_chef_connection()
    try:
        return {"collection_ids": get_recipe_collection_ids(conn, recipe_id)}
    finally:
        conn.close()


@router.post("/recipes/{recipe_id}/polish")
def polish_recipe_endpoint(recipe_id: int):
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return polish_recipe_with_ai(chef_conn, core_conn, recipe_id=recipe_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.post("/recipes/{recipe_id}/remix")
def remix_recipe_endpoint(recipe_id: int, payload: RemixRecipeRequest):
    if not payload.instruction.strip():
        raise HTTPException(status_code=400, detail="Remix instruction is required")
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return remix_recipe(chef_conn, core_conn, recipe_id=recipe_id, instruction=payload.instruction)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.post("/recipes/{recipe_id}/ask")
def ask_chef_endpoint(recipe_id: int, payload: AskChefRequest):
    if not payload.question.strip():
        raise HTTPException(status_code=400, detail="Question is required")
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        rid = recipe_id if recipe_id > 0 else None
        return ask_chef_in_kitchen(
            chef_conn,
            core_conn,
            recipe_id=rid,
            question=payload.question,
            current_step=payload.current_step,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.post("/import/url")
def import_url_endpoint(payload: ImportUrlRequest):
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return scrape_recipe_from_url(core_conn, chef_conn, payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.post("/import/youtube")
def import_youtube_endpoint(payload: ImportYouTubeRequest):
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return import_recipe_from_youtube(core_conn, chef_conn, payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.post("/import/photo")
async def import_photo_endpoint(file: UploadFile = File(...)):
    raw = await file.read()
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return extract_recipe_from_photo(core_conn, chef_conn, raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.post("/import/dataset/preview")
def preview_dataset_endpoint(payload: DatasetPreviewRequest):
    conn = get_chef_connection()
    try:
        return preview_dataset_source(
            conn,
            source=payload.source,
            branch=payload.branch,
            query=payload.query,
            tag=payload.tag,
            source_filter=payload.source_filter,
            language=payload.language,
            category=payload.category,
            cuisine=payload.cuisine,
            hide_in_vault=payload.hide_in_vault,
            limit=payload.limit,
            offset=payload.offset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/import/dataset/upload")
async def upload_dataset_endpoint(file: UploadFile = File(...)):
    spooled = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    total = 0
    max_bytes = 500 * 1024 * 1024
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            spooled.close()
            raise HTTPException(status_code=400, detail="Uploaded dataset exceeds 500 MB safety limit.")
        spooled.write(chunk)
    spooled.seek(0)
    conn = get_chef_connection()
    try:
        return preview_uploaded_dataset(
            conn,
            filename=file.filename or "dataset.json",
            raw_bytes=spooled,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        spooled.close()
        conn.close()


@router.post("/import/dataset/import")
def import_dataset_endpoint(payload: DatasetImportRequest):
    conn = get_chef_connection()
    try:
        return import_dataset_source(
            conn,
            source=payload.source,
            branch=payload.branch,
            id_keys=payload.id_keys or None,
            query=payload.query,
            tag=payload.tag,
            source_filter=payload.source_filter,
            language=payload.language,
            category=payload.category,
            cuisine=payload.cuisine,
            limit=payload.limit,
            skip_duplicates=payload.skip_duplicates,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/vision/ingredients")
async def vision_ingredients_endpoint(file: UploadFile = File(...)):
    raw = await file.read()
    core_conn = get_connection()
    try:
        return extract_ingredients_from_photo(core_conn, raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        core_conn.close()


@router.post("/tonight")
def tonight_match_endpoint(payload: TonightMatchRequest):
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return match_and_suggest_tonight(
            chef_conn,
            core_conn,
            ingredients=payload.ingredients,
            mood=payload.mood,
            max_minutes=payload.max_minutes,
            max_calories=payload.max_calories,
            min_protein=payload.min_protein,
            cuisine=payload.cuisine,
            scope=payload.scope,
            favorite_only=payload.favorite_only,
            use_pantry=payload.use_pantry,
            include_staples=payload.include_staples,
            pantry_first=payload.pantry_first,
            max_missing=payload.max_missing,
            prioritize_expiring=payload.prioritize_expiring,
            include_ai=payload.include_ai,
            skip_vault=payload.skip_vault,
            include_curated_lists=payload.include_curated_lists,
            dinners_only=payload.dinners_only,
            shuffle=payload.shuffle,
        )
    finally:
        chef_conn.close()
        core_conn.close()


@router.post("/ai/generate")
def ai_generate_endpoint(payload: AiGenerateRecipeRequest):
    if not payload.prompt.strip():
        raise HTTPException(status_code=400, detail="Recipe prompt is required")
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return generate_full_recipe(
            chef_conn,
            core_conn,
            prompt_text=payload.prompt,
            servings=payload.servings,
            ingredients=payload.ingredients,
            max_minutes=payload.max_minutes,
            max_calories=payload.max_calories,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.get("/meal-plan", response_model=List[MealPlanEntryItem])
def read_meal_plan(
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
):
    conn = get_chef_connection()
    try:
        return list_meal_plan(conn, start_date=start_date, end_date=end_date)
    finally:
        conn.close()


@router.post("/meal-plan", response_model=MealPlanEntryItem)
def create_meal_plan_endpoint(payload: MealPlanEntryCreate):
    conn = get_chef_connection()
    try:
        return create_meal_plan_entry(conn, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/meal-plan/{entry_id}", response_model=MealPlanEntryItem)
def update_meal_plan_endpoint(entry_id: int, payload: MealPlanEntryUpdate):
    conn = get_chef_connection()
    try:
        updated = update_meal_plan_entry(conn, entry_id, payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Meal plan entry #{entry_id} not found")
        return updated
    finally:
        conn.close()


@router.delete("/meal-plan/{entry_id}")
def delete_meal_plan_endpoint(entry_id: int):
    conn = get_chef_connection()
    try:
        if not delete_meal_plan_entry(conn, entry_id):
            raise HTTPException(status_code=404, detail=f"Meal plan entry #{entry_id} not found")
        return {"deleted": entry_id}
    finally:
        conn.close()


@router.post("/meal-plan/zero-waste")
def zero_waste_meal_plan_endpoint(payload: ZeroWastePlanRequest):
    conn = get_chef_connection()
    try:
        return build_zero_waste_week_plan(
            conn,
            start_date=payload.start_date,
            days=payload.days,
            max_minutes=payload.max_minutes,
            max_calories=payload.max_calories,
            preferred_ingredients=payload.preferred_ingredients,
            scope=payload.scope,
        )
    finally:
        conn.close()


@router.post("/meal-plan/autofill")
def autofill_meal_plan_endpoint(payload: AutofillMealPlanRequest):
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return autofill_meal_plan(
            chef_conn,
            core_conn,
            start_date=payload.start_date,
            days=payload.days,
            preferences=payload.preferences,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.post("/meal-plan/to-groceries")
def meal_plan_to_groceries_endpoint(payload: MealPlanToGroceriesRequest):
    conn = get_chef_connection()
    try:
        return sync_meal_plan_to_grocery_list(
            conn,
            start_date=payload.start_date,
            end_date=payload.end_date,
            clear_checked_first=payload.clear_checked_first,
        )
    finally:
        conn.close()


@router.get("/hopper", response_model=HopperResponse)
def read_dinner_hopper():
    conn = get_chef_connection()
    try:
        return get_dinner_hopper(conn)
    finally:
        conn.close()


@router.post("/hopper/{entry_id}/cooked", response_model=MealPlanEntryItem)
def mark_hopper_cooked_endpoint(entry_id: int, payload: HopperCookedRequest = HopperCookedRequest()):
    conn = get_chef_connection()
    try:
        updated = mark_hopper_entry_cooked(conn, entry_id, log_cook=payload.log_cook)
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Hopper entry #{entry_id} not found")
        return updated
    finally:
        conn.close()


@router.post("/hopper/{entry_id}/readd", response_model=MealPlanEntryItem)
def readd_hopper_endpoint(entry_id: int):
    conn = get_chef_connection()
    try:
        created = readd_hopper_entry(conn, entry_id)
        if created is None:
            raise HTTPException(status_code=404, detail=f"Hopper entry #{entry_id} not found")
        return created
    finally:
        conn.close()


@router.post("/hopper/to-groceries")
def hopper_to_groceries_endpoint(payload: HopperToGroceriesRequest = HopperToGroceriesRequest()):
    conn = get_chef_connection()
    try:
        return sync_hopper_to_grocery_list(
            conn,
            entry_ids=payload.entry_ids,
            force_all=payload.force_all,
            clear_checked_first=payload.clear_checked_first,
        )
    finally:
        conn.close()


@router.post("/hopper/send-telegram")
def send_hopper_telegram_endpoint():
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        msg = format_hopper_for_telegram(chef_conn)
        res = send_telegram_push(core_conn, msg)
        if not res.get("ok"):
            raise HTTPException(
                status_code=400,
                detail=str(res.get("error") or "Telegram is not configured or failed to send."),
            )
        return {"ok": True, "message": msg}
    finally:
        chef_conn.close()
        core_conn.close()


@router.get("/groceries", response_model=List[GroceryItem])
def read_groceries():
    conn = get_chef_connection()
    try:
        return list_grocery_items(conn)
    finally:
        conn.close()


@router.post("/groceries", response_model=GroceryItem)
def create_grocery_endpoint(payload: GroceryItemCreate):
    conn = get_chef_connection()
    try:
        return add_or_merge_grocery_item(
            conn,
            item_name=payload.item_name,
            amount=payload.amount,
            unit=payload.unit,
            aisle=payload.aisle,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/groceries/{item_id}", response_model=GroceryItem)
def update_grocery_endpoint(item_id: int, payload: GroceryItemUpdate):
    conn = get_chef_connection()
    try:
        updated = update_grocery_item(conn, item_id, payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Grocery item #{item_id} not found")
        return updated
    finally:
        conn.close()


@router.delete("/groceries/{item_id}")
def delete_grocery_endpoint(item_id: int):
    conn = get_chef_connection()
    try:
        if not delete_grocery_item(conn, item_id):
            raise HTTPException(status_code=404, detail=f"Grocery item #{item_id} not found")
        return {"deleted": item_id}
    finally:
        conn.close()


@router.post("/groceries/from-recipe/{recipe_id}")
def add_recipe_groceries_endpoint(
    recipe_id: int,
    payload: AddRecipeGroceriesRequest = AddRecipeGroceriesRequest(),
):
    conn = get_chef_connection()
    try:
        return add_recipe_to_grocery_list(
            conn,
            recipe_id,
            target_servings=payload.servings,
            missing_only=payload.missing_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/groceries/clear-checked")
def clear_checked_groceries_endpoint():
    conn = get_chef_connection()
    try:
        removed = clear_checked_groceries(conn)
        return {"removed": removed, "items": list_grocery_items(conn)}
    finally:
        conn.close()


@router.post("/groceries/send-telegram")
def send_groceries_telegram_endpoint():
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        msg = format_grocery_list_for_telegram(chef_conn)
        res = send_telegram_push(core_conn, msg)
        if not res.get("ok"):
            raise HTTPException(
                status_code=400,
                detail=str(res.get("error") or "Telegram is not configured or failed to send."),
            )
        return {"ok": True, "message": msg}
    finally:
        chef_conn.close()
        core_conn.close()


# ---------------------------------------------------------------------------
# Kitchen School (YouTube Video Kitchen, Technique Guides, Kitchen Reference)
# ---------------------------------------------------------------------------


@router.get("/school/videos")
def read_school_videos(
    style: str = Query(default="all"),
    channel_id: str = Query(default="all"),
    q: str = Query(default=""),
    saved_only: bool = Query(default=False),
    force_refresh: bool = Query(default=False),
):
    conn = get_chef_connection()
    try:
        return get_chef_video_feed(
            conn,
            style=style,
            channel_id=channel_id,
            q=q,
            saved_only=saved_only,
            force_refresh=force_refresh,
        )
    finally:
        conn.close()


@router.post("/school/channels")
def add_school_channel_endpoint(payload: ChefChannelCreate):
    conn = get_chef_connection()
    try:
        return add_chef_channel(
            conn,
            channel_input=payload.channel_input,
            style=payload.style,
            description=payload.description,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/school/channels/{channel_id}")
def delete_school_channel_endpoint(channel_id: str):
    conn = get_chef_connection()
    try:
        if not delete_chef_channel(conn, channel_id):
            raise HTTPException(status_code=404, detail=f"Channel '{channel_id}' not found")
        return {"deleted": channel_id}
    finally:
        conn.close()


@router.post("/school/videos/save")
def save_school_video_endpoint(payload: ChefVideoSaveRequest):
    conn = get_chef_connection()
    try:
        return save_video_bookmark(
            conn,
            video_url=payload.video_url,
            title=payload.title,
            channel_name=payload.channel_name,
            channel_id=payload.channel_id,
            style=payload.style,
            thumbnail_url=payload.thumbnail_url,
            published_at=payload.published_at,
            notes=payload.notes,
            recipe_id=payload.recipe_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/school/videos/save/{video_id}")
def delete_saved_school_video_endpoint(video_id: str):
    conn = get_chef_connection()
    try:
        if not delete_saved_video(conn, video_id):
            raise HTTPException(status_code=404, detail=f"Saved video '{video_id}' not found")
        return {"deleted": video_id}
    finally:
        conn.close()


@router.post("/school/videos/extract-recipe")
def extract_recipe_from_video_endpoint(payload: ChefVideoExtractRequest):
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return extract_and_save_recipe_from_video(
            core_conn,
            chef_conn,
            video_url=payload.video_url,
            auto_save=payload.auto_save,
            style=payload.style,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.get("/school/guides")
def read_school_guides(
    track: str = Query(default="all"),
    q: str = Query(default=""),
    favorite_only: bool = Query(default=False),
):
    conn = get_chef_connection()
    try:
        return list_guides(conn, track=track, q=q, favorite_only=favorite_only)
    finally:
        conn.close()


@router.get("/school/guides/{guide_id}")
def read_school_guide_detail(guide_id: int):
    conn = get_chef_connection()
    try:
        g = get_guide(conn, guide_id)
        if g is None:
            raise HTTPException(status_code=404, detail=f"Guide #{guide_id} not found")
        return g
    finally:
        conn.close()


@router.post("/school/guides")
def create_school_guide_endpoint(payload: ChefGuideCreate):
    conn = get_chef_connection()
    try:
        return create_guide(conn, payload.model_dump(), is_custom=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/school/guides/generate")
def generate_school_guide_endpoint(payload: ChefGuideGenerateRequest):
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return generate_guide_with_ai(
            core_conn,
            chef_conn,
            topic=payload.topic,
            track=payload.track,
            video_url=payload.video_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.put("/school/guides/{guide_id}")
def update_school_guide_endpoint(guide_id: int, payload: ChefGuideUpdate):
    conn = get_chef_connection()
    try:
        updated = update_guide(conn, guide_id, payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Guide #{guide_id} not found")
        return updated
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/school/guides/{guide_id}")
def delete_school_guide_endpoint(guide_id: int):
    conn = get_chef_connection()
    try:
        if not delete_guide(conn, guide_id):
            raise HTTPException(status_code=404, detail=f"Guide #{guide_id} not found")
        return {"deleted": guide_id}
    finally:
        conn.close()


@router.get("/school/reference")
def read_school_reference():
    return get_kitchen_reference()


# ---------------------------------------------------------------------------
# Fridge & Pantry Inventory
# ---------------------------------------------------------------------------


@router.get("/pantry", response_model=List[PantryItem])
def read_pantry_items(
    location: str = Query(default="all"),
    category: str = Query(default="all"),
    expiring_within_days: Optional[int] = Query(default=None),
):
    conn = get_chef_connection()
    try:
        return list_pantry_items(
            conn,
            location=location,
            category=category,
            expiring_within_days=expiring_within_days,
        )
    finally:
        conn.close()


@router.post("/pantry", response_model=PantryItem)
def create_pantry_item_endpoint(payload: PantryItemCreate):
    conn = get_chef_connection()
    try:
        nut: Dict[str, Any] = {
            "serving_size": payload.serving_size,
            "calories": payload.calories,
            "protein_g": payload.protein_g,
            "carbs_g": payload.carbs_g,
            "fat_g": payload.fat_g,
            "fiber_g": payload.fiber_g,
            "sugar_g": payload.sugar_g,
            "sodium_mg": payload.sodium_mg,
            "nutrition_source": payload.nutrition_source,
        }
        inferred_cat = payload.category
        inferred_bc = payload.barcode
        if payload.auto_nutrition and payload.calories is None:
            found = lookup_pantry_nutrition(
                conn,
                item_name=payload.item_name,
                barcode=payload.barcode or "",
            )
            if not inferred_cat:
                inferred_cat = found.get("category") or None
            if not inferred_bc:
                inferred_bc = str(found.get("barcode") or "")
            if found.get("calories") is not None:
                for k in (
                    "serving_size",
                    "calories",
                    "protein_g",
                    "carbs_g",
                    "fat_g",
                    "fiber_g",
                    "sugar_g",
                    "sodium_mg",
                    "nutrition_source",
                ):
                    nut[k] = found.get(k) if found.get(k) is not None else nut.get(k)
        return add_or_merge_pantry_item(
            conn,
            item_name=payload.item_name,
            amount=payload.amount,
            unit=payload.unit,
            location=payload.location,
            aisle=payload.aisle,
            category=inferred_cat,
            barcode=inferred_bc,
            serving_size=str(nut.get("serving_size") or ""),
            calories=nut.get("calories"),
            protein_g=nut.get("protein_g"),
            carbs_g=nut.get("carbs_g"),
            fat_g=nut.get("fat_g"),
            fiber_g=nut.get("fiber_g"),
            sugar_g=nut.get("sugar_g"),
            sodium_mg=nut.get("sodium_mg"),
            nutrition_source=str(nut.get("nutrition_source") or ""),
            canonical_ingredient=payload.canonical_ingredient,
            is_cooking_ingredient=payload.is_cooking_ingredient,
            expires_on=payload.expires_on,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/pantry/barcode/{barcode}", response_model=BarcodeLookupResponse)
def lookup_pantry_barcode_endpoint(barcode: str):
    conn = get_chef_connection()
    try:
        return lookup_barcode_product(conn, barcode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/pantry/barcode/stock")
def stock_pantry_barcode_endpoint(payload: BarcodeStockRequest):
    conn = get_chef_connection()
    try:
        nut: Dict[str, Any] = {
            "serving_size": payload.serving_size,
            "calories": payload.calories,
            "protein_g": payload.protein_g,
            "carbs_g": payload.carbs_g,
            "fat_g": payload.fat_g,
            "fiber_g": payload.fiber_g,
            "sugar_g": payload.sugar_g,
            "sodium_mg": payload.sodium_mg,
            "nutrition_source": payload.nutrition_source,
        }
        inferred_cat = payload.category
        if payload.calories is None:
            found = lookup_pantry_nutrition(
                conn,
                item_name=payload.item_name,
                barcode=payload.barcode or "",
            )
            if not inferred_cat:
                inferred_cat = found.get("category") or None
            if found.get("calories") is not None:
                for k in (
                    "serving_size",
                    "calories",
                    "protein_g",
                    "carbs_g",
                    "fat_g",
                    "fiber_g",
                    "sugar_g",
                    "sodium_mg",
                    "nutrition_source",
                ):
                    nut[k] = found.get(k) if found.get(k) is not None else nut.get(k)
        cached = False
        if payload.remember_barcode and (payload.barcode or "").strip():
            upsert_cached_barcode(
                conn,
                barcode=payload.barcode,
                item_name=payload.item_name,
                brand=payload.brand,
                amount=payload.amount,
                unit=payload.unit,
                aisle=payload.aisle,
                category=inferred_cat,
                location=payload.location,
                source="manual",
                serving_size=str(nut.get("serving_size") or ""),
                calories=nut.get("calories"),
                protein_g=nut.get("protein_g"),
                carbs_g=nut.get("carbs_g"),
                fat_g=nut.get("fat_g"),
                fiber_g=nut.get("fiber_g"),
                sugar_g=nut.get("sugar_g"),
                sodium_mg=nut.get("sodium_mg"),
                nutrition_source=str(nut.get("nutrition_source") or ""),
            )
            cached = True
        item = add_or_merge_pantry_item(
            conn,
            item_name=payload.item_name,
            amount=payload.amount,
            unit=payload.unit,
            location=payload.location,
            aisle=payload.aisle,
            category=inferred_cat,
            barcode=(payload.barcode or "").strip(),
            serving_size=str(nut.get("serving_size") or ""),
            calories=nut.get("calories"),
            protein_g=nut.get("protein_g"),
            carbs_g=nut.get("carbs_g"),
            fat_g=nut.get("fat_g"),
            fiber_g=nut.get("fiber_g"),
            sugar_g=nut.get("sugar_g"),
            sodium_mg=nut.get("sodium_mg"),
            nutrition_source=str(nut.get("nutrition_source") or ""),
            canonical_ingredient=payload.canonical_ingredient,
            is_cooking_ingredient=payload.is_cooking_ingredient,
            expires_on=payload.expires_on,
            notes=payload.notes,
        )
        return {"pantry_item": item, "cached": cached}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/pantry/normalize")
def normalize_pantry_endpoint(force: bool = Query(default=False)):
    conn = get_chef_connection()
    try:
        return normalize_all_pantry_items(conn, force=force)
    finally:
        conn.close()


@router.post("/pantry/nutrition/backfill")
def backfill_pantry_nutrition_endpoint(force: bool = Query(default=False)):
    conn = get_chef_connection()
    try:
        return backfill_pantry_nutrition(conn, force=force)
    finally:
        conn.close()


@router.post("/pantry/{item_id}/nutrition/refresh", response_model=PantryItem)
def refresh_pantry_nutrition_endpoint(item_id: int):
    conn = get_chef_connection()
    try:
        row = conn.execute("SELECT * FROM chef_pantry_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Pantry item #{item_id} not found")
        found = lookup_pantry_nutrition(
            conn,
            item_name=str(row["item_name"] or ""),
            barcode=str(row["barcode"] or ""),
            force_remote=True,
        )
        patch: Dict[str, Any] = {}
        cur_cat = str(row["category"] or "").strip()
        new_cat = str(found.get("category") or "").strip()
        if (not cur_cat or cur_cat == "Other") and new_cat and new_cat != "Other":
            patch["category"] = new_cat
        if found.get("barcode") and not row["barcode"]:
            patch["barcode"] = str(found["barcode"])
        if found.get("calories") is not None:
            for k in (
                "serving_size",
                "calories",
                "protein_g",
                "carbs_g",
                "fat_g",
                "fiber_g",
                "sugar_g",
                "sodium_mg",
                "nutrition_source",
            ):
                patch[k] = found.get(k)
        updated = update_pantry_item(conn, item_id, patch) if patch else chef_db._row_to_pantry_item(row)
        return updated
    finally:
        conn.close()


@router.post("/pantry/barcode/scan-photo", response_model=BarcodeLookupResponse)
async def scan_barcode_photo_endpoint(file: UploadFile = File(...)):
    raw = await file.read()
    chef_conn = get_chef_connection()
    core_conn = get_connection()
    try:
        return extract_barcode_from_photo(core_conn, chef_conn, raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        chef_conn.close()
        core_conn.close()


@router.put("/pantry/{item_id}", response_model=PantryItem)
def update_pantry_item_endpoint(item_id: int, payload: PantryItemUpdate):
    conn = get_chef_connection()
    try:
        updated = update_pantry_item(conn, item_id, payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Pantry item #{item_id} not found")
        return updated
    finally:
        conn.close()


@router.delete("/pantry/{item_id}")
def delete_pantry_item_endpoint(item_id: int):
    conn = get_chef_connection()
    try:
        if not delete_pantry_item(conn, item_id):
            raise HTTPException(status_code=404, detail=f"Pantry item #{item_id} not found")
        return {"deleted": item_id}
    finally:
        conn.close()


@router.post("/groceries/move-to-pantry")
def move_groceries_to_pantry_endpoint():
    conn = get_chef_connection()
    try:
        return move_checked_groceries_to_pantry(conn)
    finally:
        conn.close()
