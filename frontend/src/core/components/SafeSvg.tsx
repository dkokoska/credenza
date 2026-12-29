import React, { useMemo } from "react";

const BLOCKED_TAGS = new Set(["script", "foreignobject", "iframe", "object", "embed", "style"]);

function sanitizeSvgMarkup(raw: string): string {
  const input = (raw || "").trim();
  if (!input || typeof DOMParser === "undefined" || typeof XMLSerializer === "undefined") {
    return "";
  }
  try {
    const parser = new DOMParser();
    const doc = parser.parseFromString(input, "image/svg+xml");
    if (doc.querySelector("parsererror")) {
      return "";
    }
    const root = doc.documentElement;
    if (!root || root.tagName.toLowerCase() !== "svg") {
      return "";
    }

    const walk = (el: Element) => {
      const children = Array.from(el.children);
      for (const child of children) {
        const tag = child.tagName.toLowerCase();
        if (BLOCKED_TAGS.has(tag)) {
          child.remove();
          continue;
        }
        walk(child);
      }

      for (const attr of Array.from(el.attributes)) {
        const name = attr.name.toLowerCase();
        const val = (attr.value || "").trim().toLowerCase();
        if (name.startsWith("on")) {
          el.removeAttribute(attr.name);
        } else if (
          (name === "href" || name === "xlink:href" || name === "src") &&
          (val.startsWith("javascript:") || val.startsWith("vbscript:") || val.startsWith("data:text/html"))
        ) {
          el.removeAttribute(attr.name);
        }
      }
    };

    walk(root);
    return new XMLSerializer().serializeToString(root);
  } catch {
    return "";
  }
}

interface SafeSvgProps {
  svg: string;
  className?: string;
}

export const SafeSvg: React.FC<SafeSvgProps> = ({ svg, className }) => {
  const cleanSvg = useMemo(() => sanitizeSvgMarkup(svg), [svg]);
  if (!cleanSvg) return null;
  return <div className={className} dangerouslySetInnerHTML={{ __html: cleanSvg }} />;
};
