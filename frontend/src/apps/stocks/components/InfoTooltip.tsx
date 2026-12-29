import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { HelpCircle } from "lucide-react";
import { ALPHA_GLOSSARY } from "../glossary";

interface Props {
  term?: keyof typeof ALPHA_GLOSSARY | string;
  title?: string;
  summary?: string;
  ideal?: string;
  why?: string;
  children: React.ReactNode;
  showIcon?: boolean;
  className?: string;
}

export const InfoTooltip: React.FC<Props> = ({
  term,
  title,
  summary,
  ideal,
  why,
  children,
  showIcon = false,
  className = "",
}) => {
  const entry = term ? ALPHA_GLOSSARY[term] : undefined;
  const resolvedTitle = title || entry?.title || "";
  const resolvedSummary = summary || entry?.summary || "";
  const resolvedIdeal = ideal ?? entry?.ideal;
  const resolvedWhy = why ?? entry?.why;

  const triggerRef = useRef<HTMLSpanElement>(null);
  const [coords, setCoords] = useState<{
    left: number;
    top: number;
    placeBelow: boolean;
  } | null>(null);

  const openTip = useCallback(() => {
    if (!triggerRef.current || (!resolvedTitle && !resolvedSummary)) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const center = rect.left + rect.width / 2;
    const clampedLeft = Math.max(156, Math.min(window.innerWidth - 156, center));
    const placeBelow = rect.top < 170;
    setCoords({
      left: clampedLeft,
      top: placeBelow ? rect.bottom + 8 : rect.top - 8,
      placeBelow,
    });
  }, [resolvedTitle, resolvedSummary]);

  const closeTip = useCallback(() => {
    setCoords(null);
  }, []);

  useEffect(() => {
    if (!coords) return;
    const onScrollOrResize = () => setCoords(null);
    window.addEventListener("scroll", onScrollOrResize, true);
    window.addEventListener("resize", onScrollOrResize);
    return () => {
      window.removeEventListener("scroll", onScrollOrResize, true);
      window.removeEventListener("resize", onScrollOrResize);
    };
  }, [coords]);

  if (!resolvedTitle && !resolvedSummary) {
    return <span className={className}>{children}</span>;
  }

  return (
    <>
      <span
        ref={triggerRef}
        onMouseEnter={openTip}
        onMouseLeave={closeTip}
        onFocus={openTip}
        onBlur={closeTip}
        className={`inline-flex items-center gap-1 border-b border-dotted border-slate-500/70 hover:border-cyan-400 cursor-help transition-colors ${className}`}
      >
        {children}
        {showIcon && <HelpCircle className="w-3 h-3 text-slate-500 shrink-0" />}
      </span>

      {coords &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            style={{
              left: `${coords.left}px`,
              top: `${coords.top}px`,
              transform: coords.placeBelow
                ? "translate(-50%, 0)"
                : "translate(-50%, -100%)",
              backgroundColor: "#0b1222",
            }}
            className="fixed z-[120] pointer-events-none w-72 max-w-[90vw] rounded-xl bg-[#0b1222] border border-slate-600 shadow-[0_14px_40px_rgba(0,0,0,0.85)] p-3 text-left text-[11px] leading-relaxed text-slate-100"
          >
            {resolvedTitle && (
              <div className="font-semibold text-cyan-300 mb-1">{resolvedTitle}</div>
            )}
            {resolvedSummary && <div className="text-slate-100">{resolvedSummary}</div>}
            {resolvedIdeal && (
              <div className="mt-1.5 pt-1.5 border-t border-slate-800 text-[10.5px] text-emerald-300">
                <span className="font-semibold uppercase tracking-wide text-emerald-400 mr-1">
                  Target:
                </span>
                {resolvedIdeal}
              </div>
            )}
            {resolvedWhy && (
              <div className="mt-1 text-[10.5px] text-slate-300">
                <span className="font-semibold text-slate-200 mr-1">Why:</span>
                {resolvedWhy}
              </div>
            )}
          </div>,
          document.body
        )}
    </>
  );
};
