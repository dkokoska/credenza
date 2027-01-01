import React from "react";

export interface FormattedMarkdownProps {
  content: string;
  size?: "compact" | "drawer" | "stage";
  isLight?: boolean;
  onNavigateHash?: (hash: string) => void;
  onToggleCheckbox?: (lineIndex: number, nextChecked: boolean) => void;
}

const MAX_INLINE_DEPTH = 6;

const INLINE_TOKEN_RE =
  /(`[^`]+`|\[[^\]\n]+\]\((?:#\/[^\s)]+|https?:\/\/[^\s)]+)\)|\*\*\*[^*\n]+\*\*\*|\*\*[^*\n]+?\*\*|~~[^~\n]+~~|\*(?!\s)[^*\n]+?(?<!\s)\*)/;

function renderInline(
  text: string,
  opts: { isLight: boolean; onNavigateHash?: (hash: string) => void },
  depth = 0
): React.ReactNode {
  if (!text) return null;
  if (depth >= MAX_INLINE_DEPTH) return text;

  const out: React.ReactNode[] = [];
  let remaining = text;
  let keyIdx = 0;

  while (remaining.length > 0) {
    const m = INLINE_TOKEN_RE.exec(remaining);
    if (!m) {
      out.push(remaining);
      break;
    }

    if (m.index > 0) {
      out.push(remaining.slice(0, m.index));
    }

    const token = m[0];
    if (token.startsWith("`") && token.endsWith("`") && token.length >= 2) {
      out.push(
        <code
          key={keyIdx++}
          className={`px-1.5 py-0.5 rounded font-mono text-[0.88em] ${
            opts.isLight
              ? "bg-slate-200/80 text-slate-900 border border-slate-300/70"
              : "bg-slate-950/75 text-cyan-200 border border-slate-800/80"
          }`}
        >
          {token.slice(1, -1)}
        </code>
      );
    } else if (token.startsWith("[")) {
      const linkMatch = token.match(/^\[([^\]\n]+)\]\(([^)\s]+)\)$/);
      if (linkMatch) {
        const label = linkMatch[1];
        const href = linkMatch[2];
        if (href.startsWith("#/") && opts.onNavigateHash) {
          out.push(
            <button
              key={keyIdx++}
              type="button"
              onClick={() => opts.onNavigateHash?.(href)}
              className={`underline underline-offset-2 font-medium transition ${
                opts.isLight
                  ? "text-sky-700 hover:text-sky-900"
                  : "text-cyan-300 hover:text-cyan-200"
              }`}
            >
              {renderInline(label, opts, depth + 1)}
            </button>
          );
        } else {
          out.push(
            <a
              key={keyIdx++}
              href={href}
              target={href.startsWith("#") ? undefined : "_blank"}
              rel={href.startsWith("#") ? undefined : "noopener noreferrer"}
              className={`underline underline-offset-2 font-medium transition ${
                opts.isLight
                  ? "text-sky-700 hover:text-sky-900"
                  : "text-cyan-300 hover:text-cyan-200"
              }`}
            >
              {renderInline(label, opts, depth + 1)}
            </a>
          );
        }
      } else {
        out.push(token);
      }
    } else if (token.startsWith("***") && token.endsWith("***") && token.length > 6) {
      out.push(
        <strong key={keyIdx++} className="font-bold italic">
          {renderInline(token.slice(3, -3), opts, depth + 1)}
        </strong>
      );
    } else if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
      out.push(
        <strong
          key={keyIdx++}
          className={`font-semibold ${opts.isLight ? "text-slate-950" : "text-slate-50"}`}
        >
          {renderInline(token.slice(2, -2), opts, depth + 1)}
        </strong>
      );
    } else if (token.startsWith("~~") && token.endsWith("~~") && token.length > 4) {
      out.push(
        <del key={keyIdx++} className="opacity-65 line-through">
          {renderInline(token.slice(2, -2), opts, depth + 1)}
        </del>
      );
    } else if (token.startsWith("*") && token.endsWith("*") && token.length > 2) {
      out.push(
        <em key={keyIdx++} className="italic">
          {renderInline(token.slice(1, -1), opts, depth + 1)}
        </em>
      );
    } else {
      out.push(token);
    }

    remaining = remaining.slice(m.index + token.length);
  }

  return out;
}

function splitTableCells(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((c) => c.trim());
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes("|") && !/^(?:-|:|\s)+$/.test(trimmed)) return false;
  const cells = splitTableCells(trimmed);
  return cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c));
}

function parseListLine(
  line: string
): {
  kind: "ul" | "ol";
  indentSpaces: number;
  marker?: string;
  checked?: boolean;
  text: string;
} | null {
  const cb = line.match(/^([ \t]*)[-*•]\s+\[([ xX])\]\s+(.*)$/);
  if (cb) {
    return {
      kind: "ul",
      indentSpaces: cb[1].replace(/\t/g, "  ").length,
      checked: cb[2].toLowerCase() === "x",
      text: cb[3],
    };
  }
  const m = line.match(/^([ \t]*)(?:([-*•])|(\d+[.)]))\s+(.+)$/);
  if (!m) return null;
  const rawIndent = m[1].replace(/\t/g, "  ").length;
  if (m[2]) {
    return { kind: "ul", indentSpaces: rawIndent, text: m[4] };
  }
  return { kind: "ol", indentSpaces: rawIndent, marker: m[3], text: m[4] };
}

export const FormattedMarkdown: React.FC<FormattedMarkdownProps> = ({
  content,
  size = "drawer",
  isLight = false,
  onNavigateHash,
  onToggleCheckbox,
}) => {
  const lines = (content || "").split(/\r?\n/);
  const opts = { isLight, onNavigateHash };
  const isStage = size === "stage";
  const isCompact = size === "compact";

  const blocks: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    // Fenced code block
    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      blocks.push(
        <div
          key={`code-${i}`}
          className={`rounded-lg border overflow-x-auto my-1.5 ${
            isLight
              ? "bg-slate-100 border-slate-300 text-slate-900"
              : "bg-slate-950/90 border-slate-800 text-slate-200"
          }`}
        >
          {lang && (
            <div
              className={`px-2.5 py-1 text-[10px] font-mono uppercase tracking-wider border-b ${
                isLight ? "border-slate-300 text-slate-500" : "border-slate-800 text-slate-500"
              }`}
            >
              {lang}
            </div>
          )}
          <pre className={`p-2.5 font-mono overflow-x-auto ${isStage ? "text-sm" : "text-[11px]"} leading-relaxed`}>
            <code>{codeLines.join("\n")}</code>
          </pre>
        </div>
      );
      continue;
    }

    // Horizontal rule
    if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      blocks.push(
        <hr
          key={`hr-${i}`}
          className={`my-2 ${isLight ? "border-slate-300/80" : "border-slate-700/60"}`}
        />
      );
      i += 1;
      continue;
    }

    // Heading (# .. ####)
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const lvl = headingMatch[1].length;
      const body = headingMatch[2];
      let cls = "";
      if (lvl === 1) {
        cls = isStage
          ? "text-2xl font-extrabold tracking-tight pt-2"
          : isCompact
          ? "text-sm font-bold pt-1"
          : "text-base font-extrabold tracking-tight pt-1.5";
      } else if (lvl === 2) {
        cls = isStage
          ? "text-xl font-bold tracking-tight pt-1.5"
          : isCompact
          ? "text-[13px] font-bold pt-1"
          : "text-[15px] font-bold tracking-tight pt-1.5";
      } else if (lvl === 3) {
        cls = `${
          isStage ? "text-lg" : isCompact ? "text-xs" : "text-[13.5px]"
        } font-bold tracking-tight pt-1.5 ${isLight ? "text-sky-900" : "text-cyan-200"}`;
      } else {
        cls = `${
          isStage ? "text-base" : isCompact ? "text-xs" : "text-[13px]"
        } font-semibold pt-1 ${isLight ? "text-slate-900" : "text-slate-100"}`;
      }
      blocks.push(
        <div key={`h-${i}`} className={cls}>
          {renderInline(body, opts)}
        </div>
      );
      i += 1;
      continue;
    }

    // Markdown table
    if (
      line.includes("|") &&
      i + 1 < lines.length &&
      isTableSeparator(lines[i + 1])
    ) {
      const headers = splitTableCells(line);
      i += 2;
      const bodyRows: string[][] = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        bodyRows.push(splitTableCells(lines[i]));
        i += 1;
      }
      blocks.push(
        <div
          key={`tbl-${i}`}
          className={`overflow-x-auto rounded-lg border my-1.5 ${
            isLight ? "border-slate-300 bg-white/80" : "border-slate-800 bg-slate-950/55"
          }`}
        >
          <table className={`w-full border-collapse text-left ${isStage ? "text-base" : isCompact ? "text-[11px]" : "text-xs"} tabular-nums`}>
            <thead>
              <tr className={isLight ? "bg-slate-100 border-b border-slate-300" : "bg-slate-900/90 border-b border-slate-800"}>
                {headers.map((h, hIdx) => (
                  <th
                    key={hIdx}
                    className={`px-2.5 py-1.5 font-semibold whitespace-nowrap ${
                      isLight ? "text-slate-800" : "text-slate-200"
                    }`}
                  >
                    {renderInline(h, opts)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className={`divide-y ${isLight ? "divide-slate-200" : "divide-slate-800/70"}`}>
              {bodyRows.map((row, rIdx) => (
                <tr key={rIdx} className={isLight ? "hover:bg-slate-50" : "hover:bg-slate-900/45"}>
                  {headers.map((_, cIdx) => (
                    <td key={cIdx} className="px-2.5 py-1.5 align-top">
                      {renderInline(row[cIdx] ?? "", opts)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // Blockquote
    if (trimmed.startsWith(">")) {
      const quoteLines: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      blocks.push(
        <blockquote
          key={`bq-${i}`}
          className={`pl-3 py-1 my-1 border-l-2 rounded-r italic ${
            isLight
              ? "border-sky-500 bg-sky-50/70 text-slate-700"
              : "border-cyan-500/60 bg-slate-950/40 text-slate-300"
          }`}
        >
          {quoteLines.map((ql, qIdx) => (
            <div key={qIdx}>{renderInline(ql, opts)}</div>
          ))}
        </blockquote>
      );
      continue;
    }

    // Bullet / numbered / checklist group
    const listFirst = parseListLine(line);
    if (listFirst) {
      const listItems: Array<NonNullable<ReturnType<typeof parseListLine>> & { lineIndex: number }> = [];
      while (i < lines.length) {
        const parsed = parseListLine(lines[i]);
        if (!parsed) break;
        listItems.push({ ...parsed, lineIndex: i });
        i += 1;
      }
      blocks.push(
        <div key={`list-${i}`} className={isStage ? "space-y-1.5" : "space-y-1"}>
          {listItems.map((it, idx) => {
            const level = Math.min(3, Math.floor(it.indentSpaces / 2));
            const indentCls =
              level === 0 ? "pl-1" : level === 1 ? "pl-5" : level === 2 ? "pl-9" : "pl-12";
            const bulletChar = level > 0 ? "◦" : "•";
            if (it.checked !== undefined) {
              const isChecked = it.checked;
              return (
                <div key={idx} className={`flex items-start gap-2 ${indentCls}`}>
                  {onToggleCheckbox ? (
                    <button
                      type="button"
                      onClick={() => onToggleCheckbox(it.lineIndex, !isChecked)}
                      aria-label={isChecked ? "Mark item unchecked" : "Mark item checked"}
                      className={`mt-[2px] w-3.5 h-3.5 rounded-[4px] border flex items-center justify-center shrink-0 transition ${
                        isChecked
                          ? "border-cyan-400 bg-cyan-500/25 text-cyan-200"
                          : isLight
                          ? "border-slate-400 bg-white hover:border-sky-600"
                          : "border-slate-600 bg-slate-950/70 hover:border-cyan-400"
                      }`}
                    >
                      {isChecked ? <span className="text-[9px] leading-none font-bold">✓</span> : null}
                    </button>
                  ) : (
                    <span
                      className={`mt-[2px] w-3.5 h-3.5 rounded-[4px] border flex items-center justify-center shrink-0 ${
                        isChecked
                          ? "border-cyan-400/70 bg-cyan-500/20 text-cyan-200"
                          : isLight
                          ? "border-slate-400 bg-white"
                          : "border-slate-600 bg-slate-950/70"
                      }`}
                    >
                      {isChecked ? <span className="text-[9px] leading-none font-bold">✓</span> : null}
                    </span>
                  )}
                  <span
                    className={`flex-1 min-w-0 leading-relaxed ${
                      isChecked ? "line-through opacity-60" : ""
                    }`}
                  >
                    {renderInline(it.text, opts)}
                  </span>
                </div>
              );
            }
            return (
              <div key={idx} className={`flex items-start gap-2 ${indentCls}`}>
                <span
                  className={`shrink-0 select-none ${
                    it.kind === "ol"
                      ? `font-semibold ${isLight ? "text-sky-700" : "text-cyan-300/90"}`
                      : "opacity-75"
                  }`}
                >
                  {it.kind === "ol" ? it.marker : bulletChar}
                </span>
                <span className="flex-1 min-w-0 leading-relaxed">
                  {renderInline(it.text, opts)}
                </span>
              </div>
            );
          })}
        </div>
      );
      continue;
    }

    // Regular paragraph lines (join consecutive plain lines or preserve soft breaks cleanly)
    const paraLines: string[] = [];
    while (i < lines.length) {
      const cur = lines[i];
      const ct = cur.trim();
      if (
        !ct ||
        ct.startsWith("```") ||
        ct.startsWith(">") ||
        /^(?:-{3,}|\*{3,}|_{3,})$/.test(ct) ||
        /^(#{1,4})\s+/.test(ct) ||
        parseListLine(cur) ||
        (cur.includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
      ) {
        break;
      }
      paraLines.push(ct);
      i += 1;
    }
    if (paraLines.length > 0) {
      blocks.push(
        <p key={`p-${i}`} className="leading-relaxed">
          {paraLines.map((pl, pIdx) => (
            <React.Fragment key={pIdx}>
              {pIdx > 0 && <br />}
              {renderInline(pl, opts)}
            </React.Fragment>
          ))}
        </p>
      );
    }
  }

  return (
    <div className={isStage ? "space-y-2.5" : isCompact ? "space-y-1.5" : "space-y-2"}>
      {blocks}
    </div>
  );
};
