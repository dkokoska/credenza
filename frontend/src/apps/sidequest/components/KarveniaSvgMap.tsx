import React, { useEffect, useState } from "react";

interface Props {
  mapMode: string;
  mapImageUrl?: string;
  worldName?: string;
  regions?: string[];
}

export const KarveniaSvgMap: React.FC<Props> = ({
  mapMode,
  mapImageUrl,
  worldName = "World Map",
  regions = [],
}) => {
  const [imgError, setImgError] = useState(false);

  useEffect(() => {
    setImgError(false);
  }, [mapImageUrl, mapMode]);

  if (mapMode === "custom_image" && mapImageUrl && !imgError) {
    return (
      <img
        src={mapImageUrl}
        alt={`${worldName} map`}
        draggable={false}
        onError={() => setImgError(true)}
        className="w-full h-full object-contain select-none pointer-events-none bg-[#0b1019]"
      />
    );
  }

  const showFallbackWarn = mapMode === "custom_image" && imgError;

  if (mapMode !== "bellwright_svg" && worldName.toLowerCase() !== "karvenia") {
    return (
      <div className="relative w-full h-full">
        {showFallbackWarn && (
          <div className="absolute top-3 left-1/2 -translate-x-1/2 z-30 px-3 py-1 rounded-full bg-amber-500/90 text-slate-950 text-[11px] font-bold shadow">
            Custom map image failed to load — showing built-in map
          </div>
        )}
        <svg
          viewBox="0 0 1000 1000"
          className="w-full h-full select-none pointer-events-none"
          xmlns="http://www.w3.org/2000/svg"
        >
        <defs>
          <radialGradient id="sqGridGlow" cx="50%" cy="50%" r="55%">
            <stop offset="0%" stopColor="#1f2937" />
            <stop offset="100%" stopColor="#0f151e" />
          </radialGradient>
        </defs>
        <rect width="1000" height="1000" fill="url(#sqGridGlow)" />
        {[100, 200, 300, 400, 500, 600, 700, 800, 900].map((v) => (
          <g key={v}>
            <line x1={v} y1={0} x2={v} y2={1000} stroke="#334155" strokeOpacity={v === 500 ? 0.45 : 0.2} strokeDasharray={v === 500 ? "6 4" : undefined} />
            <line x1={0} y1={v} x2={1000} y2={v} stroke="#334155" strokeOpacity={v === 500 ? 0.45 : 0.2} strokeDasharray={v === 500 ? "6 4" : undefined} />
          </g>
        ))}
        <circle cx="500" cy="500" r="360" fill="none" stroke="#d97706" strokeOpacity="0.16" strokeWidth="2" strokeDasharray="8 8" />
        <circle cx="500" cy="500" r="190" fill="none" stroke="#d97706" strokeOpacity="0.14" strokeWidth="1.5" />
        <text x="500" y="70" textAnchor="middle" fill="#fbbf24" fillOpacity="0.35" fontSize="22" fontWeight="700" letterSpacing="6">
          {worldName.toUpperCase()}
        </text>
        {regions.slice(0, 4).map((reg, idx) => {
          const coords = [
            [270, 270],
            [730, 270],
            [270, 740],
            [730, 740],
          ][idx];
          return (
            <text
              key={reg}
              x={coords[0]}
              y={coords[1]}
              textAnchor="middle"
              fill="#cbd5e1"
              fillOpacity="0.22"
              fontSize="16"
              fontWeight="600"
              letterSpacing="2"
            >
              {reg.toUpperCase()}
            </text>
          );
        })}
      </svg>
      </div>
    );
  }

  return (
    <div className="relative w-full h-full">
      {showFallbackWarn && (
        <div className="absolute top-3 left-1/2 -translate-x-1/2 z-30 px-3 py-1 rounded-full bg-amber-500/90 text-slate-950 text-[11px] font-bold shadow">
          Custom map image failed to load — showing built-in map
        </div>
      )}
      <svg
        viewBox="0 0 1000 1000"
        className="w-full h-full select-none pointer-events-none"
        xmlns="http://www.w3.org/2000/svg"
      >
      <defs>
        <linearGradient id="bwSea" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#0f1722" />
          <stop offset="100%" stopColor="#0c121a" />
        </linearGradient>
        <radialGradient id="bwLand" cx="48%" cy="50%" r="55%">
          <stop offset="0%" stopColor="#262c22" />
          <stop offset="65%" stopColor="#1d221b" />
          <stop offset="100%" stopColor="#161a15" />
        </radialGradient>
        <linearGradient id="bwHighland" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#35392d" />
          <stop offset="100%" stopColor="#252920" />
        </linearGradient>
      </defs>

      {/* Deep coastal water */}
      <rect width="1000" height="1000" fill="url(#bwSea)" />

      {/* Main Karvenia landmass */}
      <path
        d="M 140 245 Q 200 130 375 110 Q 575 95 765 135 Q 905 170 915 310 Q 920 495 885 690 Q 860 850 710 885 Q 530 910 355 860 Q 195 815 135 675 Q 95 470 140 245 Z"
        fill="url(#bwLand)"
        stroke="#4b5240"
        strokeWidth="3"
      />

      {/* Northern Highlands Elevation */}
      <path
        d="M 185 265 Q 245 160 400 145 Q 560 135 660 185 Q 690 280 570 330 Q 410 345 270 345 Q 175 330 185 265 Z"
        fill="url(#bwHighland)"
        fillOpacity="0.85"
        stroke="#57534e"
        strokeOpacity="0.45"
        strokeWidth="1.5"
      />

      {/* Southern Peat Marsh */}
      <path
        d="M 555 685 Q 685 650 820 695 Q 845 795 755 855 Q 610 875 540 805 Q 505 745 555 685 Z"
        fill="#192522"
        fillOpacity="0.85"
        stroke="#2f4f4f"
        strokeOpacity="0.5"
        strokeDasharray="6 4"
      />

      {/* Brigand Frontier Plateau */}
      <path
        d="M 700 175 Q 845 165 885 265 Q 875 390 770 400 Q 675 375 680 260 Z"
        fill="#2c1d1c"
        fillOpacity="0.7"
        stroke="#7f1d1d"
        strokeOpacity="0.5"
        strokeWidth="1.5"
      />

      {/* Topographic Contours */}
      <ellipse cx="410" cy="585" rx="220" ry="170" fill="none" stroke="#a8a29e" strokeOpacity="0.08" strokeWidth="1" />
      <ellipse cx="430" cy="235" rx="150" ry="70" fill="none" stroke="#d6d3d1" strokeOpacity="0.1" strokeWidth="1" />

      {/* Crimson River & Southern Fork */}
      <path
        d="M 135 425 Q 285 450 420 480 Q 535 505 635 440 Q 745 385 895 435"
        fill="none"
        stroke="#1e3a5f"
        strokeWidth="16"
        strokeLinecap="round"
        strokeOpacity="0.85"
      />
      <path
        d="M 135 425 Q 285 450 420 480 Q 535 505 635 440 Q 745 385 895 435"
        fill="none"
        stroke="#38bdf8"
        strokeWidth="2.5"
        strokeOpacity="0.35"
      />
      <path
        d="M 455 485 Q 485 570 435 660 Q 405 745 450 865"
        fill="none"
        stroke="#1e3a5f"
        strokeWidth="9"
        strokeLinecap="round"
        strokeOpacity="0.75"
      />

      {/* Trade Roads */}
      <g stroke="#d6b372" strokeOpacity="0.28" strokeWidth="2.2" strokeDasharray="7 6" fill="none">
        <path d="M 300 560 Q 355 605 415 645 Q 475 620 535 595" />
        <path d="M 415 645 Q 500 535 585 430" />
        <path d="M 535 595 Q 625 670 710 745" />
        <path d="M 300 560 Q 260 420 240 290 Q 375 245 520 225" />
        <path d="M 585 430 Q 555 325 520 225" />
        <path d="M 585 430 Q 715 320 825 220" />
      </g>

      {/* Coordinate grid */}
      {[200, 400, 600, 800].map((v) => (
        <g key={v} opacity="0.1">
          <line x1={v} y1={0} x2={v} y2={1000} stroke="#e7e5e4" strokeDasharray="3 6" />
          <line x1={0} y1={v} x2={1000} y2={v} stroke="#e7e5e4" strokeDasharray="3 6" />
        </g>
      ))}

      {/* Region typography */}
      <text x="370" y="685" textAnchor="middle" fill="#e7d3a3" fillOpacity="0.22" fontSize="20" fontWeight="700" letterSpacing="5">
        LOWLANDS
      </text>
      <text x="530" y="405" textAnchor="middle" fill="#bae6fd" fillOpacity="0.22" fontSize="16" fontWeight="700" letterSpacing="4">
        CRIMSON RIVER
      </text>
      <text x="395" y="185" textAnchor="middle" fill="#e7d3a3" fillOpacity="0.24" fontSize="18" fontWeight="700" letterSpacing="4">
        NORTHERN HIGHLANDS
      </text>
      <text x="640" y="560" textAnchor="middle" fill="#bbf7d0" fillOpacity="0.2" fontSize="16" fontWeight="700" letterSpacing="3">
        EASTERN WOODLANDS
      </text>
      <text x="690" y="830" textAnchor="middle" fill="#99f6e4" fillOpacity="0.22" fontSize="16" fontWeight="700" letterSpacing="3">
        SOUTHERN MARSH
      </text>
      <text x="790" y="175" textAnchor="middle" fill="#fecaca" fillOpacity="0.25" fontSize="15" fontWeight="700" letterSpacing="3">
        BRIGAND FRONTIER
      </text>

      {/* Decorative Compass Rose (bottom-left) */}
      <g transform="translate(88, 905)" opacity="0.55">
        <circle cx="0" cy="0" r="34" fill="#0f151d" stroke="#d97706" strokeOpacity="0.5" strokeWidth="1.5" />
        <polygon points="0,-28 6,-6 0,-11 -6,-6" fill="#fbbf24" />
        <polygon points="0,28 6,6 0,11 -6,6" fill="#94a3b8" />
        <polygon points="28,0 6,6 11,0 6,-6" fill="#94a3b8" />
        <polygon points="-28,0 -6,6 -11,0 -6,-6" fill="#94a3b8" />
        <text x="0" y="-39" textAnchor="middle" fill="#fbbf24" fontSize="11" fontWeight="700">
          N
        </text>
      </g>
    </svg>
    </div>
  );
};
