import { request } from "../../core/http";
import type {
  EssayAssignment,
  EssayCriterion,
  EssayCriterionScore,
  EssayInsightsResponse,
  EssayLessonPlanResponse,
  EssayRubric,
  EssaySubmissionDetail,
  EssaySubmissionSummary,
} from "./types";

export const api = {
  getEssayRubrics: () => request<EssayRubric[]>("/api/essays/rubrics"),
  extractRubricFile: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{
      name: string;
      rubric_type: string;
      scoring_mode: string;
      total_points: number;
      grade_level: string;
      description: string;
      criteria: EssayCriterion[];
    }>("/api/essays/rubrics/extract", {
      method: "POST",
      body: form,
    });
  },
  createEssayRubric: (payload: {
    name: string;
    rubric_type: string;
    scoring_mode: string;
    grade_level: string;
    description: string;
    criteria: EssayCriterion[];
  }) =>
    request<EssayRubric>("/api/essays/rubrics", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateEssayRubric: (
    rubricId: string,
    payload: {
      name: string;
      rubric_type: string;
      scoring_mode: string;
      grade_level: string;
      description: string;
      criteria: EssayCriterion[];
    }
  ) =>
    request<EssayRubric>(`/api/essays/rubrics/${encodeURIComponent(rubricId)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteEssayRubric: (rubricId: string) =>
    request<{ deleted: string }>(`/api/essays/rubrics/${encodeURIComponent(rubricId)}`, {
      method: "DELETE",
    }),
  getEssayAssignments: () => request<EssayAssignment[]>("/api/essays/assignments"),
  createEssayAssignment: (payload: {
    name: string;
    rubric_id: string;
    grade_level: string;
    class_period: string;
    due_date: string;
    prompt_text: string;
  }) =>
    request<EssayAssignment>("/api/essays/assignments", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateEssayAssignment: (
    id: number,
    payload: {
      name: string;
      rubric_id: string;
      grade_level: string;
      class_period: string;
      due_date: string;
      prompt_text: string;
    }
  ) =>
    request<EssayAssignment>(`/api/essays/assignments/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  archiveEssayAssignment: (id: number, archived: boolean) =>
    request<EssayAssignment>(`/api/essays/assignments/${id}/archive`, {
      method: "PUT",
      body: JSON.stringify({ archived }),
    }),
  deleteEssayAssignment: (id: number) =>
    request<{ deleted: number }>(`/api/essays/assignments/${id}`, { method: "DELETE" }),
  extractEssayFile: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{
      filename: string;
      text: string;
      detected_title?: string;
      detected_student?: string;
      detected_class_period?: string;
      source_type?: string;
    }>("/api/essays/extract-file", {
      method: "POST",
      body: form,
    });
  },
  gradeEssay: (payload: {
    title: string;
    student_name: string;
    class_period?: string;
    canvas_student_id?: string;
    parent_submission_id?: number | null;
    assignment_id?: number | null;
    assignment_name?: string;
    grade_level: string;
    rubric_id: string;
    prompt_text: string;
    essay_text: string;
    force_local?: boolean;
  }) =>
    request<EssaySubmissionDetail>("/api/essays/grade", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  runDualJudge: (submissionId: number) =>
    request<EssaySubmissionDetail>(`/api/essays/submissions/${submissionId}/dual-judge`, {
      method: "POST",
    }),
  overrideEssayScores: (submissionId: number, criteria_scores: EssayCriterionScore[]) =>
    request<EssaySubmissionDetail>(`/api/essays/submissions/${submissionId}/scores`, {
      method: "PUT",
      body: JSON.stringify({ criteria_scores }),
    }),
  updateEssaySubmissionMeta: (
    submissionId: number,
    payload: {
      title?: string;
      student_name?: string;
      class_period?: string;
      teacher_notes?: string;
      is_reviewed?: boolean;
    }
  ) =>
    request<EssaySubmissionDetail>(`/api/essays/submissions/${submissionId}/meta`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getEssaySubmissions: () => request<EssaySubmissionSummary[]>("/api/essays/submissions"),
  getEssaySubmission: (id: number) =>
    request<EssaySubmissionDetail>(`/api/essays/submissions/${id}`),
  deleteEssaySubmission: (id: number) =>
    request<{ deleted: number }>(`/api/essays/submissions/${id}`, { method: "DELETE" }),
  getEssayInsights: (params: {
    scope: string;
    assignment_id?: number | null;
    class_period?: string;
    student_name?: string;
  }) => {
    const qs = new URLSearchParams();
    qs.set("scope", params.scope);
    if (params.assignment_id !== undefined && params.assignment_id !== null) {
      qs.set("assignment_id", String(params.assignment_id));
    }
    if (params.class_period) qs.set("class_period", params.class_period);
    if (params.student_name) qs.set("student_name", params.student_name);
    return request<EssayInsightsResponse>(`/api/essays/insights?${qs.toString()}`);
  },
  generateEssayLessonPlan: (payload: {
    scope: string;
    assignment_id?: number | null;
    class_period?: string;
    student_name?: string;
    force?: boolean;
  }) =>
    request<EssayLessonPlanResponse>("/api/essays/insights/lesson-plan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
