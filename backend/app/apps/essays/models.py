from typing import List, Optional
from pydantic import BaseModel, Field


class EssayRubricLevel(BaseModel):
    label: str
    points: float
    description: str = ""


class EssayCriterion(BaseModel):
    name: str
    max_points: float = 0.0
    weight: float = 0.0
    description: str = ""
    levels: List[EssayRubricLevel] = Field(default_factory=list)


class EssayRubric(BaseModel):
    id: str
    name: str
    rubric_type: str = "Expository"
    scoring_mode: str = "points"
    total_points: float = 100.0
    grade_level: str = "High School"
    description: str = ""
    criteria: List[EssayCriterion] = Field(default_factory=list)
    is_builtin: bool = False
    created_at: str


class EssayRubricCreate(BaseModel):
    name: str
    rubric_type: str = "Custom"
    scoring_mode: str = "points"
    grade_level: str = "High School"
    description: str = ""
    criteria: List[EssayCriterion]


class EssayCriterionScore(BaseModel):
    name: str
    weight: float = 0.0
    max_points: float = 100.0
    score: float
    level_label: str = ""
    feedback: str = ""


class EssayLineEdit(BaseModel):
    original: str
    suggestion: str
    reason: str = ""


class EssayAssignmentCreate(BaseModel):
    name: str
    rubric_id: str = "expository"
    grade_level: str = "Middle School"
    class_period: str = ""
    due_date: str = ""
    prompt_text: str = ""
    is_archived: Optional[bool] = None


class AssignmentPeriodStat(BaseModel):
    period: str
    count: int
    avg_score: Optional[float] = None


class AssignmentGradeDistribution(BaseModel):
    a: int = 0
    b: int = 0
    c: int = 0
    df: int = 0


class EssayAssignment(BaseModel):
    id: int
    name: str
    rubric_id: str
    rubric_name: str = ""
    rubric_type: str = ""
    rubric_scoring_mode: str = "points"
    rubric_total_points: float = 100.0
    grade_level: str = "Middle School"
    class_period: str = ""
    due_date: str = ""
    prompt_text: str = ""
    is_archived: bool = False
    submission_count: int = 0
    avg_score: Optional[float] = None
    avg_earned_points: Optional[float] = None
    min_score: Optional[float] = None
    max_score: Optional[float] = None
    ai_flagged_count: int = 0
    weakest_criterion: str = ""
    weakest_criterion_pct: Optional[float] = None
    grade_distribution: AssignmentGradeDistribution = Field(
        default_factory=AssignmentGradeDistribution
    )
    period_breakdown: List[AssignmentPeriodStat] = Field(default_factory=list)
    created_at: str


class EssayGradeRequest(BaseModel):
    title: str = "Untitled Essay"
    student_name: str = ""
    class_period: str = ""
    canvas_student_id: str = ""
    parent_submission_id: Optional[int] = None
    assignment_id: Optional[int] = None
    assignment_name: str = ""
    grade_level: str = "Middle School"
    rubric_id: str = "expository"
    prompt_text: str = ""
    essay_text: str
    force_local: bool = False


class EssayScoreOverrideRequest(BaseModel):
    criteria_scores: List[EssayCriterionScore]


class EssaySubmissionMetaUpdate(BaseModel):
    title: Optional[str] = None
    student_name: Optional[str] = None
    class_period: Optional[str] = None
    teacher_notes: Optional[str] = None
    is_reviewed: Optional[bool] = None


class EssayAiStylometrics(BaseModel):
    reading_grade_level: float = 0.0
    avg_sentence_length: float = 0.0
    sentence_length_std: float = 0.0
    burstiness_label: str = "Normal"
    ai_phrase_hits: List[str] = Field(default_factory=list)
    ai_phrase_count: int = 0
    vocab_diversity: float = 0.0
    grade_mismatch_note: str = ""


class EssayAiCheck(BaseModel):
    risk_level: str = "Low"
    score: float = 0.0
    summary: str = ""
    signals: List[str] = Field(default_factory=list)
    flagged_excerpts: List[str] = Field(default_factory=list)
    verification_questions: List[str] = Field(default_factory=list)
    stylometrics: EssayAiStylometrics = Field(default_factory=EssayAiStylometrics)


class DualJudgeCriterionDiff(BaseModel):
    name: str
    max_points: float
    local_score: float
    cloud_score: float
    diff_pct: float
    flagged: bool = False
    local_feedback: str = ""
    cloud_feedback: str = ""


class DualJudgeReport(BaseModel):
    local_model: str
    cloud_model: str
    local_overall_pct: float
    cloud_overall_pct: float
    overall_diff_pct: float
    needs_review: bool = False
    flagged_count: int = 0
    criteria_diffs: List[DualJudgeCriterionDiff] = Field(default_factory=list)
    generated_at: str


class EssaySubmissionSummary(BaseModel):
    id: int
    title: str
    student_name: str = ""
    class_period: str = ""
    assignment_id: Optional[int] = None
    assignment_name: str = ""
    grade_level: str
    rubric_id: str
    rubric_name: str
    word_count: int
    overall_score: float
    earned_points: float = 0.0
    max_points: float = 100.0
    scoring_mode: str = "points"
    letter_grade: str
    summary: str = ""
    ai_risk_level: str = ""
    ai_risk_score: Optional[float] = None
    teacher_notes: str = ""
    is_reviewed: bool = False
    canvas_student_id: str = ""
    parent_submission_id: Optional[int] = None
    model_used: Optional[str] = None
    dual_judge_flagged: bool = False
    created_at: str


class EssaySubmissionDetail(EssaySubmissionSummary):
    prompt_text: str = ""
    essay_text: str
    criteria_scores: List[EssayCriterionScore] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    improvements: List[str] = Field(default_factory=list)
    line_edits: List[EssayLineEdit] = Field(default_factory=list)
    sample_rewrite: str = ""
    ai_check: Optional[EssayAiCheck] = None
    dual_judge: Optional[DualJudgeReport] = None


class InsightDistributionBucket(BaseModel):
    label: str
    min_pct: float
    max_pct: float
    count: int = 0
    zone: str = "middle"


class InsightCriterionStat(BaseModel):
    name: str
    avg_score: float
    max_points: float
    avg_pct: float
    submission_count: int
    top_feedback: str = ""


class InsightErrorExample(BaseModel):
    original: str
    suggestion: str
    reason: str = ""
    student_name: str = ""


class InsightErrorCategory(BaseModel):
    category: str
    count: int
    pct: float
    color: str
    suggestion: str
    examples: List[InsightErrorExample] = Field(default_factory=list)


class InsightTimelinePoint(BaseModel):
    id: int
    date: str
    title: str
    assignment_name: str = ""
    overall_score: float
    letter_grade: str


class InsightDualJudgeCriterionBias(BaseModel):
    name: str
    calibrated_count: int
    avg_local_pct: float
    avg_cloud_pct: float
    avg_signed_bias_pct: float
    avg_abs_diff_pct: float
    flagged_count: int = 0


class InsightDualJudgeRollup(BaseModel):
    calibrated_count: int
    total_submissions: int
    flagged_count: int
    agreement_rate_pct: float
    avg_local_pct: float
    avg_cloud_pct: float
    avg_signed_bias_pct: float
    avg_abs_diff_pct: float
    local_models: List[str] = Field(default_factory=list)
    cloud_models: List[str] = Field(default_factory=list)
    criteria_bias: List[InsightDualJudgeCriterionBias] = Field(default_factory=list)


class EssayInsightsResponse(BaseModel):
    scope: str
    scope_label: str
    rubric_name: str = ""
    scoring_mode: str = "points"
    max_points: float = 100.0
    submission_count: int = 0
    avg_score: Optional[float] = None
    avg_earned_points: Optional[float] = None
    bottom25_avg: Optional[float] = None
    top25_avg: Optional[float] = None
    ai_flagged_count: int = 0
    distribution: List[InsightDistributionBucket] = Field(default_factory=list)
    rubric_breakdown: List[InsightCriterionStat] = Field(default_factory=list)
    error_breakdown: List[InsightErrorCategory] = Field(default_factory=list)
    timeline: List[InsightTimelinePoint] = Field(default_factory=list)
    dual_judge_rollup: Optional[InsightDualJudgeRollup] = None
    available_periods: List[str] = Field(default_factory=list)
    available_students: List[str] = Field(default_factory=list)


class LessonPlanItem(BaseModel):
    topic: str
    summary: str
    bullets: List[str] = Field(default_factory=list)


class EssayLessonPlanRequest(BaseModel):
    scope: str = "assignment"
    assignment_id: Optional[int] = None
    class_period: Optional[str] = None
    student_name: Optional[str] = None
    force: bool = False


class EssayLessonPlanResponse(BaseModel):
    scope_label: str
    focus_on: List[LessonPlanItem] = Field(default_factory=list)
    spend_less_time_on: List[LessonPlanItem] = Field(default_factory=list)
    model_used: str = ""
    cached: bool = False
    generated_at: str
