import type { EssaySubmissionDetail, EssaySubmissionSummary } from "./types";

function escapeHtml(raw: string): string {
  return String(raw ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function csvCell(val: unknown): string {
  const s = String(val ?? "");
  if (/[",\n\r]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

/** Format a clean, student-facing feedback comment ready to paste into Canvas SpeedGrader. (Excludes internal AI risk.) */
export function formatStudentFeedbackText(detail: EssaySubmissionDetail): string {
  const lines: string[] = [];
  const who = detail.student_name ? `${detail.student_name} — ` : "";
  lines.push(`${who}${detail.title}`);
  if (detail.assignment_name) {
    lines.push(
      `Assignment: ${detail.assignment_name}${detail.class_period ? ` (${detail.class_period})` : ""}`
    );
  }
  const scoreLine =
    detail.scoring_mode === "points"
      ? `Score: ${detail.earned_points} / ${detail.max_points} pts (${detail.overall_score.toFixed(1)}% · ${detail.letter_grade})`
      : `Score: ${detail.overall_score.toFixed(1)}% (${detail.letter_grade})`;
  lines.push(scoreLine);
  lines.push("");

  if (detail.teacher_notes && detail.teacher_notes.trim()) {
    lines.push("Teacher Note:");
    lines.push(detail.teacher_notes.trim());
    lines.push("");
  }

  if (detail.summary) {
    lines.push("Overall Feedback:");
    lines.push(detail.summary);
    lines.push("");
  }

  if (detail.criteria_scores.length > 0) {
    lines.push(`Rubric Breakdown (${detail.rubric_name}):`);
    for (const cs of detail.criteria_scores) {
      const lbl = cs.level_label ? ` [${cs.level_label}]` : "";
      lines.push(`• ${cs.name}: ${cs.score}/${cs.max_points || 100}${lbl} — ${cs.feedback}`);
    }
    lines.push("");
  }

  if (detail.strengths.length > 0) {
    lines.push("Strengths:");
    for (const s of detail.strengths) {
      lines.push(`• ${s}`);
    }
    lines.push("");
  }

  if (detail.improvements.length > 0) {
    lines.push("Priority Revisions for Next Time:");
    for (const imp of detail.improvements.slice(0, 3)) {
      lines.push(`• ${imp}`);
    }
    lines.push("");
  }

  if (detail.line_edits.length > 0) {
    lines.push("Sentence-Level Examples:");
    for (const ed of detail.line_edits.slice(0, 3)) {
      lines.push(`• "${ed.original}" -> "${ed.suggestion}"${ed.reason ? ` (${ed.reason})` : ""}`);
    }
  }

  return lines.join("\n").trim();
}

/** Open a clean light-mode print window with 1 student feedback sheet per page (excludes internal AI risk). */
export function openPrintableStudentReports(details: EssaySubmissionDetail[]): void {
  if (details.length === 0) return;
  const win = window.open("", "_blank", "width=960,height=800");
  if (!win) {
    window.alert("Pop-up blocked — please allow pop-ups for this site to print student feedback handouts.");
    return;
  }

  const pagesHtml = details
    .map((d, idx) => {
      const scoreBadge =
        d.scoring_mode === "points"
          ? `${d.earned_points} / ${d.max_points} pts · ${d.overall_score.toFixed(1)}% (${d.letter_grade})`
          : `${d.overall_score.toFixed(1)}% (${d.letter_grade})`;

      const critRows = d.criteria_scores
        .map(
          (cs) => `
          <tr>
            <td style="font-weight:600;white-space:nowrap;">${escapeHtml(cs.name)}${
              cs.level_label ? `<div class="lvl">${escapeHtml(cs.level_label)}</div>` : ""
            }</td>
            <td style="text-align:right;font-weight:700;white-space:nowrap;">${cs.score} / ${
              cs.max_points || 100
            }</td>
            <td>${escapeHtml(cs.feedback)}</td>
          </tr>`
        )
        .join("");

      const strengthsList = d.strengths.map((s) => `<li>${escapeHtml(s)}</li>`).join("");
      const improveList = d.improvements.map((s) => `<li>${escapeHtml(s)}</li>`).join("");
      const editsList = d.line_edits
        .slice(0, 4)
        .map(
          (ed) => `
          <div class="edit-box">
            <div class="orig">${escapeHtml(ed.original)}</div>
            <div class="sugg">${escapeHtml(ed.suggestion)}</div>
            ${ed.reason ? `<div class="rsn">${escapeHtml(ed.reason)}</div>` : ""}
          </div>`
        )
        .join("");

      return `
        <section class="sheet" ${idx < details.length - 1 ? 'style="page-break-after: always;"' : ""}>
          <header class="sheet-header">
            <div>
              <div class="eyebrow">${escapeHtml(d.rubric_name)} · ${escapeHtml(d.grade_level)}${
                d.assignment_name ? ` · ${escapeHtml(d.assignment_name)}` : ""
              }</div>
              <h1>${escapeHtml(d.title)}</h1>
              <div class="meta">
                ${d.student_name ? `<strong>${escapeHtml(d.student_name)}</strong>` : "Student"}
                ${d.class_period ? ` · ${escapeHtml(d.class_period)}` : ""}
                · ${d.word_count} words · ${new Date(d.created_at).toLocaleDateString()}
              </div>
            </div>
            <div class="score-pill">${escapeHtml(scoreBadge)}</div>
          </header>

          ${
            d.teacher_notes && d.teacher_notes.trim()
              ? `<div class="teacher-note"><strong>Teacher Note:</strong> ${escapeHtml(
                  d.teacher_notes
                )}</div>`
              : ""
          }

          ${d.summary ? `<div class="summary">${escapeHtml(d.summary)}</div>` : ""}

          <h2>Rubric Breakdown</h2>
          <table>
            <thead>
              <tr><th>Criterion</th><th style="text-align:right;">Score</th><th>Feedback</th></tr>
            </thead>
            <tbody>${critRows}</tbody>
          </table>

          <div class="two-col">
            <div class="box">
              <h3>Strengths</h3>
              <ul>${strengthsList}</ul>
            </div>
            <div class="box">
              <h3>Priority Revisions</h3>
              <ul>${improveList}</ul>
            </div>
          </div>

          ${
            editsList
              ? `<h2>Concrete Sentence Revisions</h2><div class="edits">${editsList}</div>`
              : ""
          }

          ${
            d.sample_rewrite
              ? `<div class="rewrite"><h3>Model Paragraph Revision</h3><p>${escapeHtml(
                  d.sample_rewrite
                )}</p></div>`
              : ""
          }
        </section>`;
    })
    .join("");

  win.document.write(`<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Student Feedback Handouts (${details.length})</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #0f172a; margin: 0; padding: 24px; background: #fff; font-size: 12px; line-height: 1.45; }
    .sheet { max-width: 820px; margin: 0 auto 24px auto; }
    .sheet-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; border-bottom: 2px solid #0f172a; padding-bottom: 10px; margin-bottom: 12px; }
    .eyebrow { font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em; color: #4338ca; font-weight: 700; }
    h1 { font-size: 18px; margin: 3px 0; }
    .meta { font-size: 11px; color: #475569; }
    .score-pill { background: #eef2ff; border: 1.5px solid #6366f1; color: #312e81; padding: 8px 12px; border-radius: 8px; font-weight: 800; font-size: 13px; white-space: nowrap; }
    .teacher-note { background: #fefce8; border: 1px solid #facc15; padding: 9px 12px; border-radius: 8px; margin-bottom: 10px; }
    .summary { background: #f8fafc; border: 1px solid #e2e8f0; padding: 9px 12px; border-radius: 8px; margin-bottom: 12px; }
    h2 { font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; color: #334155; margin: 14px 0 6px 0; }
    h3 { font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: #334155; margin: 0 0 6px 0; }
    table { width: 100%; border-collapse: collapse; margin-bottom: 12px; font-size: 11px; }
    th, td { border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; vertical-align: top; }
    th { background: #f1f5f9; font-size: 10px; text-transform: uppercase; }
    .lvl { font-size: 10px; color: #4338ca; font-weight: 600; }
    .two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 10px; }
    .box { border: 1px solid #cbd5e1; border-radius: 8px; padding: 8px 10px; }
    ul { margin: 0; padding-left: 16px; }
    li { margin-bottom: 4px; font-size: 11px; }
    .edit-box { border: 1px solid #e2e8f0; border-radius: 6px; padding: 6px 9px; margin-bottom: 6px; font-size: 11px; }
    .orig { color: #b91c1c; text-decoration: line-through; }
    .sugg { color: #047857; font-weight: 600; }
    .rsn { color: #64748b; font-style: italic; font-size: 10px; }
    .rewrite { border: 1px solid #c7d2fe; background: #f5f7ff; border-radius: 8px; padding: 8px 11px; margin-top: 8px; }
    .rewrite p { margin: 4px 0 0 0; font-size: 11px; }
    @media print { body { padding: 0; } }
  </style>
</head>
<body>
  ${pagesHtml}
  <script>window.onload = function() { window.focus(); window.print(); };</script>
</body>
</html>`);
  win.document.close();
}

/** Export a Canvas-formatted CSV gradebook import file using captured canvas_student_id values. */
export function downloadCanvasGradebookCsv(
  items: EssaySubmissionSummary[],
  assignmentLabel?: string
): void {
  if (items.length === 0) return;
  const first = items[0];
  const colName = assignmentLabel || first.assignment_name || first.rubric_name || "Essay Assignment";
  const maxPts = first.scoring_mode === "points" ? first.max_points : 100;
  const scoreColHeader = `${colName} (${maxPts})`;

  const header = ["Student", "ID", "SIS User ID", "SIS Login ID", "Section", scoreColHeader];
  const pointsPossibleRow = ["    Points Possible", "", "", "", "", maxPts];

  const dataRows = items.map((it) => {
    const scoreVal = it.scoring_mode === "points" ? it.earned_points : it.overall_score;
    return [
      it.student_name || it.title || "Unnamed Student",
      it.canvas_student_id || "",
      "",
      "",
      it.class_period || "",
      scoreVal,
    ];
  });

  const csvLines = [header, pointsPossibleRow, ...dataRows].map((row) =>
    row.map(csvCell).join(",")
  );
  const csv = csvLines.join("\r\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const slug = colName
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  const a = document.createElement("a");
  a.href = url;
  a.download = `${slug || "canvas"}-canvas-import.csv`;
  a.click();
  URL.revokeObjectURL(url);
}
