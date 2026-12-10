from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List

from ...core.database import register_schema_initializer

DEFAULT_ESSAY_RUBRICS: List[Dict[str, Any]] = [
    {
        "id": "expository",
        "name": "Expository Rubric",
        "rubric_type": "Expository",
        "scoring_mode": "points",
        "total_points": 125.0,
        "grade_level": "High School",
        "description": "6-trait analytic expository matrix (125 pts) across Ideas, Organization, Word Choice, Sentence Fluency, Conventions, and Format.",
        "criteria": [
            {
                "name": "IDEAS",
                "max_points": 30,
                "weight": 24.0,
                "description": "Topic clarity, focus, and appropriateness; Accuracy: Thesis statement and topic sentences thoroughly supported by quality details; Thorough development",
                "levels": [
                    {"label": "Not Yet", "points": 10, "description": "Very little control; length inadequate to determine quality"},
                    {"label": "Emerging", "points": 15, "description": "Several inaccuracies; Poorly developed; Many weaknesses"},
                    {"label": "Developing", "points": 20, "description": "Developing, but still several weaknesses"},
                    {"label": "Effective", "points": 25, "description": "Strengths outweigh weaknesses, but needs to be a little stronger in some areas"},
                    {"label": "Strong", "points": 30, "description": "Outstanding; many strengths present"},
                ],
            },
            {
                "name": "ORGANIZATION",
                "max_points": 30,
                "weight": 24.0,
                "description": "Clear Thesis; Definite introduction and conclusion which follow all guidelines: Topic sentences; Paragraphing; Logical order; Transitions; Appropriate pacing",
                "levels": [
                    {"label": "Not Yet", "points": 10, "description": "Very little control; length inadequate to determine quality"},
                    {"label": "Emerging", "points": 15, "description": "Many weaknesses"},
                    {"label": "Developing", "points": 20, "description": "Developing, but still several weaknesses"},
                    {"label": "Effective", "points": 25, "description": "Strengths outweigh weaknesses, but needs to be a little stronger"},
                    {"label": "Strong", "points": 30, "description": "Outstanding; many strengths present"},
                ],
            },
            {
                "name": "WORD CHOICE",
                "max_points": 15,
                "weight": 12.0,
                "description": "Effective and appropriate vocabulary and word choice; Words used accurately",
                "levels": [
                    {"label": "Not Yet", "points": 3, "description": "Very little control; length inadequate to determine quality"},
                    {"label": "Emerging", "points": 6, "description": "Many weaknesses or inadequacies"},
                    {"label": "Developing", "points": 9, "description": "Developing, but still several weaknesses"},
                    {"label": "Effective", "points": 12, "description": "Strengths outweigh weaknesses, but could be stronger"},
                    {"label": "Strong", "points": 15, "description": "Highly effective"},
                ],
            },
            {
                "name": "SENTENCE FLUENCY",
                "max_points": 15,
                "weight": 12.0,
                "description": "Variety in sentence length, structure, and beginnings; Wording; Clarity; Sentences flow well",
                "levels": [
                    {"label": "Not Yet", "points": 3, "description": "Very little control; length inadequate to determine quality"},
                    {"label": "Emerging", "points": 6, "description": "Many weaknesses or inadequacies"},
                    {"label": "Developing", "points": 9, "description": "Developing, but still several weaknesses"},
                    {"label": "Effective", "points": 12, "description": "Strengths outweigh weaknesses, but could be stronger"},
                    {"label": "Strong", "points": 15, "description": "Consistently excellent"},
                ],
            },
            {
                "name": "CONVENTIONS",
                "max_points": 20,
                "weight": 16.0,
                "description": "Capitalization; Punctuation; Spelling; Grammar; Usage; Consistent verb tense; No Run-ons or Fragments; Indentation",
                "levels": [
                    {"label": "Not Yet", "points": 4, "description": "Very little control; essay has so many errors - cannot determine quality"},
                    {"label": "Emerging", "points": 8, "description": "Many errors; errors impair meaning"},
                    {"label": "Developing", "points": 12, "description": "Several errors"},
                    {"label": "Effective", "points": 16, "description": "Some errors"},
                    {"label": "Strong", "points": 20, "description": "Error free or a few minor errors which don't affect meaning or understanding"},
                ],
            },
            {
                "name": "FORMAT",
                "max_points": 15,
                "weight": 12.0,
                "description": "Title; spacing; font type & size; parenthetical citations; word count",
                "levels": [
                    {"label": "Not Yet", "points": 3, "description": "Very little control; length 250 words or less, incorrect format overall; no parenthetical citations"},
                    {"label": "Emerging", "points": 6, "description": "Many errors; length 500 words or less; errors impair meaning; 0-1 parenthetical citations"},
                    {"label": "Developing", "points": 9, "description": "Several errors; length 750 words or less; Only 1 parenthetical citations"},
                    {"label": "Effective", "points": 12, "description": "Some errors; length 999 words or less 1-2 parenthetical citations"},
                    {"label": "Strong", "points": 15, "description": "All formatting requirements completed; length 1000 words or more; 2 parenthetical"},
                ],
            },
        ],
    },
]


@register_schema_initializer
def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS essay_rubrics (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            rubric_type TEXT NOT NULL DEFAULT 'Expository',
            scoring_mode TEXT NOT NULL DEFAULT 'points',
            total_points REAL NOT NULL DEFAULT 100.0,
            grade_level TEXT NOT NULL DEFAULT 'High School',
            description TEXT NOT NULL DEFAULT '',
            criteria_json TEXT NOT NULL,
            is_builtin INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS essay_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            rubric_id TEXT NOT NULL,
            grade_level TEXT NOT NULL DEFAULT 'Middle School',
            class_period TEXT NOT NULL DEFAULT '',
            due_date TEXT NOT NULL DEFAULT '',
            prompt_text TEXT NOT NULL DEFAULT '',
            is_archived INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (rubric_id) REFERENCES essay_rubrics(id)
        );

        CREATE TABLE IF NOT EXISTS essay_submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            student_name TEXT NOT NULL DEFAULT '',
            class_period TEXT NOT NULL DEFAULT '',
            assignment_id INTEGER,
            assignment_name TEXT NOT NULL DEFAULT '',
            grade_level TEXT NOT NULL DEFAULT 'Middle School',
            rubric_id TEXT NOT NULL,
            rubric_name TEXT NOT NULL,
            prompt_text TEXT NOT NULL DEFAULT '',
            essay_text TEXT NOT NULL,
            word_count INTEGER NOT NULL DEFAULT 0,
            overall_score REAL NOT NULL,
            earned_points REAL NOT NULL DEFAULT 0.0,
            max_points REAL NOT NULL DEFAULT 100.0,
            scoring_mode TEXT NOT NULL DEFAULT 'points',
            letter_grade TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            criteria_scores_json TEXT NOT NULL DEFAULT '[]',
            strengths_json TEXT NOT NULL DEFAULT '[]',
            improvements_json TEXT NOT NULL DEFAULT '[]',
            line_edits_json TEXT NOT NULL DEFAULT '[]',
            sample_rewrite TEXT NOT NULL DEFAULT '',
            ai_risk_level TEXT NOT NULL DEFAULT '',
            ai_risk_score REAL,
            ai_check_json TEXT NOT NULL DEFAULT '{}',
            teacher_notes TEXT NOT NULL DEFAULT '',
            is_reviewed INTEGER NOT NULL DEFAULT 0,
            canvas_student_id TEXT NOT NULL DEFAULT '',
            parent_submission_id INTEGER,
            model_used TEXT,
            dual_judge_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_essay_assignments_rubric ON essay_assignments(rubric_id);
        CREATE INDEX IF NOT EXISTS idx_essay_submissions_created ON essay_submissions(created_at DESC);
        """
    )

    rubric_cols = {r["name"] for r in conn.execute("PRAGMA table_info(essay_rubrics)").fetchall()}
    if "rubric_type" not in rubric_cols:
        conn.execute("ALTER TABLE essay_rubrics ADD COLUMN rubric_type TEXT NOT NULL DEFAULT 'Expository'")
    if "scoring_mode" not in rubric_cols:
        conn.execute("ALTER TABLE essay_rubrics ADD COLUMN scoring_mode TEXT NOT NULL DEFAULT 'points'")
    if "total_points" not in rubric_cols:
        conn.execute("ALTER TABLE essay_rubrics ADD COLUMN total_points REAL NOT NULL DEFAULT 100.0")

    assign_cols = {r["name"] for r in conn.execute("PRAGMA table_info(essay_assignments)").fetchall()}
    if "is_archived" not in assign_cols:
        conn.execute("ALTER TABLE essay_assignments ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0")

    sub_cols = {r["name"] for r in conn.execute("PRAGMA table_info(essay_submissions)").fetchall()}
    if "class_period" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN class_period TEXT NOT NULL DEFAULT ''")
    if "assignment_id" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN assignment_id INTEGER")
    if "assignment_name" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN assignment_name TEXT NOT NULL DEFAULT ''")
    if "earned_points" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN earned_points REAL NOT NULL DEFAULT 0.0")
    if "max_points" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN max_points REAL NOT NULL DEFAULT 100.0")
    if "scoring_mode" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN scoring_mode TEXT NOT NULL DEFAULT 'points'")
    if "ai_risk_level" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN ai_risk_level TEXT NOT NULL DEFAULT ''")
    if "ai_risk_score" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN ai_risk_score REAL")
    if "ai_check_json" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN ai_check_json TEXT NOT NULL DEFAULT '{}'")
    if "teacher_notes" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN teacher_notes TEXT NOT NULL DEFAULT ''")
    if "is_reviewed" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN is_reviewed INTEGER NOT NULL DEFAULT 0")
    if "canvas_student_id" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN canvas_student_id TEXT NOT NULL DEFAULT ''")
    if "parent_submission_id" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN parent_submission_id INTEGER")
    if "dual_judge_json" not in sub_cols:
        conn.execute("ALTER TABLE essay_submissions ADD COLUMN dual_judge_json TEXT NOT NULL DEFAULT '{}'")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_essay_submissions_assignment ON essay_submissions(assignment_id)"
    )

    conn.execute(
        "DELETE FROM essay_rubrics WHERE is_builtin = 1 AND id IN ('argumentative', 'literary', 'ap_sat', 'college_app')"
    )
    now_rubric_iso = datetime.now(timezone.utc).isoformat()
    for rub in DEFAULT_ESSAY_RUBRICS:
        conn.execute(
            """
            INSERT INTO essay_rubrics (
                id, name, rubric_type, scoring_mode, total_points, grade_level,
                description, criteria_json, is_builtin, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                rubric_type = excluded.rubric_type,
                scoring_mode = excluded.scoring_mode,
                total_points = excluded.total_points,
                grade_level = excluded.grade_level,
                description = excluded.description,
                criteria_json = excluded.criteria_json,
                is_builtin = 1
            """,
            (
                rub["id"],
                rub["name"],
                rub["rubric_type"],
                rub["scoring_mode"],
                rub["total_points"],
                rub["grade_level"],
                rub["description"],
                json.dumps(rub["criteria"]),
                now_rubric_iso,
            ),
        )
