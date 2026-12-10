export interface EssayRubricLevel {
  label: string;
  points: number;
  description: string;
}

export interface EssayCriterion {
  name: string;
  max_points: number;
  weight: number;
  description: string;
  levels?: EssayRubricLevel[];
}

export interface EssayRubric {
  id: string;
  name: string;
  rubric_type: string;
  scoring_mode: "points" | "percentage" | string;
  total_points: number;
  grade_level: string;
  description: string;
  criteria: EssayCriterion[];
  is_builtin: boolean;
  created_at: string;
}

export interface AssignmentPeriodStat {
  period: string;
  count: number;
  avg_score?: number | null;
}

export interface AssignmentGradeDistribution {
  a: number;
  b: number;
  c: number;
  df: number;
}

export interface EssayAssignment {
  id: number;
  name: string;
  rubric_id: string;
  rubric_name: string;
  rubric_type: string;
  rubric_scoring_mode: "points" | "percentage" | string;
  rubric_total_points: number;
  grade_level: string;
  class_period: string;
  due_date: string;
  prompt_text: string;
  is_archived: boolean;
  submission_count: number;
  avg_score?: number | null;
  avg_earned_points?: number | null;
  min_score?: number | null;
  max_score?: number | null;
  ai_flagged_count: number;
  weakest_criterion: string;
  weakest_criterion_pct?: number | null;
  grade_distribution: AssignmentGradeDistribution;
  period_breakdown: AssignmentPeriodStat[];
  created_at: string;
}

export interface EssayCriterionScore {
  name: string;
  weight: number;
  max_points: number;
  score: number;
  level_label: string;
  feedback: string;
}

export interface EssayLineEdit {
  original: string;
  suggestion: string;
  reason: string;
}

export interface EssayAiStylometrics {
  reading_grade_level: number;
  avg_sentence_length: number;
  sentence_length_std: number;
  burstiness_label: string;
  ai_phrase_hits: string[];
  ai_phrase_count: number;
  vocab_diversity: number;
  grade_mismatch_note: string;
}

export interface EssayAiCheck {
  risk_level: "Low" | "Moderate" | "Elevated" | "High" | string;
  score: number;
  summary: string;
  signals: string[];
  flagged_excerpts: string[];
  verification_questions: string[];
  stylometrics: EssayAiStylometrics;
}

export interface DualJudgeCriterionDiff {
  name: string;
  max_points: number;
  local_score: number;
  cloud_score: number;
  diff_pct: number;
  flagged: boolean;
  local_feedback: string;
  cloud_feedback: string;
}

export interface DualJudgeReport {
  local_model: string;
  cloud_model: string;
  local_overall_pct: number;
  cloud_overall_pct: number;
  overall_diff_pct: number;
  needs_review: boolean;
  flagged_count: number;
  criteria_diffs: DualJudgeCriterionDiff[];
  generated_at: string;
}

export interface EssaySubmissionSummary {
  id: number;
  title: string;
  student_name: string;
  class_period?: string;
  assignment_id?: number | null;
  assignment_name?: string;
  grade_level: string;
  rubric_id: string;
  rubric_name: string;
  word_count: number;
  overall_score: number;
  earned_points: number;
  max_points: number;
  scoring_mode: "points" | "percentage" | string;
  letter_grade: string;
  summary: string;
  ai_risk_level?: string;
  ai_risk_score?: number | null;
  teacher_notes?: string;
  is_reviewed?: boolean;
  canvas_student_id?: string;
  parent_submission_id?: number | null;
  model_used?: string | null;
  dual_judge_flagged?: boolean;
  created_at: string;
}

export interface EssaySubmissionDetail extends EssaySubmissionSummary {
  prompt_text: string;
  essay_text: string;
  criteria_scores: EssayCriterionScore[];
  strengths: string[];
  improvements: string[];
  line_edits: EssayLineEdit[];
  sample_rewrite: string;
  ai_check?: EssayAiCheck | null;
  dual_judge?: DualJudgeReport | null;
}

export interface InsightDistributionBucket {
  label: string;
  min_pct: number;
  max_pct: number;
  count: number;
  zone: "bottom25" | "middle" | "top25" | string;
}

export interface InsightCriterionStat {
  name: string;
  avg_score: number;
  max_points: number;
  avg_pct: number;
  submission_count: number;
  top_feedback: string;
}

export interface InsightErrorExample {
  original: string;
  suggestion: string;
  reason: string;
  student_name: string;
}

export interface InsightErrorCategory {
  category: string;
  count: number;
  pct: number;
  color: string;
  suggestion: string;
  examples: InsightErrorExample[];
}

export interface InsightTimelinePoint {
  id: number;
  date: string;
  title: string;
  assignment_name: string;
  overall_score: number;
  letter_grade: string;
}

export interface InsightDualJudgeCriterionBias {
  name: string;
  calibrated_count: number;
  avg_local_pct: number;
  avg_cloud_pct: number;
  avg_signed_bias_pct: number;
  avg_abs_diff_pct: number;
  flagged_count: number;
}

export interface InsightDualJudgeRollup {
  calibrated_count: number;
  total_submissions: number;
  flagged_count: number;
  agreement_rate_pct: number;
  avg_local_pct: number;
  avg_cloud_pct: number;
  avg_signed_bias_pct: number;
  avg_abs_diff_pct: number;
  local_models: string[];
  cloud_models: string[];
  criteria_bias: InsightDualJudgeCriterionBias[];
}

export interface EssayInsightsResponse {
  scope: "assignment" | "class" | "student" | string;
  scope_label: string;
  rubric_name: string;
  scoring_mode: "points" | "percentage" | string;
  max_points: number;
  submission_count: number;
  avg_score?: number | null;
  avg_earned_points?: number | null;
  bottom25_avg?: number | null;
  top25_avg?: number | null;
  ai_flagged_count: number;
  distribution: InsightDistributionBucket[];
  rubric_breakdown: InsightCriterionStat[];
  error_breakdown: InsightErrorCategory[];
  timeline: InsightTimelinePoint[];
  dual_judge_rollup?: InsightDualJudgeRollup | null;
  available_periods: string[];
  available_students: string[];
}

export interface LessonPlanItem {
  topic: string;
  summary: string;
  bullets: string[];
}

export interface EssayLessonPlanResponse {
  scope_label: string;
  focus_on: LessonPlanItem[];
  spend_less_time_on: LessonPlanItem[];
  model_used: string;
  cached: boolean;
  generated_at: string;
}
