import type {
  CatalystsResponse,
  PortfolioHoldingItem,
  PreBuyItem,
  PtBuilderContextResponse,
  PtBuilderInputs,
  PtBuilderOutput,
  StockDetailResponse,
  StockDurabilityResponse,
  StockMemoResponse,
} from "../types";

function fmtUsd(val?: number | null, digits = 2): string {
  if (val == null || !Number.isFinite(val)) return "—";
  return `$${val.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

function fmtPct(val?: number | null, isFraction = true): string {
  if (val == null || !Number.isFinite(val)) return "—";
  const pct = isFraction ? val * 100 : val;
  const sign = pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(1)}%`;
}

function fmtCap(val?: number | null): string {
  if (val == null || !Number.isFinite(val)) return "—";
  if (Math.abs(val) >= 1e12) return `$${(val / 1e12).toFixed(2)}T`;
  if (Math.abs(val) >= 1e9) return `$${(val / 1e9).toFixed(2)}B`;
  if (Math.abs(val) >= 1e6) return `$${(val / 1e6).toFixed(1)}M`;
  return fmtUsd(val, 0);
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function inlineMdToHtml(line: string): string {
  return escapeHtml(line)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");
}

function markdownToSafeHtml(markdown: string): string {
  const lines = markdown.split(/\r?\n/);
  const out: string[] = [];
  let inList = false;
  let inTable = false;

  const closeList = () => {
    if (inList) {
      out.push("</ul>");
      inList = false;
    }
  };
  const closeTable = () => {
    if (inTable) {
      out.push("</tbody></table>");
      inTable = false;
    }
  };

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) {
      closeList();
      closeTable();
      continue;
    }
    if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
      closeList();
      const cells = trimmed
        .slice(1, -1)
        .split("|")
        .map((c) => c.trim());
      if (cells.every((c) => /^:?-{2,}:?$/.test(c))) continue;
      if (!inTable) {
        out.push("<table><thead><tr>");
        cells.forEach((c) => out.push(`<th>${inlineMdToHtml(c)}</th>`));
        out.push("</tr></thead><tbody>");
        inTable = true;
      } else {
        out.push("<tr>");
        cells.forEach((c) => out.push(`<td>${inlineMdToHtml(c)}</td>`));
        out.push("</tr>");
      }
      continue;
    }
    closeTable();
    if (trimmed.startsWith("### ")) {
      closeList();
      out.push(`<h3>${inlineMdToHtml(trimmed.slice(4))}</h3>`);
    } else if (trimmed.startsWith("## ")) {
      closeList();
      out.push(`<h2>${inlineMdToHtml(trimmed.slice(3))}</h2>`);
    } else if (trimmed.startsWith("# ")) {
      closeList();
      out.push(`<h1>${inlineMdToHtml(trimmed.slice(2))}</h1>`);
    } else if (trimmed.startsWith("- ")) {
      if (!inList) {
        out.push("<ul>");
        inList = true;
      }
      out.push(`<li>${inlineMdToHtml(trimmed.slice(2))}</li>`);
    } else if (trimmed === "---") {
      closeList();
      out.push("<hr />");
    } else {
      closeList();
      out.push(`<p>${inlineMdToHtml(trimmed)}</p>`);
    }
  }
  closeList();
  closeTable();
  return out.join("\n");
}

export function buildStockDetailMarkdown(params: {
  detail: StockDetailResponse;
  holding?: PortfolioHoldingItem;
  prebuyItem?: PreBuyItem;
  cachedMemo?: StockMemoResponse | null;
  notes?: string;
  fairValuePrice?: number | null;
  durability?: StockDurabilityResponse | null;
  catalysts?: CatalystsResponse | null;
}): string {
  const { detail, holding, prebuyItem, cachedMemo, notes, fairValuePrice, durability, catalysts } = params;
  const s = detail.stock;
  const stamp = new Date().toISOString().slice(0, 10);
  const lines: string[] = [
    `# ${s.symbol}${s.name ? ` — ${s.name}` : ""}`,
    `*Alpha Research Tearsheet · Generated ${stamp}*`,
    "",
    "| Metric | Value |",
    "| --- | --- |",
    `| Price | ${fmtUsd(s.price)} (${fmtPct(s.change_pct, false)} day) |`,
    `| Sector / Industry | ${s.sector || "—"} / ${s.industry || "—"} |`,
    `| Market Cap | ${fmtCap(s.market_cap)} |`,
    `| Signal Tier | ${s.signal_tier || "Unrated"} |`,
    `| Composite Score | ${s.composite_score != null ? s.composite_score.toFixed(1) : "—"} |`,
    `| Fwd P/E / Fwd PEG | ${s.pe_fwd != null ? s.pe_fwd.toFixed(1) : "—"} / ${s.peg_fwd != null ? s.peg_fwd.toFixed(2) : "—"} |`,
    `| Fwd EPS Growth | ${fmtPct(s.eps_growth_fwd, true)} |`,
    `| Dividend Yield (TTM) | ${fmtPct(s.yield_ttm, true)} |`,
    `| 52W Range | ${fmtUsd(s.week52_low)} – ${fmtUsd(s.week52_high)} |`,
  ];

  if (fairValuePrice != null && Number.isFinite(fairValuePrice)) {
    lines.push(`| Fair Value Estimate | ${fmtUsd(fairValuePrice)} |`);
  }
  if (durability?.durability_score != null) {
    lines.push(`| Durability Score | ${durability.durability_score.toFixed(0)}/100 (${durability.cycle_risk_level || "—"}) |`);
  }

  if (s.score_breakdown?.length) {
    lines.push("", "## Score Pillar Breakdown", "", "| Pillar | Metric | Value | Sub-Score |", "| --- | --- | --- | --- |");
    for (const item of s.score_breakdown.slice(0, 14)) {
      lines.push(`| ${item.pillar} | ${item.label} | ${item.display_value} | ${item.sub_score.toFixed(0)} |`);
    }
  }

  if (holding) {
    lines.push(
      "",
      "## Portfolio Position",
      `- **Shares:** ${holding.shares} @ ${fmtUsd(holding.avg_cost)} avg cost (${holding.sleeve || "core"} sleeve)`,
      `- **Market Value:** ${fmtUsd(holding.market_value)} (${fmtPct(holding.total_pnl_pct, false)} total P&L)`,
      `- **Levels:** Stop ${fmtUsd(holding.stop_loss)} · Target ${fmtUsd(holding.price_target)}`
    );
  }

  if (prebuyItem) {
    lines.push(
      "",
      "## Antechamber Plan",
      `- **Stage:** ${prebuyItem.stage}`,
      `- **Entry / Stop / Target:** ${fmtUsd(prebuyItem.target_entry)} / ${fmtUsd(prebuyItem.stop_loss)} / ${fmtUsd(prebuyItem.price_target)}`
    );
  }

  if (cachedMemo) {
    lines.push("", `## AI Memo (${cachedMemo.verdict || "Cached"})`);
    if (cachedMemo.executive_summary) lines.push(cachedMemo.executive_summary);
    if (cachedMemo.bull_case?.length) {
      lines.push("", "### Bull Case");
      cachedMemo.bull_case.forEach((b) => lines.push(`- ${b}`));
    }
    if (cachedMemo.bear_case?.length) {
      lines.push("", "### Bear Case / Risks");
      cachedMemo.bear_case.forEach((b) => lines.push(`- ${b}`));
    }
  }

  if (catalysts?.next_earnings_date) {
    lines.push("", "## Upcoming Catalysts", `- **Next Earnings:** ${catalysts.next_earnings_date}`);
  }

  const trimmedNotes = (notes || "").trim();
  if (trimmedNotes) {
    lines.push("", "## Research Notes", trimmedNotes);
  }

  lines.push("", "---", "*Generated locally by Alpha Equity Research Terminal. Not financial advice.*");
  return lines.join("\n") + "\n";
}

export function buildTargetLockMarkdown(
  ctx: PtBuilderContextResponse,
  inputs: PtBuilderInputs,
  preview: PtBuilderOutput
): string {
  const stamp = new Date().toISOString().slice(0, 10);
  const mode = inputs.valuation_mode || "multiples";
  const modeLabel =
    mode === "dcf_evidence"
      ? "DCF + Evidence"
      : mode === "sotp"
      ? "Sum-of-the-Parts (SOTP)"
      : "Multiples Workbench";
  const lines: string[] = [
    `# Target Lock Brief — ${ctx.symbol}`,
    `*Alpha Valuation Model (${modeLabel}) · Generated ${stamp}*`,
    "",
    "| Valuation Band | Price Target | Upside / Downside |",
    "| --- | --- | --- |",
    `| Bear PT | ${fmtUsd(preview.bear_pt)} | ${fmtPct(preview.downside_to_bear_pct, true)} |`,
    `| **Base PT** | **${fmtUsd(preview.final_base_pt)}** | **${fmtPct(preview.upside_to_base_pct, true)}** |`,
    `| Bull PT | ${fmtUsd(preview.bull_pt)} | ${fmtPct(preview.upside_to_bull_pct, true)} |`,
  ];

  if (mode === "dcf_evidence" && inputs.dcf_inputs) {
    const d = inputs.dcf_inputs;
    const disabled = new Set(d.disabled_evidence_ids || []);
    const activeEv = (d.evidence_items || []).filter((e) => !disabled.has(e.id));
    lines.push(
      "",
      "## 10Y Economic DCF Dials",
      "",
      "| Parameter | Value |",
      "| --- | --- |",
      `| Accounting Lens | ${d.accounting_lens.replace(/_/g, " ")} |`,
      `| Starting ${d.metric_label} | ${fmtUsd(d.metric0)} |`,
      `| Growth g0 | ${d.g0_pct.toFixed(1)}% |`,
      `| Terminal g | ${d.g_term_pct.toFixed(2)}% |`,
      `| Fade Persistence | ${d.decay.toFixed(2)} |`,
      `| Hurdle Rate r | ${d.hurdle_pct.toFixed(2)}% |`,
      `| Owner Cash Conversion | ${d.oe_conv.toFixed(2)} |`,
      `| Pure Quant DCF | ${fmtUsd(preview.dcf_pure_quant_pt)} |`,
      `| Net Evidence Adjustment | ${preview.dcf_evidence_delta_usd != null ? `${preview.dcf_evidence_delta_usd >= 0 ? "+" : ""}${fmtUsd(preview.dcf_evidence_delta_usd)}` : "—"} |`
    );
    if (activeEv.length > 0) {
      lines.push("", "### Active Evidence Adjustments");
      for (const ev of activeEv) {
        const sign = ev.delta_usd >= 0 ? "+" : "";
        lines.push(`- **${ev.source}** (${sign}${fmtUsd(ev.delta_usd)} · ${ev.lever_summary}): ${ev.detail}`);
      }
    }
    if (preview.reverse_dcf) {
      lines.push(
        "",
        `- **5Y Reverse DCF:** ${preview.reverse_dcf.market_bar_label} — ${preview.reverse_dcf.summary}`
      );
    }
  } else if (mode === "sotp" && inputs.sotp_segments?.length) {
    const activeSegs = inputs.sotp_segments.filter((s) => s.enabled);
    lines.push(
      "",
      "## Sum-of-the-Parts Breakdown",
      "",
      "| Segment | Metric | Annual ($B) | Multiple | Implied EV ($B) |",
      "| --- | --- | --- | --- | --- |"
    );
    for (const seg of activeSegs) {
      const evB = seg.value_b * seg.multiple;
      lines.push(
        `| ${seg.name} | ${seg.metric_type.toUpperCase()} | $${seg.value_b.toFixed(2)}B | ${seg.multiple.toFixed(1)}x | $${evB.toFixed(1)}B |`
      );
    }
    lines.push(
      "",
      `- **Total EV:** ${preview.sotp_total_ev_b != null ? `$${preview.sotp_total_ev_b.toFixed(1)}B` : "—"}`,
      `- **Net Debt / Share:** ${fmtUsd(inputs.net_debt_per_share)}`,
      `- **Diluted Shares:** ${inputs.shares_out_m != null ? `${inputs.shares_out_m.toFixed(2)}M` : "—"}`,
      `- **Implied Equity Value:** ${preview.sotp_equity_b != null ? `$${preview.sotp_equity_b.toFixed(2)}B` : "—"}`
    );
  } else if (mode === "multiples") {
    const activeMethods = (preview.methods || []).filter((m) => m.available);
    if (activeMethods.length > 0) {
      lines.push(
        "",
        "## Active Valuation Lenses",
        "",
        "| Lens | Eff. Weight | Implied PT | Formula |",
        "| --- | --- | --- | --- |"
      );
      for (const m of activeMethods) {
        lines.push(
          `| ${m.label} | ${m.effective_weight_pct.toFixed(0)}% | ${fmtUsd(m.implied_price)} | ${m.formula_text} |`
        );
      }
    }
  }

  lines.push(
    "",
    "## Key Inputs & Risk Controls",
    `- **Current Price:** ${fmtUsd(ctx.current_price)}`
  );
  if (mode === "multiples") {
    lines.push(`- **Peer Group:** ${inputs.override_group || ctx.raw_peer_group?.label || ctx.raw_peer_group?.key || "—"}`);
  }
  lines.push(
    `- **Asymmetry R/R:** ${preview.asymmetry_rr != null ? preview.asymmetry_rr.toFixed(2) : "—"}x`,
    `- **Cyclical Haircut:** ${(inputs.cyclical_haircut_pct ?? 0).toFixed(1)}%`,
    `- **Margin of Safety Discount:** ${(inputs.mos_discount_pct ?? 0).toFixed(1)}%`
  );

  if (inputs.subtract_sbc_from_fcf && inputs.sbc_per_share != null && inputs.sbc_per_share > 0) {
    lines.push(`- **Owner Earnings Adjustment:** FCF − SBC (-${fmtUsd(inputs.sbc_per_share)}/sh)`);
  }
  if (preview.expectations && preview.expectations.verdict !== "Unavailable") {
    lines.push(`- **Implied Expectations:** ${preview.expectations.verdict} — ${preview.expectations.summary}`);
  }
  if (inputs.haircut_note?.trim()) {
    lines.push(`- **Haircut Rationale:** ${inputs.haircut_note.trim()}`);
  }
  if (inputs.thesis_note?.trim()) {
    lines.push("", "## Valuation Thesis", inputs.thesis_note.trim());
  }

  lines.push("", "---", "*Generated locally by Alpha Target Lock. Not financial advice.*");
  return lines.join("\n") + "\n";
}

export function downloadTextFile(
  filename: string,
  content: string,
  mime = "text/markdown;charset=utf-8"
): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export async function copyTextToClipboard(content: string): Promise<boolean> {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(content);
      return true;
    }
  } catch {
    // fall through
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = content;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

export function openPrintableBrief(title: string, markdown: string): void {
  const win = window.open("", "_blank", "noopener,noreferrer,width=900,height=780");
  if (!win) return;
  const bodyHtml = markdownToSafeHtml(markdown);
  win.document.open();
  win.document.write(`<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>${escapeHtml(title)}</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #0f172a; max-width: 780px; margin: 28px auto; padding: 0 20px; line-height: 1.5; font-size: 13px; }
    h1 { font-size: 22px; margin: 0 0 4px; border-bottom: 2px solid #0f172a; padding-bottom: 6px; }
    h2 { font-size: 15px; margin: 20px 0 8px; color: #1e3a8a; border-bottom: 1px solid #cbd5e1; padding-bottom: 3px; }
    h3 { font-size: 13px; margin: 14px 0 6px; }
    table { width: 100%; border-collapse: collapse; margin: 10px 0; font-size: 12px; }
    th, td { border: 1px solid #cbd5e1; padding: 5px 8px; text-align: left; }
    th { background: #f1f5f9; font-weight: 600; }
    ul { margin: 6px 0 10px 18px; padding: 0; }
    li { margin-bottom: 3px; }
    code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; background: #f1f5f9; padding: 1px 4px; border-radius: 3px; }
    hr { border: none; border-top: 1px solid #cbd5e1; margin: 18px 0; }
    @media print { body { margin: 12px auto; } }
  </style>
</head>
<body>${bodyHtml}<script>window.addEventListener("load", function () { window.print(); });</script></body>
</html>`);
  win.document.close();
}
