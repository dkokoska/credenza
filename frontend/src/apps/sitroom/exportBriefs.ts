import type { CaseDetailResponse, SitRepResponse, TheaterSummary } from "./types";

function slugifyFilename(input: string, fallback = "briefcase-report"): string {
  const clean = (input || fallback)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
  return clean || fallback;
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function markdownToSimpleHtml(markdown: string): string {
  const lines = markdown.replace(/\r\n/g, "\n").split("\n");
  const out: string[] = [];
  let inList = false;

  const closeList = () => {
    if (inList) {
      out.push("</ul>");
      inList = false;
    }
  };

  const inlineFmt = (s: string) =>
    escapeHtml(s)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");

  for (const line of lines) {
    const t = line.trim();
    if (!t) {
      closeList();
      continue;
    }
    if (t.startsWith("### ")) {
      closeList();
      out.push(`<h3>${inlineFmt(t.slice(4))}</h3>`);
    } else if (t.startsWith("## ")) {
      closeList();
      out.push(`<h2>${inlineFmt(t.slice(3))}</h2>`);
    } else if (t.startsWith("# ")) {
      closeList();
      out.push(`<h1>${inlineFmt(t.slice(2))}</h1>`);
    } else if (t.startsWith("- ") || t.startsWith("* ")) {
      if (!inList) {
        out.push("<ul>");
        inList = true;
      }
      out.push(`<li>${inlineFmt(t.slice(2))}</li>`);
    } else if (t.startsWith("> ")) {
      closeList();
      out.push(`<blockquote>${inlineFmt(t.slice(2))}</blockquote>`);
    } else {
      closeList();
      out.push(`<p>${inlineFmt(t)}</p>`);
    }
  }
  closeList();
  return out.join("\n");
}

export function formatDossierMarkdown(detail: CaseDetailResponse): string {
  const c = detail.case;
  const lines: string[] = [
    `# Investigation Dossier: ${c.title}`,
    "",
    `- **Status:** ${c.status.toUpperCase()}`,
    `- **Theater:** ${c.theater}`,
    `- **Evidence Items:** ${detail.items.length}`,
    `- **Last Updated:** ${c.updated_at}`,
    "",
  ];

  if (c.summary?.trim()) {
    lines.push("## Summary", c.summary.trim(), "");
  }
  if (c.notes?.trim()) {
    lines.push("## Analyst Notes", c.notes.trim(), "");
  }

  if (detail.ai_brief) {
    const b = detail.ai_brief;
    lines.push(
      "## Grounded AI Dossier Brief",
      `*Model: ${b.model_used} · Generated: ${b.generated_at}*`,
      "",
      b.executive_assessment,
      ""
    );
    if (b.key_findings.length > 0) {
      lines.push("### Key Findings", ...b.key_findings.map((x) => `- ${x}`), "");
    }
    if (b.corroboration_gaps.length > 0) {
      lines.push("### Corroboration Gaps", ...b.corroboration_gaps.map((x) => `- ${x}`), "");
    }
    if (b.timeline.length > 0) {
      lines.push("### Timeline", ...b.timeline.map((x) => `- ${x}`), "");
    }
    if (b.market_implications.length > 0) {
      lines.push("### Market Implications", ...b.market_implications.map((x) => `- ${x}`), "");
    }
    if (b.next_questions.length > 0) {
      lines.push("### Next Questions", ...b.next_questions.map((x) => `- ${x}`), "");
    }
  }

  if (detail.items.length > 0) {
    lines.push("## Pinned Evidence");
    for (const it of detail.items) {
      const meta = [it.item_type, it.source, it.severity, it.occurred_at?.slice(0, 10)]
        .filter(Boolean)
        .join(" · ");
      lines.push(`- **${it.title}** (${meta})`);
      if (it.subtitle) lines.push(`  > ${it.subtitle}`);
      if (it.analyst_note) lines.push(`  > Note: ${it.analyst_note}`);
      if (it.url) lines.push(`  > Source: ${it.url}`);
    }
    lines.push("");
  }

  return lines.join("\n");
}

export function formatSitRepMarkdown(
  sitrep: SitRepResponse,
  summary?: TheaterSummary | null
): string {
  const lines: string[] = [
    `# Theater SitRep: ${sitrep.theater_name}`,
    "",
    `- **Headline:** ${sitrep.headline}`,
    `- **Threat Level:** ${sitrep.threat_level} (${sitrep.escalation_trajectory})`,
  ];
  if (summary) {
    lines.push(
      `- **Escalation Score:** ${summary.escalation_score}/100 (24h Surge: ${summary.surge_pct_24h >= 0 ? "+" : ""}${summary.surge_pct_24h.toFixed(1)}%)`
    );
  }
  lines.push(
    `- **Generated:** ${sitrep.generated_at} · Model: ${sitrep.model}`,
    "",
    "## Executive Summary",
    sitrep.executive_summary,
    ""
  );
  if (sitrep.key_developments.length > 0) {
    lines.push("## Key Developments", ...sitrep.key_developments.map((x) => `- ${x}`), "");
  }
  if (sitrep.watchouts_72h.length > 0) {
    lines.push("## 72h Watchouts & Triggers", ...sitrep.watchouts_72h.map((x) => `- ${x}`), "");
  }
  if (sitrep.market_implications.length > 0) {
    lines.push(
      "## Market & Supply Implications",
      ...sitrep.market_implications.map((x) => `- ${x}`),
      ""
    );
  }
  if (sitrep.confidence_note) {
    lines.push(`> ${sitrep.confidence_note}`, "");
  }
  return lines.join("\n");
}

export function buildDossierFilename(title: string): string {
  return `dossier-${slugifyFilename(title)}.md`;
}

export function buildSitRepFilename(theaterName: string): string {
  return `sitrep-${slugifyFilename(theaterName)}.md`;
}

export function downloadTextFile(
  filename: string,
  content: string,
  mimeType = "text/markdown;charset=utf-8"
): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function printReportHtml(title: string, markdownText: string): boolean {
  const win = window.open("", "_blank", "noopener,noreferrer,width=900,height=700");
  if (!win) return false;
  const bodyHtml = markdownToSimpleHtml(markdownText);
  win.document.open();
  win.document.write(`<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>${escapeHtml(title)}</title>
<style>
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #0f172a; max-width: 820px; margin: 28px auto; padding: 0 20px; line-height: 1.5; }
  h1 { font-size: 22px; margin: 0 0 8px; border-bottom: 2px solid #e11d48; padding-bottom: 6px; }
  h2 { font-size: 16px; margin: 20px 0 6px; color: #1e293b; border-bottom: 1px solid #cbd5e1; padding-bottom: 3px; }
  h3 { font-size: 13px; margin: 14px 0 4px; color: #334155; text-transform: uppercase; letter-spacing: 0.04em; }
  p, li { font-size: 12.5px; }
  ul { margin: 4px 0 10px 18px; padding: 0; }
  li { margin-bottom: 4px; }
  blockquote { margin: 4px 0 8px 12px; padding-left: 10px; border-left: 3px solid #94a3b8; color: #475569; font-size: 12px; }
  code { background: #f1f5f9; padding: 1px 4px; border-radius: 3px; font-size: 11.5px; }
  @media print { body { margin: 0; } }
</style>
</head>
<body>${bodyHtml}</body>
</html>`);
  win.document.close();
  win.focus();
  win.setTimeout(() => {
    try {
      win.print();
    } catch {
      // ignore print errors in headless environments
    }
  }, 150);
  return true;
}
