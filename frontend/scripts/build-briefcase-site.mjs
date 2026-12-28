#!/usr/bin/env node
/**
 * Build static landing page + /demo/ interactive SPA for https://intelbriefs.com
 * Output: frontend/dist-briefcase-site/
 */

import { execSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FE_DIR = path.resolve(__dirname, "..");
const REPO_ROOT = path.resolve(FE_DIR, "..");
const OUT_DIR = path.join(FE_DIR, "dist-briefcase-site");
const DEMO_OUT = path.join(OUT_DIR, "demo");

const pkg = JSON.parse(readFileSync(path.join(FE_DIR, "package.json"), "utf8"));
let appVersion = pkg.name === "credenza-frontend" ? "v1.2.0" : `v${pkg.version || "1.2.0"}`;
try {
  const tag = execSync("git describe --tags --abbrev=0", {
    cwd: REPO_ROOT,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "ignore"],
  }).trim();
  if (tag && pkg.name !== "credenza-frontend") {
    appVersion = tag;
  }
} catch {
  // fall back to package.json version
}

rmSync(OUT_DIR, { recursive: true, force: true });
mkdirSync(OUT_DIR, { recursive: true });

console.log("[build-briefcase-site] Building /demo/ SPA...");
execSync("npx tsc && npx vite build --config vite.briefcase.demo.config.ts", {
  cwd: FE_DIR,
  stdio: "inherit",
  env: {
    ...process.env,
    VITE_DEMO_BASE: "/demo/",
    VITE_DEMO_OUT_DIR: "dist-briefcase-site/demo",
  },
});

const screenshotCandidates = [
  path.join(REPO_ROOT, "docs", "screenshots", "briefcase"),
  path.join(REPO_ROOT, "docs", "screenshots"),
];
const screenshotsSrc = screenshotCandidates.find((d) =>
  existsSync(path.join(d, "01-briefcase-map.png"))
);
if (!screenshotsSrc) {
  throw new Error("Could not locate Briefcase screenshots (01-briefcase-map.png).");
}

const SCREENSHOTS = [
  "01-briefcase-map.png",
  "02-briefcase-desk.png",
  "03-briefcase-dossiers.png",
  "04-briefcase-theaters.png",
  "05-briefcase-homeland.png",
];
const outShots = path.join(OUT_DIR, "screenshots");
mkdirSync(outShots, { recursive: true });
for (const name of SCREENSHOTS) {
  const src = path.join(screenshotsSrc, name);
  if (existsSync(src)) {
    cpSync(src, path.join(outShots, name));
  }
}
cpSync(path.join(screenshotsSrc, "01-briefcase-map.png"), path.join(OUT_DIR, "og-briefcase.png"));

const PUBLIC_ASSETS = [
  "briefcase-favicon.svg",
  "briefcase-icon-192.png",
  "briefcase-icon-512.png",
  "briefcase-apple-touch-icon.png",
];
for (const asset of PUBLIC_ASSETS) {
  const src = path.join(FE_DIR, "public", asset);
  if (existsSync(src)) {
    cpSync(src, path.join(OUT_DIR, asset));
  }
}

const snapshotCandidates = [
  path.join(FE_DIR, "public", "briefcase-public-snapshot.json"),
  path.join(FE_DIR, "public", "public-snapshot.json"),
];
const snapshotSrc = snapshotCandidates.find((p) => existsSync(p));
if (snapshotSrc) {
  cpSync(snapshotSrc, path.join(OUT_DIR, "public-snapshot.json"));
  mkdirSync(DEMO_OUT, { recursive: true });
  cpSync(snapshotSrc, path.join(DEMO_OUT, "public-snapshot.json"));
} else {
  console.warn("[build-briefcase-site] Warning: no public snapshot JSON found; landing page & demo will fall back gracefully.");
}

writeFileSync(
  path.join(OUT_DIR, "robots.txt"),
  "User-agent: *\nAllow: /\n\nSitemap: https://intelbriefs.com/sitemap.xml\n",
  "utf8"
);

writeFileSync(
  path.join(OUT_DIR, "sitemap.xml"),
  `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://intelbriefs.com/</loc>
    <changefreq>hourly</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>https://intelbriefs.com/demo/</loc>
    <changefreq>hourly</changefreq>
    <priority>0.9</priority>
  </url>
</urlset>
`,
  "utf8"
);

const indexHtml = `<!doctype html>
<html lang="en" class="dark">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
    <title>IntelBriefs — Live OSINT Terminal &amp; Briefcase Briefing Platform</title>
    <meta
      name="description"
      content="Self-hostable open-source OSINT &amp; geopolitical situational-awareness terminal. Live public telemetry pulse, active theaters, investigation dossiers, and local-first AI."
    />
    <link rel="canonical" href="https://intelbriefs.com/" />
    <meta name="theme-color" content="#060a13" />
    <meta property="og:type" content="website" />
    <meta property="og:site_name" content="IntelBriefs" />
    <meta property="og:title" content="IntelBriefs — Global OSINT &amp; Situational-Awareness Terminal" />
    <meta
      property="og:description"
      content="Track global theaters, seismic/space hazards, prediction markets, and official advisories. Explore the live browser terminal or self-host Briefcase with Docker."
    />
    <meta property="og:url" content="https://intelbriefs.com/" />
    <meta property="og:image" content="https://intelbriefs.com/og-briefcase.png" />
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="IntelBriefs — Global OSINT Terminal" />
    <meta
      name="twitter:description"
      content="Live public OSINT telemetry + open-source Docker-native Briefcase terminal."
    />
    <meta name="twitter:image" content="https://intelbriefs.com/og-briefcase.png" />
    <link rel="icon" type="image/svg+xml" href="/briefcase-favicon.svg" />
    <link rel="alternate icon" type="image/png" sizes="192x192" href="/briefcase-icon-192.png" />
    <link rel="apple-touch-icon" href="/briefcase-apple-touch-icon.png" />
    <style>
      :root {
        --bg: #050912;
        --bg-soft: #0a1222;
        --card: #0d1629;
        --border: rgba(148, 163, 184, 0.16);
        --border-strong: rgba(56, 189, 248, 0.35);
        --text: #e2e8f0;
        --muted: #94a3b8;
        --dim: #64748b;
        --accent: #38bdf8;
        --emerald: #34d399;
        --amber: #fbbf24;
        --rose: #fb7185;
      }
      * { box-sizing: border-box; }
      html, body {
        margin: 0;
        padding: 0;
        background: radial-gradient(circle at 18% -10%, rgba(14, 165, 233, 0.14), transparent 44%),
                    radial-gradient(circle at 86% 4%, rgba(16, 185, 129, 0.08), transparent 36%),
                    var(--bg);
        color: var(--text);
        font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        line-height: 1.5;
        -webkit-font-smoothing: antialiased;
      }
      a { color: inherit; text-decoration: none; }
      code, pre { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }
      .wrap { max-width: 1180px; margin: 0 auto; padding: 0 20px; }
      header {
        position: sticky; top: 0; z-index: 30;
        backdrop-filter: blur(12px);
        background: rgba(5, 9, 18, 0.82);
        border-bottom: 1px solid var(--border);
      }
      .nav {
        display: flex; align-items: center; justify-content: space-between;
        gap: 16px; min-height: 62px;
      }
      .brand { display: flex; align-items: center; gap: 10px; font-weight: 700; letter-spacing: -0.02em; font-size: 16px; }
      .brand img { width: 28px; height: 28px; border-radius: 7px; }
      .pill {
        font-family: ui-monospace, monospace; font-size: 10px; font-weight: 600;
        padding: 2px 7px; border-radius: 999px;
        background: rgba(56, 189, 248, 0.12); color: var(--accent);
        border: 1px solid rgba(56, 189, 248, 0.3);
      }
      .nav-links { display: flex; align-items: center; gap: 18px; font-size: 13px; color: var(--muted); }
      .nav-links a:hover { color: #fff; }
      .btn {
        display: inline-flex; align-items: center; justify-content: center; gap: 8px;
        padding: 10px 18px; border-radius: 10px; font-size: 14px; font-weight: 600;
        border: 1px solid transparent; cursor: pointer; transition: 150ms ease;
      }
      .btn-sm { padding: 7px 13px; font-size: 13px; border-radius: 8px; }
      .btn-primary {
        background: linear-gradient(135deg, #0ea5e9, #0284c7);
        color: #f8fafc;
        box-shadow: 0 8px 28px rgba(14, 165, 233, 0.28);
      }
      .btn-primary:hover { filter: brightness(1.08); transform: translateY(-1px); }
      .btn-ghost {
        background: rgba(15, 23, 42, 0.72);
        border-color: var(--border);
        color: var(--text);
      }
      .btn-ghost:hover { border-color: var(--border-strong); background: rgba(30, 41, 59, 0.75); }
      .hero { padding: 62px 0 40px; text-align: center; }
      .eyebrow {
        display: inline-flex; align-items: center; gap: 8px;
        padding: 5px 12px; border-radius: 999px; font-size: 11px; font-weight: 600;
        letter-spacing: 0.04em; text-transform: uppercase;
        background: rgba(16, 185, 129, 0.12); color: var(--emerald);
        border: 1px solid rgba(16, 185, 129, 0.3);
        margin-bottom: 18px;
      }
      .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--emerald); box-shadow: 0 0 10px var(--emerald); }
      h1 {
        margin: 0 auto 16px; max-width: 820px;
        font-size: clamp(32px, 5vw, 52px); line-height: 1.08;
        letter-spacing: -0.03em; font-weight: 800;
      }
      .subhead {
        margin: 0 auto 28px; max-width: 680px;
        color: var(--muted); font-size: clamp(15px, 2vw, 18px);
      }
      .cta-row { display: flex; flex-wrap: wrap; gap: 12px; justify-content: center; }
      section { padding: 34px 0; }
      .sec-head {
        display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between;
        gap: 12px; margin-bottom: 16px;
      }
      .sec-head h2 { margin: 0; font-size: 22px; letter-spacing: -0.02em; }
      .sec-head p { margin: 2px 0 0; color: var(--muted); font-size: 13px; }
      .kpi-strip {
        display: grid; grid-template-columns: repeat(6, minmax(0, 1fr));
        gap: 10px; margin-bottom: 16px;
      }
      .kpi {
        background: var(--card); border: 1px solid var(--border);
        border-radius: 12px; padding: 12px 14px;
      }
      .kpi-label { font-size: 10px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--dim); font-weight: 700; }
      .kpi-val { font-size: 18px; font-weight: 700; margin-top: 3px; letter-spacing: -0.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      .kpi-sub { font-size: 11px; color: var(--muted); margin-top: 1px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      .feed-grid {
        display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 12px;
      }
      .dispatch {
        display: flex; flex-direction: column; justify-content: space-between;
        background: var(--card); border: 1px solid var(--border);
        border-radius: 12px; padding: 14px 16px; transition: 150ms ease;
      }
      .dispatch:hover { border-color: var(--border-strong); transform: translateY(-1px); }
      .dispatch-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 8px; }
      .badge {
        font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em;
        padding: 2px 7px; border-radius: 999px; border: 1px solid var(--border); color: var(--muted);
      }
      .sev-critical { color: #fda4af; border-color: rgba(244, 63, 94, 0.45); background: rgba(244, 63, 94, 0.14); }
      .sev-high { color: #fdba74; border-color: rgba(249, 115, 22, 0.4); background: rgba(249, 115, 22, 0.14); }
      .sev-elevated { color: #fde68a; border-color: rgba(245, 158, 11, 0.35); background: rgba(245, 158, 11, 0.12); }
      .dispatch-title { font-size: 14px; font-weight: 600; color: #f1f5f9; line-height: 1.38; margin: 0 0 8px; }
      .dispatch-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 11px; color: var(--dim); }
      .tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
      .tab {
        padding: 7px 13px; border-radius: 9px; font-size: 13px; font-weight: 600;
        background: var(--card); border: 1px solid var(--border); color: var(--muted);
        cursor: pointer; transition: 150ms ease;
      }
      .tab:hover { color: #fff; border-color: var(--border-strong); }
      .tab.active { background: rgba(14, 165, 233, 0.16); color: #7dd3fc; border-color: rgba(56, 189, 248, 0.5); }
      .shot-frame {
        background: var(--bg-soft); border: 1px solid var(--border);
        border-radius: 16px; overflow: hidden;
        box-shadow: 0 24px 60px rgba(0, 0, 0, 0.48);
      }
      .shot-frame img { width: 100%; height: auto; display: block; }
      .shot-bar {
        display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
        padding: 12px 16px; border-top: 1px solid var(--border); background: #080f1d;
        font-size: 13px; color: var(--muted);
      }
      .pillars { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
      .pillar { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px; }
      .pillar h3 { margin: 0 0 6px; font-size: 14px; color: #f8fafc; }
      .pillar p { margin: 0; font-size: 13px; color: var(--muted); }
      .quick-box {
        background: linear-gradient(135deg, rgba(14, 27, 51, 0.9), rgba(8, 15, 29, 0.95));
        border: 1px solid var(--border-strong); border-radius: 16px; padding: 22px;
      }
      .cmd-row {
        display: flex; align-items: center; gap: 10px;
        background: #030712; border: 1px solid var(--border); border-radius: 10px;
        padding: 12px 14px; overflow-x: auto; margin-top: 12px;
      }
      .cmd-row code { font-size: 12.5px; color: #7dd3fc; white-space: nowrap; flex: 1; }
      footer {
        margin-top: 40px; padding: 28px 0 42px;
        border-top: 1px solid var(--border); color: var(--dim); font-size: 12px;
      }
      .foot-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
      .foot-links { display: flex; flex-wrap: wrap; gap: 16px; }
      .foot-links a:hover { color: #e2e8f0; }
      @media (max-width: 980px) {
        .kpi-strip { grid-template-columns: repeat(3, minmax(0, 1fr)); }
        .feed-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .pillars { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      }
      @media (max-width: 640px) {
        .nav-links { display: none; }
        .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .feed-grid, .pillars { grid-template-columns: 1fr; }
        .hero { padding-top: 40px; }
      }
    </style>
    <script defer src="/_vercel/insights/script.js"></script>
  </head>
  <body>
    <header>
      <div class="wrap nav">
        <a class="brand" href="/">
          <img src="/briefcase-favicon.svg" alt="IntelBriefs logo" />
          <span>IntelBriefs</span>
          <span class="pill">${appVersion}</span>
        </a>
        <nav class="nav-links" aria-label="Primary">
          <a href="#live-feed">Live Feed</a>
          <a href="#showcase">Views</a>
          <a href="#quickstart">Self-Host</a>
          <a href="https://github.com/dkokoska/briefcase" target="_blank" rel="noopener noreferrer">GitHub</a>
        </nav>
        <a class="btn btn-primary btn-sm" href="/demo/">Launch Terminal →</a>
      </div>
    </header>

    <main class="wrap">
      <div class="hero">
        <div class="eyebrow"><span class="dot"></span> Public OSINT Snapshot + Open-Source Terminal</div>
        <h1>Situational awareness without the noise or cloud lock-in.</h1>
        <p class="subhead">
          Track active theaters, seismic &amp; space-weather hazards, prediction markets, and official advisories in a dark-first OSINT workbench. Browse the live public terminal now or self-host Briefcase in one Docker command.
        </p>
        <div class="cta-row">
          <a class="btn btn-primary" href="/demo/">Launch Interactive Terminal →</a>
          <a class="btn btn-ghost" href="#quickstart">Docker Quickstart</a>
        </div>
      </div>

      <section id="live-feed">
        <div class="sec-head">
          <div>
            <h2>Live Public OSINT Pulse</h2>
            <p id="pulse-subtitle">Loading sanitized public snapshot…</p>
          </div>
          <a class="btn btn-ghost btn-sm" href="/demo/#/sitroom/news">Explore Full Wire &amp; Map →</a>
        </div>
        <div class="kpi-strip">
          <div class="kpi">
            <div class="kpi-label">Snapshot Updated</div>
            <div class="kpi-val" id="kpi-updated">—</div>
            <div class="kpi-sub" id="kpi-updated-sub">Atlas public feed</div>
          </div>
          <div class="kpi">
            <div class="kpi-label">Active Theaters</div>
            <div class="kpi-val" id="kpi-theaters">—</div>
            <div class="kpi-sub" id="kpi-theaters-sub">Escalation scored</div>
          </div>
          <div class="kpi">
            <div class="kpi-label">Physical Hazards</div>
            <div class="kpi-val" id="kpi-hazards">—</div>
            <div class="kpi-sub">USGS M4.5+ &amp; EONET</div>
          </div>
          <div class="kpi">
            <div class="kpi-label">Space Weather</div>
            <div class="kpi-val" id="kpi-space">—</div>
            <div class="kpi-sub" id="kpi-space-sub">NOAA SWPC</div>
          </div>
          <div class="kpi">
            <div class="kpi-label">Energy / Hedge</div>
            <div class="kpi-val" id="kpi-proxy">—</div>
            <div class="kpi-sub" id="kpi-proxy-sub">Market proxy</div>
          </div>
          <div class="kpi">
            <div class="kpi-label">Top Event Odds</div>
            <div class="kpi-val" id="kpi-market">—</div>
            <div class="kpi-sub" id="kpi-market-sub">Prediction market</div>
          </div>
        </div>
        <div class="feed-grid" id="dispatch-grid" aria-live="polite"></div>
      </section>

      <section id="showcase">
        <div class="sec-head">
          <div>
            <h2>Inside the Briefcase Terminal</h2>
            <p>Jump straight into any workspace view inside the live browser demo.</p>
          </div>
        </div>
        <div class="tabs" role="tablist" aria-label="Briefcase views">
          <button class="tab active" type="button" role="tab" data-shot="0">Command Map</button>
          <button class="tab" type="button" role="tab" data-shot="1">Situation Desk</button>
          <button class="tab" type="button" role="tab" data-shot="2">Investigation Dossiers</button>
          <button class="tab" type="button" role="tab" data-shot="3">Active Theaters</button>
          <button class="tab" type="button" role="tab" data-shot="4">Homeland Watch</button>
        </div>
        <div class="shot-frame">
          <img id="showcase-img" src="/screenshots/01-briefcase-map.png" alt="Briefcase Command Map screenshot" />
          <div class="shot-bar">
            <span id="showcase-caption">Global Leaflet Command Map with theater escalation overlays, strategic chokepoints, and live event pins.</span>
            <a class="btn btn-primary btn-sm" id="showcase-link" href="/demo/#/sitroom/map">Open in Terminal →</a>
          </div>
        </div>
      </section>

      <section>
        <div class="pillars">
          <div class="pillar">
            <h3>Multi-Source Cross-Check</h3>
            <p>Corroborate news wires against GDELT, USGS, NASA EONET, NOAA SWPC, State Dept, GDACS, ReliefWeb, and CISA KEV.</p>
          </div>
          <div class="pillar">
            <h3>Investigation Dossiers</h3>
            <p>Pin articles, track timelines, capture analyst notes, and export clean Markdown or printable PDF briefs.</p>
          </div>
          <div class="pillar">
            <h3>Local-First AI (Metis)</h3>
            <p>Connect Ollama / llama-server for strict local privacy, or bring your own Gemini key for briefs &amp; voice.</p>
          </div>
          <div class="pillar">
            <h3>Zero Cloud Lock-In</h3>
            <p>Everything persists locally in SQLite with OPML feed import/export, optional access token gating, and 15 dark themes.</p>
          </div>
        </div>
      </section>

      <section id="quickstart">
        <div class="quick-box">
          <div class="sec-head" style="margin-bottom: 6px;">
            <div>
              <h2>Self-Host in 60 Seconds</h2>
              <p>Run the full live backend with SQLite, custom watchlists, scheduled refreshes, and local AI.</p>
            </div>
            <a class="btn btn-ghost btn-sm" href="https://github.com/dkokoska/briefcase/releases" target="_blank" rel="noopener noreferrer">View Releases ↗</a>
          </div>
          <div class="cmd-row">
            <code id="docker-cmd">docker run -d --name briefcase -p 8086:8086 -v briefcase_data:/data ghcr.io/dkokoska/briefcase:latest</code>
            <button class="btn btn-ghost btn-sm" id="copy-btn" type="button">Copy</button>
          </div>
        </div>
      </section>
    </main>

    <footer>
      <div class="wrap">
        <div class="foot-row">
          <span>IntelBriefs.com · Powered by open-source Briefcase (${appVersion}) · Public feeds only, always verify against primary sources.</span>
          <div class="foot-links">
            <a href="https://intelbriefs.com">IntelBriefs</a>
            <a href="https://alphasportal.com" target="_blank" rel="noopener noreferrer">AlphasPortal</a>
            <a href="https://thedude.page" target="_blank" rel="noopener noreferrer">The Dude Page</a>
            <a href="https://github.com/dkokoska/briefcase" target="_blank" rel="noopener noreferrer">GitHub</a>
          </div>
        </div>
      </div>
    </footer>

    <script>
      (function () {
        var VIEWS = [
          {
            src: "/screenshots/01-briefcase-map.png",
            alt: "Briefcase Command Map screenshot",
            caption: "Global Leaflet Command Map with theater escalation overlays, strategic chokepoints, and live event pins.",
            href: "/demo/#/sitroom/map"
          },
          {
            src: "/screenshots/02-briefcase-desk.png",
            alt: "Briefcase Situation Desk screenshot",
            caption: "Situation Desk with executive briefings, theater posture strip, telemetry pulse, and prediction-market movers.",
            href: "/demo/#/sitroom/desk"
          },
          {
            src: "/screenshots/03-briefcase-dossiers.png",
            alt: "Briefcase Investigation Dossiers screenshot",
            caption: "Investigation Dossiers for pinning dispatches, structuring analyst notes, and exporting Markdown or PDF briefs.",
            href: "/demo/#/sitroom/desk?tab=dossiers"
          },
          {
            src: "/screenshots/04-briefcase-theaters.png",
            alt: "Briefcase Active Theaters screenshot",
            caption: "Active Theaters with escalation trends, strategic sites, cross-check verdicts, and market transmission channels.",
            href: "/demo/#/sitroom/theaters"
          },
          {
            src: "/screenshots/05-briefcase-homeland.png",
            alt: "Briefcase Homeland Watch screenshot",
            caption: "Homeland Watch tracking national ground truth, FEMA declarations, CISA ICS advisories, and federal directives.",
            href: "/demo/#/sitroom/domestic"
          }
        ];

        var tabs = document.querySelectorAll(".tab[data-shot]");
        var img = document.getElementById("showcase-img");
        var cap = document.getElementById("showcase-caption");
        var link = document.getElementById("showcase-link");
        tabs.forEach(function (btn) {
          btn.addEventListener("click", function () {
            var idx = Number(btn.getAttribute("data-shot") || "0");
            var v = VIEWS[idx];
            if (!v) return;
            tabs.forEach(function (t) { t.classList.remove("active"); });
            btn.classList.add("active");
            img.src = v.src;
            img.alt = v.alt;
            cap.textContent = v.caption;
            link.href = v.href;
          });
        });

        var copyBtn = document.getElementById("copy-btn");
        var cmdEl = document.getElementById("docker-cmd");
        if (copyBtn && cmdEl) {
          copyBtn.addEventListener("click", function () {
            var text = cmdEl.textContent || "";
            if (navigator.clipboard && navigator.clipboard.writeText) {
              navigator.clipboard.writeText(text).then(function () {
                copyBtn.textContent = "Copied";
                setTimeout(function () { copyBtn.textContent = "Copy"; }, 1600);
              }).catch(function () {});
            }
          });
        }

        function relTime(iso) {
          if (!iso) return "recent";
          var ms = Date.parse(iso);
          if (isNaN(ms)) return "recent";
          var mins = Math.max(0, Math.round((Date.now() - ms) / 60000));
          if (mins < 1) return "just now";
          if (mins < 60) return mins + "m ago";
          var hrs = Math.round(mins / 60);
          if (hrs < 48) return hrs + "h ago";
          return Math.round(hrs / 24) + "d ago";
        }

        function safeHref(url) {
          if (!url) return "/demo/#/sitroom/news";
          try {
            var u = new URL(url, window.location.origin);
            if (u.protocol === "http:" || u.protocol === "https:") return u.href;
          } catch (e) {}
          return "/demo/#/sitroom/news";
        }

        function renderSnapshot(snap) {
          var sub = document.getElementById("pulse-subtitle");
          if (sub) {
            sub.textContent = "Sanitized public snapshot · " + snap.articles.length + " dispatches across " + snap.theaters.length + " active theaters (zero private data).";
          }
          document.getElementById("kpi-updated").textContent = relTime(snap.generated_at);
          document.getElementById("kpi-updated-sub").textContent = snap.generated_at ? snap.generated_at.slice(0, 16).replace("T", " ") + " UTC" : "Public feed";
          document.getElementById("kpi-theaters").textContent = String((snap.theaters || []).length);
          if (snap.theaters && snap.theaters[0]) {
            document.getElementById("kpi-theaters-sub").textContent = "Lead: " + snap.theaters[0].short_name + " (" + snap.theaters[0].escalation_score + ")";
          }
          document.getElementById("kpi-hazards").textContent = String((snap.hazards || []).length);
          if (snap.space_weather) {
            document.getElementById("kpi-space").textContent = (snap.space_weather.storm_scale || "G0") + " · Kp " + (snap.space_weather.kp_index ?? "—");
            document.getElementById("kpi-space-sub").textContent = snap.space_weather.storm_label || "Quiet";
          }
          var proxies = snap.market_proxies || [];
          var leadProxy = proxies.find(function (p) { return p.symbol === "CL=F"; }) || proxies[0];
          if (leadProxy) {
            var pct = typeof leadProxy.change_pct === "number" ? (leadProxy.change_pct * 100).toFixed(2) + "%" : "";
            document.getElementById("kpi-proxy").textContent = (typeof leadProxy.price === "number" ? leadProxy.price.toFixed(2) : "—");
            document.getElementById("kpi-proxy-sub").textContent = leadProxy.symbol + (pct ? " · " + pct : "");
          }
          var mkts = snap.prediction_markets || [];
          if (mkts[0]) {
            document.getElementById("kpi-market").textContent = Math.round(Number(mkts[0].yes_prob || 0)) + "% YES";
            document.getElementById("kpi-market-sub").textContent = mkts[0].title || mkts[0].question || "Market";
          }

          var grid = document.getElementById("dispatch-grid");
          if (!grid) return;
          grid.textContent = "";
          (snap.articles || []).slice(0, 6).forEach(function (art) {
            var a = document.createElement("a");
            a.className = "dispatch";
            a.href = safeHref(art.link);
            a.target = "_blank";
            a.rel = "noopener noreferrer";

            var top = document.createElement("div");
            var meta = document.createElement("div");
            meta.className = "dispatch-meta";

            var thBadge = document.createElement("span");
            thBadge.className = "badge";
            thBadge.textContent = (art.theater || "global").replace(/_/g, " ");
            meta.appendChild(thBadge);

            var sev = String(art.severity || "moderate").toLowerCase();
            var sevBadge = document.createElement("span");
            sevBadge.className = "badge " + (sev === "critical" ? "sev-critical" : sev === "high" ? "sev-high" : sev === "elevated" ? "sev-elevated" : "");
            sevBadge.textContent = sev;
            meta.appendChild(sevBadge);

            var title = document.createElement("h3");
            title.className = "dispatch-title";
            title.textContent = art.title || "Untitled Dispatch";

            top.appendChild(meta);
            top.appendChild(title);

            var foot = document.createElement("div");
            foot.className = "dispatch-foot";
            var srcSpan = document.createElement("span");
            srcSpan.textContent = art.publisher || "Public Wire";
            var timeSpan = document.createElement("span");
            timeSpan.textContent = relTime(art.published_at);
            foot.appendChild(srcSpan);
            foot.appendChild(timeSpan);

            a.appendChild(top);
            a.appendChild(foot);
            grid.appendChild(a);
          });
        }

        async function loadPulse() {
          var candidates = ["/api/snapshot", "/public-snapshot.json"];
          for (var i = 0; i < candidates.length; i++) {
            try {
              var res = await fetch(candidates[i], { headers: { Accept: "application/json" } });
              if (!res.ok) continue;
              var ct = (res.headers.get("content-type") || "").toLowerCase();
              if (ct.indexOf("json") === -1) continue;
              var data = await res.json();
              if (data && data.schema_version === 1 && Array.isArray(data.articles)) {
                renderSnapshot(data);
                return;
              }
            } catch (e) {}
          }
          var sub = document.getElementById("pulse-subtitle");
          if (sub) sub.textContent = "Launch the terminal to inspect interactive sample & public OSINT workspaces.";
        }

        loadPulse();
      })();
    </script>
  </body>
</html>
`;

writeFileSync(path.join(OUT_DIR, "index.html"), indexHtml, "utf8");
console.log(`[build-briefcase-site] Built IntelBriefs static site -> ${OUT_DIR}`);
