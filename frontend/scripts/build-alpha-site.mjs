#!/usr/bin/env node
/**
 * Build static landing page + /demo/ interactive SPA for https://alphasportal.com
 * Output: frontend/dist-alpha-site/
 */

import { execSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FE_DIR = path.resolve(__dirname, "..");
const REPO_ROOT = path.resolve(FE_DIR, "..");
const OUT_DIR = path.join(FE_DIR, "dist-alpha-site");

const pkg = JSON.parse(readFileSync(path.join(FE_DIR, "package.json"), "utf8"));
let appVersion = pkg.name === "credenza-frontend" ? "v1.3.0" : `v${pkg.version || "1.3.0"}`;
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

console.log("[build-alpha-site] Building /demo/ SPA...");
execSync("npx tsc && npx vite build --config vite.alpha.demo.config.ts", {
  cwd: FE_DIR,
  stdio: "inherit",
  env: {
    ...process.env,
    VITE_DEMO_BASE: "/demo/",
    VITE_DEMO_OUT_DIR: "dist-alpha-site/demo",
  },
});

const screenshotCandidates = [
  path.join(REPO_ROOT, "docs", "screenshots", "alpha"),
  path.join(REPO_ROOT, "docs", "screenshots"),
];
const screenshotsSrc = screenshotCandidates.find((d) =>
  existsSync(path.join(d, "01-alpha-home.png"))
);
if (!screenshotsSrc) {
  throw new Error("Could not locate Alpha screenshots (01-alpha-home.png).");
}

const SCREENSHOTS = [
  "01-alpha-home.png",
  "02-alpha-detail.png",
  "03-alpha-target-lock.png",
  "04-alpha-screening.png",
  "05-alpha-portfolio.png",
];
const outShots = path.join(OUT_DIR, "screenshots");
mkdirSync(outShots, { recursive: true });
for (const name of SCREENSHOTS) {
  const src = path.join(screenshotsSrc, name);
  if (existsSync(src)) {
    cpSync(src, path.join(outShots, name));
  }
}
cpSync(path.join(screenshotsSrc, "01-alpha-home.png"), path.join(OUT_DIR, "og-alpha.png"));

const PUBLIC_ASSETS = [
  "alpha-favicon.svg",
  "alpha-icon-192.png",
  "alpha-icon-512.png",
  "alpha-apple-touch-icon.png",
];
for (const asset of PUBLIC_ASSETS) {
  const src = path.join(FE_DIR, "public", asset);
  if (existsSync(src)) {
    cpSync(src, path.join(OUT_DIR, asset));
  }
}

writeFileSync(
  path.join(OUT_DIR, "robots.txt"),
  "User-agent: *\nAllow: /\n\nSitemap: https://alphasportal.com/sitemap.xml\n",
  "utf8"
);

writeFileSync(
  path.join(OUT_DIR, "sitemap.xml"),
  `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://alphasportal.com/</loc>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>https://alphasportal.com/demo/</loc>
    <changefreq>weekly</changefreq>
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
    <title>Alpha — AlphasPortal.com | Equity Research &amp; Portfolio Terminal</title>
    <meta
      name="description"
      content="Open-source, local-first equity research, GARP quant scoring, Target Lock price targets, Pre-Buy Antechamber, and portfolio management workbench."
    />
    <link rel="canonical" href="https://alphasportal.com/" />
    <meta name="theme-color" content="#060a13" />
    <meta property="og:type" content="website" />
    <meta property="og:site_name" content="AlphasPortal.com" />
    <meta property="og:title" content="Alpha — AlphasPortal.com" />
    <meta
      property="og:description"
      content="Deterministic GARP quant scoring, Target Lock PT builder, SEC filings, living investment theses, and Docker-native self-hosting."
    />
    <meta property="og:url" content="https://alphasportal.com/" />
    <meta property="og:image" content="https://alphasportal.com/og-alpha.png" />
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="Alpha — AlphasPortal.com" />
    <meta
      name="twitter:description"
      content="Open-source equity research &amp; portfolio discipline terminal. Explore the live demo or self-host with Docker."
    />
    <meta name="twitter:image" content="https://alphasportal.com/og-alpha.png" />
    <link rel="icon" type="image/svg+xml" href="/alpha-favicon.svg" />
    <link rel="alternate icon" type="image/png" sizes="192x192" href="/alpha-icon-192.png" />
    <link rel="apple-touch-icon" href="/alpha-apple-touch-icon.png" />
    <style>
      :root {
        --bg: #050914;
        --bg-soft: #0a1226;
        --card: #0c162d;
        --border: rgba(148, 163, 184, 0.16);
        --border-strong: rgba(59, 130, 246, 0.42);
        --text: #e2e8f0;
        --muted: #94a3b8;
        --dim: #64748b;
        --cobalt: #3b82f6;
        --cyan: #22d3ee;
      }
      * { box-sizing: border-box; }
      html, body {
        margin: 0; padding: 0;
        background: radial-gradient(circle at 20% -10%, rgba(59, 130, 246, 0.18), transparent 44%),
                    radial-gradient(circle at 82% 2%, rgba(34, 211, 238, 0.10), transparent 36%),
                    var(--bg);
        color: var(--text);
        font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        line-height: 1.5;
        -webkit-font-smoothing: antialiased;
      }
      a { color: inherit; text-decoration: none; }
      code { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }
      .wrap { max-width: 1180px; margin: 0 auto; padding: 0 20px; }
      header {
        position: sticky; top: 0; z-index: 30;
        backdrop-filter: blur(12px);
        background: rgba(5, 9, 20, 0.82);
        border-bottom: 1px solid var(--border);
      }
      .nav {
        display: flex; align-items: center; justify-content: space-between;
        gap: 16px; min-height: 62px;
      }
      .brand { display: flex; align-items: center; gap: 10px; font-weight: 700; letter-spacing: -0.02em; font-size: 16px; }
      .brand img { width: 28px; height: 28px; border-radius: 7px; }
      .brand-sub { color: var(--muted); font-weight: 500; font-size: 13px; }
      .pill {
        font-family: ui-monospace, monospace; font-size: 10px; font-weight: 600;
        padding: 2px 7px; border-radius: 999px;
        background: rgba(59, 130, 246, 0.14); color: #93c5fd;
        border: 1px solid rgba(59, 130, 246, 0.35);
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
        background: linear-gradient(135deg, #2563eb, #0284c7);
        color: #f8fafc;
        box-shadow: 0 8px 28px rgba(37, 99, 235, 0.32);
      }
      .btn-primary:hover { filter: brightness(1.08); transform: translateY(-1px); }
      .btn-ghost {
        background: rgba(15, 23, 42, 0.72);
        border-color: var(--border);
        color: var(--text);
      }
      .btn-ghost:hover { border-color: var(--border-strong); background: rgba(30, 41, 59, 0.75); }
      .hero { padding: 66px 0 42px; text-align: center; }
      .eyebrow {
        display: inline-flex; align-items: center; gap: 8px;
        padding: 5px 12px; border-radius: 999px; font-size: 11px; font-weight: 600;
        letter-spacing: 0.04em; text-transform: uppercase;
        background: rgba(59, 130, 246, 0.14); color: #93c5fd;
        border: 1px solid rgba(59, 130, 246, 0.35);
        margin-bottom: 18px;
      }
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
      .tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
      .tab {
        padding: 7px 13px; border-radius: 9px; font-size: 13px; font-weight: 600;
        background: var(--card); border: 1px solid var(--border); color: var(--muted);
        cursor: pointer; transition: 150ms ease;
      }
      .tab:hover { color: #fff; border-color: var(--border-strong); }
      .tab.active { background: rgba(59, 130, 246, 0.18); color: #93c5fd; border-color: rgba(59, 130, 246, 0.55); }
      .shot-frame {
        background: var(--bg-soft); border: 1px solid var(--border);
        border-radius: 16px; overflow: hidden;
        box-shadow: 0 24px 60px rgba(0, 0, 0, 0.48);
      }
      .shot-frame img { width: 100%; height: auto; display: block; }
      .shot-bar {
        display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
        padding: 12px 16px; border-top: 1px solid var(--border); background: #070d1e;
        font-size: 13px; color: var(--muted);
      }
      .pillars { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
      .pillar { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px; }
      .pillar h3 { margin: 0 0 6px; font-size: 14px; color: #f8fafc; }
      .pillar p { margin: 0; font-size: 13px; color: var(--muted); }
      .quick-box {
        background: linear-gradient(135deg, rgba(14, 27, 56, 0.92), rgba(8, 14, 30, 0.96));
        border: 1px solid var(--border-strong); border-radius: 16px; padding: 22px;
      }
      .cmd-row {
        display: flex; align-items: center; gap: 10px;
        background: #030712; border: 1px solid var(--border); border-radius: 10px;
        padding: 12px 14px; overflow-x: auto; margin-top: 12px;
      }
      .cmd-row code { font-size: 12.5px; color: #93c5fd; white-space: nowrap; flex: 1; }
      .disclaimer {
        margin-top: 18px; padding: 12px 14px; border-radius: 10px;
        border: 1px solid var(--border); background: rgba(15, 23, 42, 0.55);
        color: var(--muted); font-size: 12px;
      }
      footer {
        margin-top: 40px; padding: 28px 0 42px;
        border-top: 1px solid var(--border); color: var(--dim); font-size: 12px;
      }
      .foot-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
      .foot-links { display: flex; flex-wrap: wrap; gap: 16px; }
      .foot-links a:hover { color: #e2e8f0; }
      @media (max-width: 980px) {
        .pillars { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      }
      @media (max-width: 640px) {
        .nav-links, .brand-sub { display: none; }
        .pillars { grid-template-columns: 1fr; }
        .hero { padding-top: 42px; }
      }
    </style>
    <script defer src="/_vercel/insights/script.js"></script>
  </head>
  <body>
    <header>
      <div class="wrap nav">
        <a class="brand" href="/">
          <img src="/alpha-favicon.svg" alt="Alpha logo" />
          <span>Alpha <span class="brand-sub">· AlphasPortal.com</span></span>
          <span class="pill">${appVersion}</span>
        </a>
        <nav class="nav-links" aria-label="Primary">
          <a href="#showcase">Views</a>
          <a href="#pillars">Capabilities</a>
          <a href="#quickstart">Self-Host</a>
          <a href="https://github.com/dkokoska/alpha-two" target="_blank" rel="noopener noreferrer">GitHub</a>
        </nav>
        <a class="btn btn-primary btn-sm" href="/demo/">Launch Live Demo →</a>
      </div>
    </header>

    <main class="wrap">
      <div class="hero">
        <div class="eyebrow">Open-Source Equity Research &amp; Portfolio Terminal</div>
        <h1>Disciplined equity research, built to run on your own machine.</h1>
        <p class="subhead">
          Deterministic GARP quant scoring, Target Lock price targets, Pre-Buy Antechamber queues, living investment theses, and SEC/macro telemetry — all backed by local SQLite.
        </p>
        <div class="cta-row">
          <a class="btn btn-primary" href="/demo/">Launch Live Demo →</a>
          <a class="btn btn-ghost" href="#quickstart">Self-Host with Docker</a>
        </div>
      </div>

      <section id="showcase">
        <div class="sec-head">
          <div>
            <h2>Explore the Alpha Workspace</h2>
            <p>Interactive browser demo uses illustrative synthetic data stored locally in your browser.</p>
          </div>
        </div>
        <div class="tabs" role="tablist" aria-label="Alpha views">
          <button class="tab active" type="button" role="tab" data-shot="0">Home Command Deck</button>
          <button class="tab" type="button" role="tab" data-shot="1">Stock Detail &amp; AI Memo</button>
          <button class="tab" type="button" role="tab" data-shot="2">Target Lock PT Builder</button>
          <button class="tab" type="button" role="tab" data-shot="3">Screening &amp; Watchlist</button>
          <button class="tab" type="button" role="tab" data-shot="4">Portfolio &amp; Endgame</button>
        </div>
        <div class="shot-frame">
          <img id="showcase-img" src="/screenshots/01-alpha-home.png" alt="Alpha Home Command Deck screenshot" />
          <div class="shot-bar">
            <span id="showcase-caption">Morning tape, macro posture, Pre-Buy alerts, and high-conviction equity workflow in one view.</span>
            <a class="btn btn-primary btn-sm" id="showcase-link" href="/demo/#/home">Open in Demo →</a>
          </div>
        </div>
      </section>

      <section id="pillars">
        <div class="pillars">
          <div class="pillar">
            <h3>Deterministic GARP Scoring</h3>
            <p>Transparent multi-factor scoring across quality, valuation, growth, balance sheet, and momentum — zero black boxes.</p>
          </div>
          <div class="pillar">
            <h3>Target Lock &amp; Antechamber</h3>
            <p>Build Bear / Base / Bull price targets, track entry bands, and stage candidates cleanly before committing capital.</p>
          </div>
          <div class="pillar">
            <h3>Living Theses &amp; Endgame</h3>
            <p>Track thesis checkpoints, sleeve drift, swap simulations, cash buffers, and long-horizon retirement modeling.</p>
          </div>
          <div class="pillar">
            <h3>Local-First SQLite + Metis</h3>
            <p>Run completely offline with Ollama / llama-server or add your own Gemini key for memos, audits, and live voice.</p>
          </div>
        </div>
      </section>

      <section id="quickstart">
        <div class="quick-box">
          <div class="sec-head" style="margin-bottom: 6px;">
            <div>
              <h2>Self-Host in 60 Seconds</h2>
              <p>Zero API keys required to start — connects to Yahoo Finance, SEC EDGAR, FINRA Reg SHO, FRED, and Treasury feeds out of the box.</p>
            </div>
            <a class="btn btn-ghost btn-sm" href="https://github.com/dkokoska/alpha-two/releases" target="_blank" rel="noopener noreferrer">View Releases ↗</a>
          </div>
          <div class="cmd-row">
            <code id="docker-cmd">docker run -d --name alpha -p 8085:8085 -v alpha_data:/data ghcr.io/dkokoska/alpha-two:latest</code>
            <button class="btn btn-ghost btn-sm" id="copy-btn" type="button">Copy</button>
          </div>
        </div>
        <div class="disclaimer">
          <strong>Educational Disclaimer:</strong> Alpha (AlphasPortal.com) is an open-source personal research and portfolio tool — not financial, investment, tax, or legal advice. Interactive demo data is illustrative.
        </div>
      </section>
    </main>

    <footer>
      <div class="wrap">
        <div class="foot-row">
          <span>AlphasPortal.com · Open-source Alpha (${appVersion}) · Local-first, MIT-style self-hosted research.</span>
          <div class="foot-links">
            <a href="https://alphasportal.com">AlphasPortal</a>
            <a href="https://intelbriefs.com" target="_blank" rel="noopener noreferrer">IntelBriefs</a>
            <a href="https://thedude.page" target="_blank" rel="noopener noreferrer">The Dude Page</a>
            <a href="https://github.com/dkokoska/alpha-two" target="_blank" rel="noopener noreferrer">GitHub</a>
          </div>
        </div>
      </div>
    </footer>

    <script>
      (function () {
        var VIEWS = [
          {
            src: "/screenshots/01-alpha-home.png",
            alt: "Alpha Home Command Deck screenshot",
            caption: "Morning tape, macro posture, Pre-Buy alerts, and high-conviction equity workflow in one view.",
            href: "/demo/#/home"
          },
          {
            src: "/screenshots/02-alpha-detail.png",
            alt: "Alpha Stock Detail and AI Memo screenshot",
            caption: "Deep stock tearsheet with charts, valuation bands, FINRA short flow, SEC filings, and living thesis.",
            href: "/demo/#/stock/NVDA"
          },
          {
            src: "/screenshots/03-alpha-target-lock.png",
            alt: "Alpha Target Lock Price Target Builder screenshot",
            caption: "Interactive Target Lock builder for Bear / Base / Bull scenarios, margin-of-safety, and custom entries.",
            href: "/demo/#/pt-builder"
          },
          {
            src: "/screenshots/04-alpha-screening.png",
            alt: "Alpha Screening and Watchlist screenshot",
            caption: "Multi-factor GARP screening, custom lists, thematic sleeves, and conviction ranking.",
            href: "/demo/#/screening"
          },
          {
            src: "/screenshots/05-alpha-portfolio.png",
            alt: "Alpha Portfolio Manager and Endgame screenshot",
            caption: "Portfolio holdings, allocation drift, Playbook swap simulator, CSV import/export, and Endgame planner.",
            href: "/demo/#/portfolio"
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
      })();
    </script>
  </body>
</html>
`;

writeFileSync(path.join(OUT_DIR, "index.html"), indexHtml, "utf8");
console.log(`[build-alpha-site] Built AlphasPortal static site -> ${OUT_DIR}`);
