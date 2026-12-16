from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .curated_lists import (
    delete_curated_list,
    import_curated_list_from_image,
    import_curated_list_from_text_or_url,
    list_curated_lists,
    update_curated_item,
    update_curated_list,
)
from .database import get_connection

router = APIRouter(prefix="/api/curated-lists", tags=["curated-lists"])


class CuratedListImportTextRequest(BaseModel):
    title: str = ""
    source_name: str = ""
    source_url: str = ""
    raw_text: str = ""
    category_label: str = ""
    score_label: str = ""


class CuratedListPatchRequest(BaseModel):
    enabled_for_advice: Optional[bool] = None
    title: Optional[str] = None


class CuratedItemPatchRequest(BaseModel):
    user_status: Optional[str] = None  # "" | "done" | "queued" | "skip"
    user_rating: Optional[int] = Field(default=None, ge=0, le=5)


@router.get("/{app_id}")
def get_app_curated_lists(app_id: str):
    conn = get_connection()
    try:
        lists = list_curated_lists(conn, app_id)
        return {"app_id": app_id.lower(), "lists": lists}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/{app_id}/import-text")
def post_import_curated_text(app_id: str, payload: CuratedListImportTextRequest):
    conn = get_connection()
    try:
        created = import_curated_list_from_text_or_url(
            conn,
            app_id,
            title=payload.title,
            source_name=payload.source_name,
            source_url=payload.source_url,
            raw_text=payload.raw_text,
            category_label=payload.category_label,
            score_label=payload.score_label,
        )
        return created
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/{app_id}/import-image")
async def post_import_curated_image(
    app_id: str,
    file: UploadFile = File(...),
    title: str = Form(""),
    source_name: str = Form(""),
    source_url: str = Form(""),
):
    raw_bytes = await file.read()
    mime = (file.content_type or "image/png").strip() or "image/png"
    conn = get_connection()
    try:
        created = import_curated_list_from_image(
            conn,
            app_id,
            image_bytes=raw_bytes,
            mime_type=mime,
            title=title,
            source_name=source_name,
            source_url=source_url,
        )
        return created
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.patch("/{app_id}/lists/{list_id}")
def patch_curated_list(app_id: str, list_id: int, payload: CuratedListPatchRequest):
    conn = get_connection()
    try:
        return update_curated_list(
            conn,
            app_id,
            list_id,
            enabled_for_advice=payload.enabled_for_advice,
            title=payload.title,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/{app_id}/lists/{list_id}")
def remove_curated_list(app_id: str, list_id: int):
    conn = get_connection()
    try:
        delete_curated_list(conn, app_id, list_id)
        return {"deleted": True, "id": list_id}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.patch("/{app_id}/items/{item_id}")
def patch_curated_item(app_id: str, item_id: int, payload: CuratedItemPatchRequest):
    conn = get_connection()
    try:
        return update_curated_item(
            conn,
            app_id,
            item_id,
            user_status=payload.user_status,
            user_rating=payload.user_rating,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()
