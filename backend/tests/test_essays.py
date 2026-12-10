import io
import json
from pathlib import Path
import sys
import zipfile

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.core import database
from app.apps.essays.service import (
    _categorize_line_edit,
    _detect_essay_header_meta,
    _extract_docx_structured_text,
    compute_stylometrics,
    extract_essay_from_upload,
    extract_rubric_from_upload,
)


@pytest.fixture
def essay_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_essays.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)
    return TestClient(main.app)


def _insert_submission(
    conn,
    *,
    title: str,
    student_name: str,
    class_period: str,
    assignment_id: int,
    assignment_name: str,
    earned_points: float,
    max_points: float = 125.0,
    overall_score: float = 80.0,
    letter_grade: str = "B-",
    ai_risk_level: str = "Low",
    ai_risk_score: float = 12.0,
    criteria_scores=None,
    line_edits=None,
    created_at: str = "2026-12-06T12:00:00Z",
) -> int:
    if criteria_scores is None:
        criteria_scores = [
            {"name": "IDEAS", "weight": 0, "max_points": 30, "score": 25, "level_label": "Effective", "feedback": "Clear thesis"},
            {"name": "CONVENTIONS", "weight": 0, "max_points": 20, "score": 14, "level_label": "Developing", "feedback": "Minor punctuation slips"},
        ]
    if line_edits is None:
        line_edits = [
            {"original": "their going home", "suggestion": "they're going home", "reason": "spelling and apostrophe"},
        ]
    cur = conn.execute(
        """
        INSERT INTO essay_submissions (
            title, student_name, class_period, assignment_id, assignment_name,
            grade_level, rubric_id, rubric_name, prompt_text, essay_text, word_count,
            earned_points, max_points, scoring_mode, overall_score, letter_grade,
            summary, criteria_scores_json, strengths_json, improvements_json,
            line_edits_json, sample_rewrite, ai_risk_level, ai_risk_score,
            ai_check_json, model_used, created_at
        ) VALUES (?, ?, ?, ?, ?, 'Middle School', 'expository', 'Expository Rubric', '', 'Sample essay body text with enough words for testing.', 9, ?, ?, 'points', ?, ?, 'Solid structure.', ?, '["Clear claim"]', '["Tighten mechanics"]', ?, '', ?, ?, '{}', 'gemini-test', ?)
        """,
        (
            title,
            student_name,
            class_period,
            assignment_id,
            assignment_name,
            earned_points,
            max_points,
            overall_score,
            letter_grade,
            json.dumps(criteria_scores),
            json.dumps(line_edits),
            ai_risk_level,
            ai_risk_score,
            created_at,
        ),
    )
    conn.commit()
    return cur.lastrowid


def test_rubrics_seeded_journalism_and_delete_guards(essay_client):
    res = essay_client.get("/api/essays/rubrics")
    assert res.status_code == 200
    rubrics = res.json()
    assert len(rubrics) == 1
    assert rubrics[0]["id"] == "expository"
    assert rubrics[0]["total_points"] == 125.0

    # Built-in rubric cannot be deleted
    del_builtin = essay_client.delete("/api/essays/rubrics/expository")
    assert del_builtin.status_code == 400

    # Create Journalism rubric
    created = essay_client.post(
        "/api/essays/rubrics",
        json={
            "name": "News Reporting Rubric",
            "rubric_type": "Journalism",
            "scoring_mode": "points",
            "grade_level": "Middle School",
            "description": "Evaluates lead, sourcing, and AP style.",
            "criteria": [
                {"name": "LEAD & NUT GRAF", "max_points": 25, "weight": 0, "description": "5Ws and hook"},
                {"name": "REPORTING & QUOTES", "max_points": 25, "weight": 0, "description": "Two sources"},
            ],
        },
    )
    assert created.status_code == 200, created.text
    rid = created.json()["id"]
    assert created.json()["rubric_type"] == "Journalism"
    assert created.json()["total_points"] == 50.0

    # Link an assignment -> prevents deleting rubric while linked
    a_res = essay_client.post(
        "/api/essays/assignments",
        json={"name": "School Newspaper Article", "rubric_id": rid},
    )
    assert a_res.status_code == 200
    assert a_res.json()["grade_level"] == "Middle School"

    blocked_del = essay_client.delete(f"/api/essays/rubrics/{rid}")
    assert blocked_del.status_code == 400
    assert "linked to one or more assignments" in blocked_del.json()["detail"].lower()

    # Delete assignment then delete custom rubric succeeds
    assert essay_client.delete(f"/api/essays/assignments/{a_res.json()['id']}").status_code == 200
    assert essay_client.delete(f"/api/essays/rubrics/{rid}").status_code == 200


def test_docx_table_rubric_parser_and_error():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "word/document.xml",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>Journalism Feature Rubric</w:t></w:r></w:p>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>ANGLE</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>20 - Strong</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
  </w:body>
</w:document>""",
        )

    extracted = _extract_docx_structured_text(buf.getvalue())
    assert "Journalism Feature Rubric" in extracted
    assert "ANGLE | 20 - Strong" in extracted

    with pytest.raises(ValueError, match=r"\.docx"):
        extract_rubric_from_upload(None, "archive.zip", b"123")


def test_header_meta_extraction_and_false_positive_guard():
    labeled = "Name: Maya Lin\nPeriod 4\n\nEssay body starts here with more text."
    meta1 = _detect_essay_header_meta(labeled)
    assert meta1["detected_student"] == "Maya Lin"
    assert meta1["detected_class_period"] == "Period 4"

    mla = "Alex Rivera\nMs. Carter\nELA Per. 2\nDecember 6, 2026\n\nIndustrial cities grew rapidly."
    meta2 = _detect_essay_header_meta(mla)
    assert meta2["detected_student"] == "Alex Rivera"
    assert meta2["detected_class_period"] == "Period 2"

    false_pos = "Jordan Taylor\nThis personal perspective uses a perfect shadow effect.\nOld period architecture inspired planners."
    meta3 = _detect_essay_header_meta(false_pos)
    assert meta3["detected_student"] == "Jordan Taylor"
    assert meta3["detected_class_period"] == ""

    doc_res = extract_essay_from_upload(None, "essay.txt", labeled.encode("utf-8"))
    assert doc_res["detected_student"] == "Maya Lin"
    assert doc_res["detected_class_period"] == "Period 4"


def test_stylometrics_and_error_categorizer():
    ai_prose = (
        "In an ever-evolving technological landscape, artificial intelligence plays a pivotal role in society. "
        "Furthermore, it is worth noting that these multifaceted systems delve into complex questions. "
        "Moreover, this profound impact serves as a testament to human ingenuity across history. "
        "In conclusion, it is evident that thoughtful oversight underscores the future of innovation."
    )
    ai_stats = compute_stylometrics(ai_prose, "Middle School")
    assert ai_stats["reading_grade_level"] >= 11.0
    assert ai_stats["ai_phrase_count"] >= 4
    assert "Middle School" in ai_stats["grade_mismatch_note"]

    human_prose = (
        "Last summer my cousin and I went camping by the lake and forgot our tent poles at home. "
        "At first we thought our weekend was ruined. Then my dad tied branches together with rope. "
        "It drizzled at midnight, yet we laughed the whole night."
    )
    human_stats = compute_stylometrics(human_prose, "Middle School")
    assert human_stats["ai_phrase_count"] == 0
    assert human_stats["grade_mismatch_note"] == ""

    assert _categorize_line_edit("spelling typo", "their", "there") == "Spelling & Mechanics"
    assert _categorize_line_edit("verb tense shift", "walks", "walked") == "Grammar & Usage"
    assert _categorize_line_edit("choppy sentence flow", "a", "b") == "Sentence Fluency"
    assert _categorize_line_edit("weak transition between paragraphs", "a", "b") == "Transitions & Organization"
    assert _categorize_line_edit("missing parenthetical citation", "a", "b") == "Evidence & Citations"
    assert _categorize_line_edit("vague word choice", "good", "compelling") == "Word Choice & Clarity"


def test_assignments_analytics_submissions_overrides_and_insights(essay_client):
    a_res = essay_client.post(
        "/api/essays/assignments",
        json={
            "name": "Research Essay",
            "rubric_id": "expository",
            "class_period": "Period 3",
            "due_date": "2026-12-15",
            "prompt_text": "Explain how renewable energy grids balance supply and demand.",
        },
    )
    assert a_res.status_code == 200
    aid = a_res.json()["id"]

    conn = database.get_connection()
    s1 = _insert_submission(
        conn,
        title="Grid Storage Basics",
        student_name="Sam Patel",
        class_period="Period 3",
        assignment_id=aid,
        assignment_name="Research Essay",
        earned_points=115.0,
        overall_score=92.0,
        letter_grade="A-",
        ai_risk_level="Moderate",
        ai_risk_score=45.0,
        criteria_scores=[
            {"name": "IDEAS", "weight": 0, "max_points": 30, "score": 28, "level_label": "Strong", "feedback": "Insightful"},
            {"name": "CONVENTIONS", "weight": 0, "max_points": 20, "score": 15, "level_label": "Effective", "feedback": "Comma splice"},
        ],
        line_edits=[
            {"original": "This battery was good", "suggestion": "This battery stabilized peak grid loads", "reason": "stronger verb and word choice"},
        ],
        created_at="2026-12-06T10:00:00Z",
    )
    s2 = _insert_submission(
        conn,
        title="Solar Microgrids",
        student_name="Casey Brooks",
        class_period="Period 4",
        assignment_id=aid,
        assignment_name="Research Essay",
        earned_points=90.0,
        overall_score=72.0,
        letter_grade="C-",
        ai_risk_level="Elevated",
        ai_risk_score=65.0,
        criteria_scores=[
            {"name": "IDEAS", "weight": 0, "max_points": 30, "score": 24, "level_label": "Effective", "feedback": "Good examples"},
            {"name": "CONVENTIONS", "weight": 0, "max_points": 20, "score": 10, "level_label": "Developing", "feedback": "Several typos"},
        ],
        line_edits=[
            {"original": "their going", "suggestion": "they're going", "reason": "spelling fix"},
        ],
        created_at="2026-12-06T11:00:00Z",
    )
    conn.close()

    # Submissions summary endpoint (projected query)
    subs = essay_client.get("/api/essays/submissions").json()
    assert len(subs) == 2
    assert "essay_text" not in subs[0]

    # Assignment analytics rollups
    assigns = essay_client.get("/api/essays/assignments").json()
    target_a = next(x for x in assigns if x["id"] == aid)
    assert target_a["submission_count"] == 2
    assert target_a["avg_score"] == 82.0
    assert target_a["min_score"] == 72.0
    assert target_a["max_score"] == 92.0
    assert target_a["ai_flagged_count"] == 1
    assert target_a["weakest_criterion"] == "CONVENTIONS"
    assert target_a["weakest_criterion_pct"] == 62.5
    assert target_a["grade_distribution"] == {"a": 1, "b": 0, "c": 1, "df": 0}
    assert len(target_a["period_breakdown"]) == 2

    # Metadata update endpoint + teacher_notes & is_reviewed workflow
    meta_up = essay_client.put(
        f"/api/essays/submissions/{s2}/meta",
        json={
            "student_name": "Casey Brooks-Lee",
            "class_period": "Period 4",
            "title": "Modern Solar Microgrids",
            "teacher_notes": "Great improvement on evidence!",
            "is_reviewed": True,
        },
    )
    assert meta_up.status_code == 200
    assert meta_up.json()["student_name"] == "Casey Brooks-Lee"
    assert meta_up.json()["title"] == "Modern Solar Microgrids"
    assert meta_up.json()["teacher_notes"] == "Great improvement on evidence!"
    assert meta_up.json()["is_reviewed"] is True

    # Canvas ID & parent_submission_id fields persist on submissions
    conn = database.get_connection()
    conn.execute(
        "UPDATE essay_submissions SET canvas_student_id = '10001', parent_submission_id = ? WHERE id = ?",
        (s2, s1),
    )
    conn.commit()
    conn.close()
    s1_detail = essay_client.get(f"/api/essays/submissions/{s1}").json()
    assert s1_detail["canvas_student_id"] == "10001"
    assert s1_detail["parent_submission_id"] == s2
    assert s1_detail["is_reviewed"] is False

    # Manual score override endpoint recalculates totals
    ov = essay_client.put(
        f"/api/essays/submissions/{s1}/scores",
        json={
            "criteria_scores": [
                {"name": "IDEAS", "weight": 0, "max_points": 30, "score": 30, "level_label": "Strong", "feedback": "Great"},
                {"name": "CONVENTIONS", "weight": 0, "max_points": 20, "score": 20, "level_label": "Strong", "feedback": "Clean"},
            ]
        },
    )
    assert ov.status_code == 200
    assert ov.json()["earned_points"] == 50.0
    assert ov.json()["max_points"] == 50.0
    assert ov.json()["overall_score"] == 100.0
    assert ov.json()["letter_grade"] == "A+"

    # Insights endpoint across assignment, class/period, and student scopes
    ins_a = essay_client.get(f"/api/essays/insights?scope=assignment&assignment_id={aid}").json()
    assert ins_a["submission_count"] == 2
    assert ins_a["bottom25_avg"] == 72.0
    assert ins_a["top25_avg"] == 100.0
    assert len(ins_a["distribution"]) == 10
    assert ins_a["rubric_breakdown"][0]["name"] == "CONVENTIONS"
    assert len(ins_a["error_breakdown"]) == 2

    ins_p = essay_client.get("/api/essays/insights?scope=class&class_period=Period%204").json()
    assert ins_p["submission_count"] == 1
    assert ins_p["avg_score"] == 72.0

    ins_s = essay_client.get("/api/essays/insights?scope=student&student_name=Sam%20Patel").json()
    assert ins_s["submission_count"] == 1
    assert ins_s["timeline"][0]["title"] == "Grid Storage Basics"

    # Archive toggle
    arch = essay_client.put(f"/api/essays/assignments/{aid}/archive", json={"archived": True})
    assert arch.status_code == 200
    assert arch.json()["is_archived"] is True


def test_local_force_grade_and_dual_judge_calibration(essay_client, monkeypatch):
    from app.apps.essays import service as essay_service

    def fake_local(conn, prompt, temperature=0.2, timeout=90):
        return (
            {
                "summary": "Clear claim with minor fluency gaps.",
                "criteria_scores": [
                    {"name": "IDEAS", "score": 27, "level_label": "Effective", "feedback": "Solid central claim"},
                    {"name": "ORGANIZATION", "score": 24, "level_label": "Effective", "feedback": "Good transitions"},
                    {"name": "WORD CHOICE", "score": 12, "level_label": "Effective", "feedback": "Good diction"},
                    {"name": "SENTENCE FLUENCY", "score": 12, "level_label": "Effective", "feedback": "Steady rhythm"},
                    {"name": "CONVENTIONS", "score": 12, "level_label": "Developing", "feedback": "Comma slips"},
                    {"name": "FORMAT", "score": 12, "level_label": "Effective", "feedback": "Follows structure"},
                ],
                "strengths": ["Clear thesis statement"],
                "improvements": ["Proofread commas"],
                "line_edits": [{"original": "it was nice", "suggestion": "it was compelling", "reason": "word choice"}],
                "sample_rewrite": "Elevated sample paragraph.",
                "ai_check": {"score": 10, "risk_level": "Low", "summary": "Natural voice.", "signals": []},
            },
            "local:Phi-4-mini-instruct",
        )

    def fake_cloud(conn, prompt, temperature=0.15, timeout=50):
        return (
            {
                "criteria_scores": [
                    {"name": "IDEAS", "score": 26, "feedback": "Thesis works"},
                    {"name": "ORGANIZATION", "score": 25, "feedback": "Cohesive flow"},
                    {"name": "WORD CHOICE", "score": 12, "feedback": "Appropriate"},
                    {"name": "SENTENCE FLUENCY", "score": 12, "feedback": "Natural"},
                    {"name": "CONVENTIONS", "score": 18, "feedback": "Mostly clean conventions"},
                    {"name": "FORMAT", "score": 12, "feedback": "Meets targets"},
                ]
            },
            "gemini-3.5-flash-lite",
        )

    monkeypatch.setattr(essay_service, "call_local_loaded_json", fake_local)
    monkeypatch.setattr(essay_service, "call_gemini_cloud_only_json", fake_cloud)

    res = essay_client.post(
        "/api/essays/grade",
        json={
            "title": "Energy Storage Essay",
            "student_name": "Jordan Taylor",
            "grade_level": "Middle School",
            "rubric_id": "expository",
            "essay_text": "Modern electrical grids rely on battery banks and pumped hydro storage to balance solar and wind generation across day and night.",
            "force_local": True,
        },
    )
    assert res.status_code == 200, res.text
    graded = res.json()
    sid = graded["id"]
    assert graded["model_used"] == "local:Phi-4-mini-instruct"
    assert graded["dual_judge"] is None

    cal = essay_client.post(f"/api/essays/submissions/{sid}/dual-judge")
    assert cal.status_code == 200, cal.text
    dj = cal.json()["dual_judge"]
    assert dj is not None
    assert dj["local_model"] == "local:Phi-4-mini-instruct"
    assert dj["cloud_model"] == "gemini-3.5-flash-lite"
    # CONVENTIONS differs by |12 - 18| / 20 = 30.0% (> 10%), so needs_review=True
    conv = next(c for c in dj["criteria_diffs"] if c["name"] == "CONVENTIONS")
    assert conv["diff_pct"] == 30.0
    assert conv["flagged"] is True
    assert dj["needs_review"] is True

    subs = essay_client.get("/api/essays/submissions").json()
    target = next(s for s in subs if s["id"] == sid)
    assert target["dual_judge_flagged"] is True
    assert target["model_used"] == "local:Phi-4-mini-instruct"

    ins = essay_client.get("/api/essays/insights?scope=class")
    assert ins.status_code == 200, ins.text
    rollup = ins.json()["dual_judge_rollup"]
    assert rollup is not None
    assert rollup["calibrated_count"] == 1
    assert rollup["flagged_count"] == 1
    assert rollup["agreement_rate_pct"] == 0.0
    assert "local:Phi-4-mini-instruct" in rollup["local_models"]
    conv_bias = next(c for c in rollup["criteria_bias"] if c["name"] == "CONVENTIONS")
    assert conv_bias["avg_signed_bias_pct"] == -30.0
    assert conv_bias["flagged_count"] == 1
