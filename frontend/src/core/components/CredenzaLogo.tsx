import React from "react";

interface CredenzaLogoProps {
  size?: number;
  badge?: boolean;
  className?: string;
}

/** Heirloom Brass Stacked Signal brand mark for Credenza UI surfaces. */
export const CredenzaLogo: React.FC<CredenzaLogoProps> = ({
  size = 20,
  badge = false,
  className = "",
}) => (
  <svg
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 64 64"
    width={size}
    height={size}
    className={className}
    aria-hidden="true"
  >
    {badge && (
      <rect
        x="1"
        y="1"
        width="62"
        height="62"
        rx="14"
        fill="#080d18"
        stroke="#1e293b"
        strokeWidth="1.5"
      />
    )}
    <polygon points="10,16 16,10 54,10 54,23 10,23" fill="#e5c17b" />
    <polyline
      points="10,16 16,10 54,10"
      fill="none"
      stroke="rgba(255,255,255,0.28)"
      strokeWidth="1.2"
    />
    <line
      x1="10"
      y1="22.5"
      x2="54"
      y2="22.5"
      stroke="rgba(0,0,0,0.28)"
      strokeWidth="1.2"
    />
    <rect x="10" y="26" width="13" height="13" fill="#94a3b8" />
    <polyline
      points="10,39 10,26 23,26"
      fill="none"
      stroke="rgba(255,255,255,0.25)"
      strokeWidth="1.1"
    />
    <polyline
      points="23,26 23,39 10,39"
      fill="none"
      stroke="rgba(0,0,0,0.25)"
      strokeWidth="1.1"
    />
    <polygon points="10,42 43,42 43,55 16,55 10,49" fill="#94a3b8" />
    <polyline
      points="10,42 43,42"
      fill="none"
      stroke="rgba(255,255,255,0.25)"
      strokeWidth="1.1"
    />
    <polyline
      points="43,42 43,55 16,55 10,49"
      fill="none"
      stroke="rgba(0,0,0,0.25)"
      strokeWidth="1.1"
    />
    <rect x="46" y="42" width="8" height="13" fill="#ea580c" />
    <polyline
      points="46,55 46,42 54,42"
      fill="none"
      stroke="rgba(255,255,255,0.28)"
      strokeWidth="1.1"
    />
    <polyline
      points="54,42 54,55 46,55"
      fill="none"
      stroke="rgba(0,0,0,0.25)"
      strokeWidth="1.1"
    />
  </svg>
);
