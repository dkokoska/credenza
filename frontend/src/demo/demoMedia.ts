const DEMO_PHOTO_THEMES: Array<{
  title: string;
  subtitle: string;
  skyTop: string;
  skyBot: string;
  ridge1: string;
  ridge2: string;
  accent: string;
  sunX: number;
  sunY: number;
}> = [
  {
    title: "Acadia Granite Overlook",
    subtitle: "ME • 35mm f/4",
    skyTop: "#091529",
    skyBot: "#1e3a5f",
    ridge1: "#0e2238",
    ridge2: "#07111e",
    accent: "#38bdf8",
    sunX: 520,
    sunY: 165,
  },
  {
    title: "Charles River Dusk",
    subtitle: "Boston • 50mm f/2",
    skyTop: "#1b1035",
    skyBot: "#5b2149",
    ridge1: "#18142c",
    ridge2: "#0b0f1f",
    accent: "#fb7185",
    sunX: 400,
    sunY: 220,
  },
  {
    title: "Highland Alpine Mist",
    subtitle: "WA • 24mm f/5.6",
    skyTop: "#0b1f24",
    skyBot: "#1f4e5f",
    ridge1: "#10323c",
    ridge2: "#081920",
    accent: "#34d399",
    sunX: 250,
    sunY: 150,
  },
  {
    title: "Solstice Canyon Light",
    subtitle: "UT • 70mm f/8",
    skyTop: "#271319",
    skyBot: "#853821",
    ridge1: "#3d1b18",
    ridge2: "#170b0d",
    accent: "#fbbf24",
    sunX: 590,
    sunY: 195,
  },
  {
    title: "Midnight Jazz Quartet",
    subtitle: "Chicago • 85mm f/1.8",
    skyTop: "#0d0f23",
    skyBot: "#2a1f4c",
    ridge1: "#181533",
    ridge2: "#090a18",
    accent: "#a78bfa",
    sunX: 360,
    sunY: 145,
  },
  {
    title: "Wrigley Ivy Morning",
    subtitle: "Chicago • 28mm f/4",
    skyTop: "#09212a",
    skyBot: "#17594a",
    ridge1: "#0d352d",
    ridge2: "#061816",
    accent: "#2dd4bf",
    sunX: 190,
    sunY: 170,
  },
  {
    title: "North Shore Lighthouse",
    subtitle: "MA • 40mm f/2.8",
    skyTop: "#0c1428",
    skyBot: "#243b6b",
    ridge1: "#132240",
    ridge2: "#081020",
    accent: "#60a5fa",
    sunX: 480,
    sunY: 155,
  },
  {
    title: "Espresso & Pour-Over Study",
    subtitle: "Studio • 50mm f/1.4",
    skyTop: "#1f1510",
    skyBot: "#5c341f",
    ridge1: "#311c12",
    ridge2: "#140b07",
    accent: "#f59e0b",
    sunX: 320,
    sunY: 185,
  },
];

function svgDataUrl(svg: string): string {
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}

export function getDemoPhotoUrl(id: number): string {
  const idx = Math.abs(Math.floor(id) - 1) % DEMO_PHOTO_THEMES.length;
  const t = DEMO_PHOTO_THEMES[idx];
  const gid = `g${idx}`;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 540" width="800" height="540">
    <defs>
      <linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${t.skyTop}"/>
        <stop offset="62%" stop-color="${t.skyBot}"/>
        <stop offset="100%" stop-color="${t.ridge2}"/>
      </linearGradient>
    </defs>
    <rect width="800" height="540" fill="url(#${gid})"/>
    <circle cx="${t.sunX}" cy="${t.sunY}" r="52" fill="${t.accent}" opacity="0.22"/>
    <circle cx="${t.sunX}" cy="${t.sunY}" r="26" fill="${t.accent}" opacity="0.72"/>
    <path d="M0 340 Q150 250 320 320 T640 285 T800 325 L800 540 L0 540 Z" fill="${t.ridge1}"/>
    <path d="M0 405 Q210 345 430 400 T800 370 L800 540 L0 540 Z" fill="${t.ridge2}"/>
    <rect x="24" y="458" width="280" height="56" rx="10" fill="#050914" opacity="0.72" stroke="${t.accent}" stroke-opacity="0.35"/>
    <text x="40" y="483" fill="#f1f5f9" font-family="system-ui,Segoe UI,sans-serif" font-size="16" font-weight="700">${t.title}</text>
    <text x="40" y="503" fill="#94a3b8" font-family="system-ui,Segoe UI,sans-serif" font-size="12">${t.subtitle}</text>
  </svg>`;
  return svgDataUrl(svg);
}

export function getDemoFaceThumbUrl(faceId: number): string {
  const palette = ["#38bdf8", "#a78bfa", "#34d399", "#fbbf24"];
  const labels = ["A", "M", "S", "D"];
  const idx = Math.abs(Math.floor(faceId) - 1) % palette.length;
  const color = palette[idx];
  const label = labels[idx];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="120" height="120">
    <rect width="120" height="120" rx="24" fill="#0f172a"/>
    <circle cx="60" cy="46" r="22" fill="${color}" fill-opacity="0.28" stroke="${color}" stroke-width="2"/>
    <path d="M24 106 C26 80 94 80 96 106" fill="${color}" fill-opacity="0.22" stroke="${color}" stroke-width="2"/>
    <text x="60" y="53" text-anchor="middle" fill="#f8fafc" font-family="system-ui,sans-serif" font-size="22" font-weight="700">${label}</text>
  </svg>`;
  return svgDataUrl(svg);
}

export function getDemoCardSvg(title: string, badge: string, accent = "#06b6d4"): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" width="640" height="360">
    <defs>
      <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="#09111f"/>
        <stop offset="100%" stop-color="#13223a"/>
      </linearGradient>
    </defs>
    <rect width="640" height="360" fill="url(#bg)"/>
    <circle cx="520" cy="75" r="110" fill="${accent}" opacity="0.14"/>
    <circle cx="110" cy="300" r="90" fill="${accent}" opacity="0.1"/>
    <rect x="28" y="28" width="132" height="28" rx="14" fill="${accent}" opacity="0.2" stroke="${accent}" stroke-opacity="0.5"/>
    <text x="94" y="47" text-anchor="middle" fill="#e2e8f0" font-family="system-ui,sans-serif" font-size="12" font-weight="700">${badge}</text>
    <text x="32" y="290" fill="#f8fafc" font-family="system-ui,sans-serif" font-size="26" font-weight="800">${title}</text>
    <text x="32" y="320" fill="#94a3b8" font-family="system-ui,sans-serif" font-size="13">Credenza Interactive Demo Sample Asset</text>
  </svg>`;
  return svgDataUrl(svg);
}

export function getDemoAtlasMapSvg(): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1000" width="1600" height="1000">
    <defs>
      <linearGradient id="sea" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="#07111e"/>
        <stop offset="100%" stop-color="#0c1d33"/>
      </linearGradient>
      <linearGradient id="land" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#192836"/>
        <stop offset="100%" stop-color="#101b27"/>
      </linearGradient>
    </defs>
    <rect width="1600" height="1000" fill="url(#sea)"/>
    <g stroke="#1e293b" stroke-width="1" opacity="0.55">
      <line x1="0" y1="200" x2="1600" y2="200"/>
      <line x1="0" y1="400" x2="1600" y2="400"/>
      <line x1="0" y1="600" x2="1600" y2="600"/>
      <line x1="0" y1="800" x2="1600" y2="800"/>
      <line x1="320" y1="0" x2="320" y2="1000"/>
      <line x1="640" y1="0" x2="640" y2="1000"/>
      <line x1="960" y1="0" x2="960" y2="1000"/>
      <line x1="1280" y1="0" x2="1280" y2="1000"/>
    </g>
    <path d="M180 260 C290 120 560 95 790 155 C1040 120 1290 175 1420 340 C1475 510 1390 770 1190 865 C940 935 610 895 385 835 C215 745 125 510 180 260 Z" fill="url(#land)" stroke="#38bdf8" stroke-opacity="0.35" stroke-width="3"/>
    <path d="M410 340 Q620 260 880 350 T1240 430" fill="none" stroke="#f59e0b" stroke-opacity="0.45" stroke-width="3" stroke-dasharray="10 8"/>
    <path d="M520 710 Q740 540 980 560 T1280 330" fill="none" stroke="#38bdf8" stroke-opacity="0.4" stroke-width="4"/>
    <path d="M580 240 L635 170 L690 240 M705 250 L765 160 L835 250 M850 265 L905 185 L960 265" fill="none" stroke="#64748b" stroke-width="3"/>
    <text x="510" y="295" fill="#94a3b8" font-family="system-ui,sans-serif" font-size="22" font-weight="700" letter-spacing="4">FROSTSPIRE PEAKS</text>
    <text x="880" y="510" fill="#cbd5e1" font-family="system-ui,sans-serif" font-size="24" font-weight="700" letter-spacing="5">HEARTLAND BASIN</text>
    <text x="360" y="685" fill="#7dd3fc" font-family="system-ui,sans-serif" font-size="18" font-weight="600" letter-spacing="3">STARFALL HARBOR</text>
    <text x="1080" y="760" fill="#fcd34d" font-family="system-ui,sans-serif" font-size="18" font-weight="600" letter-spacing="3">ASHEN CITADEL</text>
  </svg>`;
  return svgDataUrl(svg);
}
