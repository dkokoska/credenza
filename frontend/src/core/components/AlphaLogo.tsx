import React, { useId } from "react";

interface AlphaLogoProps {
  size?: number;
  badge?: boolean;
  className?: string;
}

/** Electric Cobalt Split Prism brand mark for Standalone Alpha surfaces. */
export const AlphaLogo: React.FC<AlphaLogoProps> = ({
  size = 28,
  badge = true,
  className = "",
}) => {
  const rawId = useId();
  const idPrefix = `alpha-${rawId.replace(/[^a-zA-Z0-9_-]/g, "")}`;

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 64 64"
      width={size}
      height={size}
      fill="none"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={`${idPrefix}-bdg`} x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#334155" stopOpacity="0.95" />
          <stop offset="55%" stopColor="#1e293b" stopOpacity="0.85" />
          <stop offset="100%" stopColor="#1d4ed8" stopOpacity="0.78" />
        </linearGradient>
        <linearGradient id={`${idPrefix}-left`} x1="10" y1="53" x2="30" y2="12" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#475569" />
          <stop offset="100%" stopColor="#cbd5e1" />
        </linearGradient>
        <linearGradient id={`${idPrefix}-right`} x1="33" y1="10" x2="54" y2="53" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#38bdf8" />
          <stop offset="55%" stopColor="#3b82f6" />
          <stop offset="100%" stopColor="#1d4ed8" />
        </linearGradient>
        <linearGradient id={`${idPrefix}-core`} x1="23" y1="53" x2="36" y2="34" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#22d3ee" />
          <stop offset="100%" stopColor="#cffafe" />
        </linearGradient>
      </defs>
      {badge && (
        <rect
          x="1.5"
          y="1.5"
          width="61"
          height="61"
          rx="15"
          fill="#080d18"
          stroke={`url(#${idPrefix}-bdg)`}
          strokeWidth="1.5"
        />
      )}
      <polygon points="10,53 29.8,13 29.8,29.5 19.6,53" fill={`url(#${idPrefix}-left)`} />
      <polyline
        points="10,53 29.8,13"
        fill="none"
        stroke="rgba(255,255,255,0.34)"
        strokeWidth="1.2"
      />
      <polygon points="33.4,9.5 54,53 41.2,53 33.4,33.5" fill={`url(#${idPrefix}-right)`} />
      <polyline
        points="33.4,9.5 54,53"
        fill="none"
        stroke="rgba(255,255,255,0.3)"
        strokeWidth="1.15"
      />
      <polygon points="22.8,53 31.6,34.5 39.2,53 31.6,47.2" fill={`url(#${idPrefix}-core)`} />
      <polyline
        points="22.8,53 31.6,34.5 39.2,53"
        fill="none"
        stroke="rgba(255,255,255,0.28)"
        strokeWidth="1"
      />
    </svg>
  );
};
