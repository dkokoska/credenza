from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ..db import get_alpha_connection as get_connection
from ..academy import (
    build_live_ticker_lab,
    delete_academy_guide,
    generate_academy_guide,
    generate_ticker_walkthrough,
    get_academy_reference_data,
    list_academy_guides,
    update_academy_guide,
)

router = APIRouter(prefix="/api/stocks/academy", tags=["stocks-academy"])


class AcademyGuideGenerateRequest(BaseModel):
    topic: str
    track: Optional[str] = None
    level: Optional[str] = None


class AcademyGuideUpdateRequest(BaseModel):
    favorite: Optional[bool] = None
    title: Optional[str] = None
    summary: Optional[str] = None


@router.get("/guides")
def list_guides_endpoint(
    track: Optional[str] = Query(default=None),
    level: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    metric_key: Optional[str] = Query(default=None),
    favorite_only: bool = Query(default=False),
):
    conn = get_connection()
    try:
        return list_academy_guides(
            conn,
            track=track,
            level=level,
            q=q,
            metric_key=metric_key,
            favorite_only=bool(favorite_only),
        )
    finally:
        conn.close()


@router.post("/guides/generate")
def generate_guide_endpoint(payload: AcademyGuideGenerateRequest):
    conn = get_connection()
    try:
        return generate_academy_guide(
            conn,
            topic=payload.topic,
            track=payload.track,
            level=payload.level,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Guide generation failed: {exc}")
    finally:
        conn.close()


@router.put("/guides/{guide_id}")
def update_guide_endpoint(guide_id: int, payload: AcademyGuideUpdateRequest):
    conn = get_connection()
    try:
        return update_academy_guide(
            conn,
            guide_id,
            favorite=payload.favorite,
            title=payload.title,
            summary=payload.summary,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/guides/{guide_id}")
def delete_guide_endpoint(guide_id: int):
    conn = get_connection()
    try:
        ok = delete_academy_guide(conn, guide_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Guide not found.")
        return {"deleted": int(guide_id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/reference")
def get_reference_endpoint():
    return get_academy_reference_data()


@router.get("/ticker-lab/{symbol}")
def get_ticker_lab_endpoint(symbol: str):
    conn = get_connection()
    try:
        return build_live_ticker_lab(conn, symbol)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/ticker-lab/{symbol}/walkthrough")
def generate_walkthrough_endpoint(symbol: str, force: bool = Query(default=False)):
    conn = get_connection()
    try:
        return generate_ticker_walkthrough(conn, symbol, force=bool(force))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Walkthrough generation failed: {exc}")
    finally:
        conn.close()
