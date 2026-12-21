from typing import Dict, List

from fastapi import APIRouter, HTTPException

from ..db import get_alpha_connection as get_connection
from ..endgame import (
    compare_scenarios,
    delete_scenario,
    generate_endgame_review,
    get_cached_endgame_review,
    get_or_create_plan,
    list_scenarios,
    run_endgame_projection,
    save_plan,
    save_scenario,
)
from ..endgame_models import (
    EndgameAiReviewRequest,
    EndgameAiReviewResponse,
    EndgamePlan,
    EndgamePlanSaveResponse,
    EndgameProjectionResponse,
    EndgameScenarioCompareRequest,
    EndgameScenarioCompareResponse,
    EndgameScenarioCreate,
    EndgameScenarioItem,
    EndgameWorkspaceResponse,
)

router = APIRouter(prefix="/api/endgame", tags=["endgame"])


@router.get("", response_model=EndgameWorkspaceResponse)
def read_endgame_workspace():
    conn = get_connection()
    try:
        plan = get_or_create_plan(conn)
        projection = run_endgame_projection(conn, plan)
        scenarios = list_scenarios(conn)
        cached_review = get_cached_endgame_review(conn, plan=plan)
        return EndgameWorkspaceResponse(
            plan=plan,
            projection=projection,
            scenarios=scenarios,
            cached_review=cached_review,
        )
    finally:
        conn.close()


@router.put("/plan", response_model=EndgamePlanSaveResponse)
def update_endgame_plan(payload: EndgamePlan):
    conn = get_connection()
    try:
        saved = save_plan(conn, payload)
        projection = run_endgame_projection(conn, saved)
        return EndgamePlanSaveResponse(plan=saved, projection=projection)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/simulate", response_model=EndgameProjectionResponse)
def simulate_endgame_plan(payload: EndgamePlan):
    conn = get_connection()
    try:
        return run_endgame_projection(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/scenarios", response_model=List[EndgameScenarioItem])
def read_endgame_scenarios():
    conn = get_connection()
    try:
        return list_scenarios(conn)
    finally:
        conn.close()


@router.post("/scenarios", response_model=EndgameScenarioItem)
def create_endgame_scenario(payload: EndgameScenarioCreate):
    conn = get_connection()
    try:
        return save_scenario(
            conn,
            name=payload.name,
            description=payload.description,
            plan=payload.plan,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/scenarios/{scenario_id}")
def remove_endgame_scenario(scenario_id: int) -> Dict[str, bool]:
    conn = get_connection()
    try:
        delete_scenario(conn, scenario_id)
        return {"deleted": True}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/scenarios/compare", response_model=EndgameScenarioCompareResponse)
def compare_endgame_scenarios(payload: EndgameScenarioCompareRequest):
    conn = get_connection()
    try:
        return compare_scenarios(
            conn,
            scenario_ids=payload.scenario_ids,
            include_active=payload.include_active,
            active_plan=payload.active_plan,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/ai-review", response_model=EndgameAiReviewResponse)
def trigger_endgame_ai_review(payload: EndgameAiReviewRequest):
    conn = get_connection()
    try:
        return generate_endgame_review(
            conn,
            force_refresh=payload.force_refresh,
            local_only=payload.local_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI advisor error: {exc}")
    finally:
        conn.close()
