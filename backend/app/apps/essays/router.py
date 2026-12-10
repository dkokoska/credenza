from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from ...core.database import get_connection

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
from .service import (
    create_assignment,
    create_rubric,
    delete_assignment,
    delete_rubric,
    delete_submission,
    extract_essay_from_upload,
    extract_rubric_from_upload,
    generate_lesson_plan,
    get_essay_insights,
    get_submission,
    grade_essay,
    list_assignments,
    list_rubrics,
    list_submissions,
    override_submission_scores,
    run_dual_judge_calibration,
    set_assignment_archived,
    update_assignment,
    update_rubric,
    update_submission_meta,
)
from .models import (
    EssayAssignment,
    EssayAssignmentCreate,
    EssayGradeRequest,
    EssayInsightsResponse,
    EssayLessonPlanRequest,
    EssayLessonPlanResponse,
    EssayRubric,
    EssayRubricCreate,
    EssayScoreOverrideRequest,
    EssaySubmissionDetail,
    EssaySubmissionMetaUpdate,
    EssaySubmissionSummary,
)

router = APIRouter(prefix="/api/essays", tags=["essays"])


@router.get("/rubrics", response_model=List[EssayRubric])
def read_rubrics():
    conn = get_connection()
    try:
        return list_rubrics(conn)
    finally:
        conn.close()


@router.post("/rubrics", response_model=EssayRubric)
def add_rubric(payload: EssayRubricCreate):
    conn = get_connection()
    try:
        return create_rubric(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/rubrics/{rubric_id}", response_model=EssayRubric)
def edit_rubric(rubric_id: str, payload: EssayRubricCreate):
    conn = get_connection()
    try:
        return update_rubric(conn, rubric_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.delete("/rubrics/{rubric_id}")
def remove_rubric(rubric_id: str):
    conn = get_connection()
    try:
        return delete_rubric(conn, rubric_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/rubrics/extract")
async def extract_uploaded_rubric(file: UploadFile = File(...)):
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 15 MB limit.")
    filename = file.filename or "rubric.png"

    def _run():
        conn = get_connection()
        try:
            return extract_rubric_from_upload(conn, filename, content)
        finally:
            conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/assignments", response_model=List[EssayAssignment])
def read_assignments():
    conn = get_connection()
    try:
        return list_assignments(conn)
    finally:
        conn.close()


@router.post("/assignments", response_model=EssayAssignment)
def add_assignment(payload: EssayAssignmentCreate):
    conn = get_connection()
    try:
        return create_assignment(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/assignments/{assignment_id}", response_model=EssayAssignment)
def edit_assignment(assignment_id: int, payload: EssayAssignmentCreate):
    conn = get_connection()
    try:
        return update_assignment(conn, assignment_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/assignments/{assignment_id}/archive", response_model=EssayAssignment)
def archive_assignment(assignment_id: int, payload: Dict[str, Any] = Body(default_factory=dict)):
    conn = get_connection()
    try:
        archived = bool(payload.get("archived", True))
        return set_assignment_archived(conn, assignment_id, archived)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/assignments/{assignment_id}")
def remove_assignment(assignment_id: int):
    conn = get_connection()
    try:
        return delete_assignment(conn, assignment_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.post("/extract-file")
async def extract_uploaded_essay(file: UploadFile = File(...)):
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 15 MB limit.")
    filename = file.filename or "essay.txt"

    def _run():
        conn = get_connection()
        try:
            return extract_essay_from_upload(conn, filename, content)
        finally:
            conn.close()

    try:
        return await run_in_threadpool(_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/grade", response_model=EssaySubmissionDetail)
def run_essay_grade(payload: EssayGradeRequest):
    conn = get_connection()
    try:
        return grade_essay(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/submissions/{submission_id}/scores", response_model=EssaySubmissionDetail)
def update_submission_scores(submission_id: int, payload: EssayScoreOverrideRequest):
    conn = get_connection()
    try:
        return override_submission_scores(conn, submission_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.post("/submissions/{submission_id}/dual-judge", response_model=EssaySubmissionDetail)
def calibrate_submission_dual_judge(submission_id: int):
    conn = get_connection()
    try:
        return run_dual_judge_calibration(conn, submission_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.put("/submissions/{submission_id}/meta", response_model=EssaySubmissionDetail)
def edit_submission_meta(submission_id: int, payload: EssaySubmissionMetaUpdate):
    conn = get_connection()
    try:
        return update_submission_meta(conn, submission_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()


@router.get("/submissions", response_model=List[EssaySubmissionSummary])
def read_submissions():
    conn = get_connection()
    try:
        return list_submissions(conn)
    finally:
        conn.close()


@router.get("/submissions/{submission_id}", response_model=EssaySubmissionDetail)
def read_submission_detail(submission_id: int):
    conn = get_connection()
    try:
        return get_submission(conn, submission_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.delete("/submissions/{submission_id}")
def remove_submission(submission_id: int):
    conn = get_connection()
    try:
        return delete_submission(conn, submission_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    finally:
        conn.close()


@router.get("/insights", response_model=EssayInsightsResponse)
def read_essay_insights(
    scope: str = "assignment",
    assignment_id: Optional[int] = None,
    class_period: Optional[str] = None,
    student_name: Optional[str] = None,
):
    conn = get_connection()
    try:
        return get_essay_insights(
            conn,
            scope=scope,
            assignment_id=assignment_id,
            class_period=class_period,
            student_name=student_name,
        )
    finally:
        conn.close()


@router.post("/insights/lesson-plan", response_model=EssayLessonPlanResponse)
def create_lesson_plan(payload: EssayLessonPlanRequest):
    conn = get_connection()
    try:
        return generate_lesson_plan(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        conn.close()
