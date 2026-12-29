from typing import List

from fastapi import APIRouter, HTTPException, Query

from ..db import get_alpha_connection as get_connection
from ..models import (
    PtBuilderContextResponse,
    PtBuilderOutput,
    PtCalibrationAuditItem,
    PtCustomSummaryItem,
    PtPreviewRequest,
    PtPublishRequest,
)
from ..pt_builder import (
    get_pt_calibration_audit,
    list_custom_pts,
    load_pt_builder_context,
    preview_pt_for_symbol,
    publish_custom_pt,
    reset_custom_pt,
)

router = APIRouter(prefix="/api/stocks/pt-builder", tags=["pt-builder"])


@router.get("/custom", response_model=List[PtCustomSummaryItem])
def read_custom_pts():
    conn = get_connection()
    try:
        return list_custom_pts(conn)
    finally:
        conn.close()


@router.get("/audit", response_model=List[PtCalibrationAuditItem])
def read_pt_calibration_audit(limit: int = Query(default=15, ge=1, le=50)):
    conn = get_connection()
    try:
        return get_pt_calibration_audit(conn, limit=limit)
    finally:
        conn.close()


@router.get("/{symbol}", response_model=PtBuilderContextResponse)
def read_pt_builder_context(
    symbol: str,
    live_refresh: bool = Query(default=False),
):
    conn = get_connection()
    try:
        return load_pt_builder_context(conn, symbol, live_refresh=live_refresh)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/preview", response_model=PtBuilderOutput)
def preview_pt(payload: PtPreviewRequest):
    conn = get_connection()
    try:
        return preview_pt_for_symbol(conn, payload.symbol, payload.inputs)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/{symbol}/publish", response_model=PtBuilderContextResponse)
def publish_pt(symbol: str, payload: PtPublishRequest):
    conn = get_connection()
    try:
        return publish_custom_pt(conn, symbol, payload.inputs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/{symbol}", response_model=PtBuilderContextResponse)
def delete_custom_pt(symbol: str):
    conn = get_connection()
    try:
        return reset_custom_pt(conn, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/{symbol}/synthesize-evidence")
def post_synthesize_evidence(
    symbol: str,
    force_refresh: bool = Query(default=False),
):
    from ..pt_builder_ai import synthesize_valuation_evidence

    conn = get_connection()
    try:
        return synthesize_valuation_evidence(conn, symbol, force_refresh=force_refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/{symbol}/synthesize-evidence")
def delete_synthesize_evidence(symbol: str):
    from ..pt_builder_ai import clear_valuation_synthesis

    conn = get_connection()
    try:
        return clear_valuation_synthesis(conn, symbol)
    finally:
        conn.close()


@router.post("/{symbol}/draft-sotp")
def post_draft_sotp(symbol: str):
    from ..pt_builder_ai import draft_sotp_segments

    conn = get_connection()
    try:
        return draft_sotp_segments(conn, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()
