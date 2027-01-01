#!/usr/bin/env python3
"""Materialize a clean, zero-trace Standalone Alpha repository export.

Usage:
    python tools/sync_alpha_public.py --out /path/to/alpha-export
    python tools/sync_alpha_public.py --out /path/to/alpha-export --clean
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys
from typing import List, Set

REPO_ROOT = Path(__file__).resolve().parent.parent

# Core backend modules required by Standalone Alpha (allowlist only — zero other apps)
BACKEND_CORE_FILES: tuple[str, ...] = (
    "__init__.py",
    "agent_router.py",
    "agent_runtime.py",
    "agent_toolkits.py",
    "alexandria_client.py",
    "alpha_lock.py",
    "cache_utils.py",
    "curated_lists.py",
    "curated_lists_router.py",
    "database.py",
    "desk_streams.py",
    "desk_weather.py",
    "desk_window.py",
    "firecrawl_client.py",
    "gpu_probe.py",
    "hifi_radio.py",
    "live_router.py",
    "llm.py",
    "llm_local.py",
    "media_feeds.py",
    "metis_agent.py",
    "metis_arcade.py",
    "metis_briefings.py",
    "metis_constants.py",
    "metis_cowatch.py",
    "metis_db.py",
    "metis_debate.py",
    "metis_desk_pad_notes.py",
    "metis_gmail.py",
    "metis_listen.py",
    "metis_memory.py",
    "metis_mnemosyne.py",
    "metis_mood.py",
    "metis_nooner.py",
    "metis_tools.py",
    "metis_proactive.py",
    "metis_rituals.py",
    "metis_router.py",
    "metis_semantic.py",
    "metis_shows.py",
    "metis_slash_commands.py",
    "metis_sleep_v2.py",
    "metis_sparks.py",
    "metis_socratic.py",
    "metis_store.py",
    "metis_suite_tools.py",
    "metis_tasks.py",
    "metis_telegram.py",
    "metis_tool_pruning.py",
    "metis_tts.py",
    "metis_web_search.py",
    "metis_zettel.py",
    "registry.py",
    "runtime_scope.py",
    "scheduler.py",
    "server_control.py",
    "system_router.py",
    "system_vitals.py",
    "url_safety.py",
)

# Forbidden built-in sibling app directory names in the exported tree
FORBIDDEN_APP_DIRS: tuple[str, ...] = (
    "baseball",
    "chef",
    "games",
    "photos",
    "reel",
    "sidequest",
    "sitroom",
    "trips",
    "watchroom",
)

ALPHA_SCREENSHOT_FILES: tuple[str, ...] = (
    "01-alpha-home.png",
    "02-alpha-detail.png",
    "03-alpha-target-lock.png",
    "04-alpha-screening.png",
    "05-alpha-portfolio.png",
    "06-alpha-ai-credit.png",
    "07-alpha-ai-diffusion.png",
)

SECRET_PATTERN = re.compile(
    r"AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z]{20,}|ghp_[0-9A-Za-z]{20,}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"
)

PLUGINS_STUB_PY = '''"""No-op optional plugin loader for Standalone Alpha."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


@dataclass(frozen=True)
class AppPlugin:
    app_id: str
    app_definition: Any = None
    api_prefixes: tuple[str, ...] = ()
    init_dbs: tuple[Callable[[], None], ...] = ()
    get_router: Optional[Callable[[], Any]] = None
    register_agent: Optional[Callable[[], None]] = None
    run_job: Optional[Callable[[str, Any], Optional[str]]] = None
    job_startup_delays: Dict[str, float] = field(default_factory=dict)
    metis_aliases: tuple[str, ...] = ()
    isolate_test_state: Optional[Callable[[Any, Any], None]] = None


def discover_app_plugins() -> List[AppPlugin]:
    return []


def get_app_plugin(app_id: str) -> Optional[AppPlugin]:
    return None
'''

ALPHA_MAIN_WRAPPER_PY = '''"""Standalone Alpha entrypoint (alias to app.alpha_main:app)."""

from .alpha_main import app  # noqa: F401


async def _background_refresh_loop() -> None:
    """No-op legacy compatibility hook for Alpha test fixtures."""
    return None
'''

ALPHA_CONFTEST_PY = '''import urllib.error
import urllib.parse
import urllib.request

import pytest
import requests

from app.apps.stocks import db as stocks_db
from app.core import database, runtime_scope

_LOOPBACK_HOSTS = {"", "localhost", "127.0.0.1", "::1", "testserver"}


def _is_allowed_url(raw_url: object) -> bool:
    url_str = str(raw_url or "").strip()
    if not url_str:
        return True
    parsed = urllib.parse.urlparse(url_str)
    if parsed.scheme in ("file", "data", ""):
        return True
    return (parsed.hostname or "").strip().lower() in _LOOPBACK_HOSTS


@pytest.fixture(autouse=True)
def _isolate_test_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    monkeypatch.setenv("ALPHA_STANDALONE", "1")
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "alpha_core.db")
    monkeypatch.setattr(stocks_db, "ALPHA_DB_PATH", None)
    runtime_scope.set_app_scope_override("stocks")
    stocks_db.reset_alpha_db_state()

    orig_session_request = requests.Session.request
    orig_urllib_open = urllib.request.OpenerDirector.open

    def guarded_session_request(self, method, url, *args, **kwargs):
        if not _is_allowed_url(url):
            raise requests.exceptions.ConnectionError(f"Blocked unmocked HTTP in tests: {url}")
        return orig_session_request(self, method, url, *args, **kwargs)

    def guarded_urllib_open(self, fullurl, *args, **kwargs):
        target = getattr(fullurl, "full_url", fullurl)
        if not _is_allowed_url(target):
            raise urllib.error.URLError(f"Blocked unmocked HTTP in tests: {target}")
        return orig_urllib_open(self, fullurl, *args, **kwargs)

    monkeypatch.setattr(requests.Session, "request", guarded_session_request)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", guarded_urllib_open)
'''

ALPHA_README_MD = r"""<div align="center">
  <img src="frontend/public/alpha-icon-192.png" width="84" height="84" alt="Alpha Electric Cobalt Split Prism logo" />
  <h1>Alpha — Equity Research &amp; Portfolio Terminal</h1>
  <p><strong>Local-first quantitative equity screener, GARP/technical scoring engine, portfolio manager, Target Lock valuation workbench, 6-pillar Macro Horizon, AI Private Credit &amp; AI Diffusion monitors, SEC filing analyzer, Endgame simulator, and Mnemosyne v2.5 AI mentor.</strong></p>

  <p>
    <a href="https://github.com/dkokoska/alpha-two/actions/workflows/ci.yml"><img src="https://github.com/dkokoska/alpha-two/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <a href="https://dkokoska.github.io/alpha-two/"><img src="https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-1d4ed8?logo=githubpages&logoColor=white" alt="Live Demo" /></a>
    <a href="https://github.com/dkokoska/alpha-two/pkgs/container/alpha-two"><img src="https://img.shields.io/badge/GHCR-ghcr.io%2Fdkokoska%2Falpha--two-0ea5e9?logo=docker&logoColor=white" alt="GHCR Docker Image" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0e7490" alt="MIT License" /></a>
  </p>

  <p>
    <a href="https://dkokoska.github.io/alpha-two/"><strong>Launch Live Browser Demo</strong></a> ·
    <a href="#screenshots">Screenshots</a> ·
    <a href="#quick-start">Quick Start</a> ·
    <a href="#features">Features</a> ·
    <a href="#data-sources--feeds">Data Sources</a> ·
    <a href="#configuration--data">Configuration &amp; Data</a>
  </p>
</div>

![Alpha — Quantitative Equity Terminal Home](docs/screenshots/01-alpha-home.png)

---

## Features

| Area | What Alpha Includes |
| --- | --- |
| **Screening Room & Scoring** | Composite GARP + Technical scoring across Valuation, Growth, Health, and Technical pillars with customizable weights and signal tiers |
| **Portfolio Manager** | Sleeves (`core`, `turnaround`, `swing`), target-weight rebalancer, cash/sweep buffer guardrails, Playbook swap simulator, brokerage **CSV import/export**, and one-click consistent **SQLite backup (`.db`)** |
| **Target Lock (PT Builder)** | Multi-method Bear / Base / Bull valuation workbench with peer overrides, cyclical haircuts, margin-of-safety discounts, and calibration audit queue |
| **Research Tearsheets** | Export Stock Detail and Target Lock briefs as **Markdown (`.md`)**, copy to clipboard, or **Print / Save PDF** |
| **Pre-Buy Antechamber** | Stage setups with target entry, stop loss, R/R asymmetry, and buy-zone tracking before committing capital |
| **Macro Horizon & Filings** | **6-pillar Macro Horizon** (Street-calibrated Pillars 1–5 + Labor & Wages), macro regime quadrant & divergences, Market Pulse / extended hours tape, and **SEC Form 4 / 10-Q / 10-K** analysis |
| **AI Private Credit & Diffusion** | **SEC EDGAR BDC X-ray**, live 10-Q mark-to-par parser, Borrower Mini Dossier modal (XBRL financials + Form D), 3-part entrant gate & Track Borrower probe, plus **AI Diffusion Monitor** scoring |
| **Endgame Simulator** | Retirement drawdown, Roth/IRMAA guardrails, Social Security claiming matrix, and scenario comparison |
| **Alpha Academy** | Built-in formula explanations, Ticker Lab, and metric explainers wired directly from Stock Detail |
| **Optional Local & Cloud AI** | On-demand AI memos, portfolio audits, and **Metis** (**Mnemosyne v2.5** — dedicated `metis.db`, bi-temporal memory, Zettelkasten knowledge graph, 4-stage sleep consolidation, Desk Pad Markdown, two-voice debates, unified routing & Live Voice via `Ctrl+K`). Works with local **Ollama / llama-server** or **Gemini 4** |
| **Dark-Native Terminal UX** | **15 dark themes**, Wave 4 InfoTooltip context hints, mobile-ready PWA layout, **`/` or `Ctrl+J`** Quick Jump, `g h/p/s/t/a/e/m/n` chords, and **`?`** Keyboard Shortcuts sheet |

---

## Screenshots

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Stock Detail &amp; Guardrails</strong><br/>
      <sub>Sticky position badge, falling-knife guardrails, fundamentals, interactive OHLCV candlestick chart &amp; Markdown/PDF tearsheet export</sub><br/><br/>
      <img src="docs/screenshots/02-alpha-detail.png" alt="Alpha Stock Detail and Guardrails" />
    </td>
    <td width="50%" valign="top">
      <strong>Target Lock — PT Valuation Workbench</strong><br/>
      <sub>Multi-method Bear / Base / Bull valuation engine with peer overrides, cyclical haircuts &amp; margin-of-safety calibration</sub><br/><br/>
      <img src="docs/screenshots/03-alpha-target-lock.png" alt="Alpha Target Lock PT Valuation Workbench" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Screening Room — GARP + Technical Scoring</strong><br/>
      <sub>Composite Valuation, Growth, Health &amp; Technical pillar ranking with signal tiers and customizable weights</sub><br/><br/>
      <img src="docs/screenshots/04-alpha-screening.png" alt="Alpha Screening Room" />
    </td>
    <td width="50%" valign="top">
      <strong>Portfolio Manager &amp; Rebalancer</strong><br/>
      <sub>Sleeves, target-weight allocation drift, cash guardrails, Playbook swap simulator, CSV import/export &amp; SQLite backup</sub><br/><br/>
      <img src="docs/screenshots/05-alpha-portfolio.png" alt="Alpha Portfolio Manager and Rebalancer" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>AI Private Credit Monitor</strong><br/>
      <sub>SEC EDGAR BDC X-ray, live 10-Q mark-to-par parser, Borrower Mini Dossier modal &amp; emerging entrants probe</sub><br/><br/>
      <img src="docs/screenshots/06-alpha-ai-credit.png" alt="Alpha AI Private Credit Monitor" />
    </td>
    <td width="50%" valign="top">
      <strong>AI Diffusion Monitor</strong><br/>
      <sub>Real-economy adoption telemetry, sector exposure scoring &amp; white-collar labor pulse</sub><br/><br/>
      <img src="docs/screenshots/07-alpha-ai-diffusion.png" alt="Alpha AI Diffusion Monitor" />
    </td>
  </tr>
</table>

---

## Quick Start

### 1. Try the Live Site & Browser Demo (Zero Install)
Open **[https://alphasportal.com](https://alphasportal.com)** (interactive demo at `/demo/`) or the GitHub Pages mirror **[https://dkokoska.github.io/alpha-two/](https://dkokoska.github.io/alpha-two/)** — runs entirely in your browser with illustrative synthetic data stored in `localStorage`.

### 2. Docker (One Command)
```bash
# Run the prebuilt image (no local build required)
docker run -d --name alpha -p 8085:8085 -v alpha_data:/data ghcr.io/dkokoska/alpha-two:latest

# Or build locally with Docker Compose
cp .env.example .env  # optional
docker compose up --build
```
Open `http://127.0.0.1:8085`. Both SQLite databases (`alpha.db` and `alpha_core.db`) persist in `./data`.

### 3. macOS / Linux
```bash
./start-alpha.sh
```
Auto-creates `backend/.venv`, installs dependencies, builds the frontend if needed, and serves on `http://127.0.0.1:8085`.

### 4. Windows
```powershell
.\manage.ps1 start
```
Or run manually:
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8085
```
```powershell
cd frontend
npm ci
npm run build
# or dev server on :5174 proxying /api -> :8085
npm run dev
```

---

## Data Sources & Feeds

### Built-In (Zero API Keys Required)

| Domain | Sources |
| --- | --- |
| **Equities, Charts & Futures** | **Yahoo Finance (`yfinance`)** — quotes, 1W–All OHLCV candles, fundamentals, dividends, earnings dates, global indices & opening futures tape |
| **Filings & Insiders** | **SEC EDGAR** (`data.sec.gov` / `sec.gov`) — Form 4 insider transactions, 10-Q / 10-K / 8-K filings & diffing |
| **Short Flow** | **FINRA Reg SHO Daily** (`api.finra.org`) — daily off-exchange short volume flow |
| **Macro & Liquidity** | **FRED** (St. Louis Fed), **U.S. Treasury Fiscal Data** (DTS/TGA), **NY Fed** (SOFR & EFFR), **OECD** (Composite Leading Indicators), **CFTC** (Commitments of Traders), plus **Kalshi** & **Polymarket** macro odds |
| **Sentiment & Media** | **ApeWisdom** (retail buzz), public RSS wires (WSJ, CNBC, MarketWatch, FT, Seeking Alpha, Federal Reserve), and **YouTube** Atom feeds & transcripts |

### Optional Enhancements

- **Local AI (Free):** Ollama / `llama-server` (strict local privacy mode)
- **`GEMINI_API_KEY`:** Cloud Gemini 4 memos, audits, and Metis Live Voice
- **`FINNHUB_API_KEY`:** Supplementary quotes & market pulse enrichment
- **`FIRECRAWL_API_KEY`:** JS-rendered web and filing extraction

> *Note: Market quotes via `yfinance` are delayed and intended for personal use. Responses are cached locally in SQLite to stay polite to public endpoints, and external RSS/API availability depends on upstream providers.*

---

## Configuration & Data

All data stays strictly on your machine:
- **`alpha.db`** — watchlist, scoring history, portfolio holdings, transactions, Target Lock custom PTs, Pre-Buy items, Endgame plans, and cached AI briefs.
- **`alpha_core.db`** — System Settings (AI model preferences, dark theme, scheduler intervals, optional API keys, PIN lock).
- **`metis.db`** — dedicated **Mnemosyne v2.5** memory store (episodes, Zettelkasten notes/links, Desk Pad notes, debates & rituals).
- **`ALPHA_DATA_DIR`** — optional env var to store all SQLite files in a single directory (used by Docker at `/data`).

Copy `.env.example` to `.env` if you prefer setting optional keys via environment variables instead of the **System Settings** UI. Every API key is optional — Alpha works out of the box with zero cloud keys.

---

## Architecture & Testing

```text
backend/
  app/alpha_main.py      # Standalone FastAPI entrypoint (serves built SPA + API)
  app/apps/stocks/       # Scoring, portfolio, Target Lock, SEC filings, Endgame, Academy
  app/core/              # SQLite settings, scheduler, local/cloud LLM router, Metis & Live Voice
  tests/                 # Isolated pytest suite (zero live network calls)
frontend/
  src/AlphaStandalone*   # Standalone navigation shell, Electric Cobalt logo, mobile bottom nav
  src/apps/stocks/       # React workspace views, CSV import modal, Quick Jump, tearsheet export
  src/demo/              # Static browser demo router for GitHub Pages
```

```bash
cd backend && python -m pytest -v
cd frontend && npm run build && npm run build:demo
```

---

## Disclaimer

Alpha is an open-source personal research and educational tool. Nothing in the software, scoring formulas, price targets, or AI-generated memos constitutes financial, investment, tax, or legal advice. Always do your own due diligence.
"""

ALPHA_ENV_EXAMPLE = """# Optional configuration for Standalone Alpha.
# All API keys are optional — you can also configure them inside System Settings.

# Port exposed by Docker Compose / start scripts
ALPHA_PORT=8085

# Optional directory containing alpha.db and alpha_core.db (Docker sets /data)
ALPHA_DATA_DIR=

# Optional cloud AI key (Gemini 4 / Live Voice). Leave blank for Local LLM / non-AI mode.
GEMINI_API_KEY=

# Optional market data enhancement key (Finnhub)
FINNHUB_API_KEY=

# Optional JS-rendered web & SEC filing reader key (Firecrawl)
FIRECRAWL_API_KEY=
"""

ALPHA_CI_YML = """name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  backend:
    name: Backend (pytest)
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: backend
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
          cache: pip
          cache-dependency-path: backend/requirements.txt
      - name: Install Python dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt
      - name: Run pytest suite
        run: python -m pytest -v

  frontend:
    name: Frontend (TypeScript + Vite)
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: frontend
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-node@v7
        with:
          node-version: "22"
          cache: npm
          cache-dependency-path: frontend/package-lock.json
      - name: Install dependencies
        run: npm ci
      - name: Build production bundle
        run: npm run build
      - name: Build GitHub Pages demo bundle
        run: npm run build:demo
      - name: Build AlphasPortal static site
        run: npm run build:site
"""

ALPHA_PAGES_YML = """name: Deploy GitHub Pages Demo

on:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: true

jobs:
  build:
    name: Build Static Alpha Demo
    if: github.repository == 'dkokoska/alpha-two'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-node@v7
        with:
          node-version: "22"
          cache: npm
          cache-dependency-path: frontend/package-lock.json
      - name: Install frontend dependencies
        working-directory: frontend
        run: npm ci
      - name: Build GitHub Pages demo
        working-directory: frontend
        run: npm run build:demo
      - name: Prepare static Pages artifact
        working-directory: frontend/dist-alpha-demo
        run: |
          touch .nojekyll
          cp index.html 404.html
      - name: Upload Pages artifact
        uses: actions/upload-pages-artifact@v5
        with:
          path: frontend/dist-alpha-demo

  deploy:
    name: Deploy to GitHub Pages
    needs: build
    if: github.repository == 'dkokoska/alpha-two'
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - name: Deploy to GitHub Pages
        id: deployment
        uses: actions/deploy-pages@v5
"""

ALPHA_DOCKER_YML = """name: Publish Docker Image (GHCR)

on:
  push:
    tags: ["v*"]
  workflow_dispatch:

permissions:
  contents: read
  packages: write

jobs:
  docker:
    name: Build & Push ghcr.io/dkokoska/alpha-two
    if: github.repository == 'dkokoska/alpha-two'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: docker/setup-buildx-action@v4
      - name: Log in to GitHub Container Registry
        uses: docker/login-action@v4
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - name: Extract Docker metadata
        id: meta
        uses: docker/metadata-action@v6
        with:
          images: ghcr.io/dkokoska/alpha-two
          tags: |
            type=semver,pattern={{version}}
            type=semver,pattern={{major}}.{{minor}}
            type=raw,value=latest,enable={{is_default_branch}}
            type=raw,value=latest,enable=${{ startsWith(github.ref, 'refs/tags/v') }}
      - name: Build and push Docker image
        uses: docker/build-push-action@v7
        with:
          context: .
          file: ./Dockerfile
          platforms: linux/amd64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
"""

ALPHA_TEST_FILES: tuple[str, ...] = (
    "test_academy.py",
    "test_alpha_jobs_and_maintenance.py",
    "test_alpha_standalone.py",
    "test_calibration.py",
    "test_closed_trades.py",
    "test_endgame.py",
    "test_extended_hours.py",
    "test_federal_contracts.py",
    "test_fundamental_charts_and_ipos.py",
    "test_lean_guardrails.py",
    "test_living_brief.py",
    "test_macro_horizon.py",
    "test_metis_portfolio.py",
    "test_playbook.py",
    "test_playbook_swap.py",
    "test_prebuy.py",
    "test_price_target.py",
    "test_pt_builder.py",
    "test_quarterly_filings_feed.py",
    "test_quiver_supercharge.py",
    "test_tactical_signals.py",
    "test_youtube_consensus_and_prune.py",
)

FRONTEND_ROOT_FILES: tuple[str, ...] = (
    "package-lock.json",
    "postcss.config.js",
    "tailwind.config.js",
    "tsconfig.json",
    "tsconfig.node.json",
)

FRONTEND_SRC_FILES: tuple[str, ...] = (
    "AlphaMobileBottomNav.tsx",
    "AlphaStandaloneApp.tsx",
    "AlphaStandaloneSidebar.tsx",
    "alphaMain.tsx",
    "index.css",
    "vite-env.d.ts",
)

FRONTEND_DEMO_FILES: tuple[str, ...] = (
    "DemoBanner.tsx",
    "alphaDemoRouter.ts",
    "demoMedia.ts",
    "demoStore.ts",
    "emptyAppsTab.tsx",
    "emptyPlugins.ts",
    "emptySitroom.ts",
    "isDemo.ts",
    "handlers/core.ts",
    "handlers/metis.ts",
    "handlers/stocks.ts",
)

FRONTEND_PUBLIC_FILES: tuple[str, ...] = (
    "alpha-favicon.svg",
    "alpha-icon-192.png",
    "alpha-icon-512.png",
    "alpha-apple-touch-icon.png",
    "manifest-alpha.webmanifest",
    "metis/metis-idle.png",
    "metis/metis-blink.png",
    "metis/metis-speak.png",
    "metis/metis-depth.png",
    "sw.js",
)

ALPHA_VERCEL_JSON = """{
  "installCommand": "cd frontend && npm ci",
  "buildCommand": "cd frontend && npm run build:site",
  "outputDirectory": "frontend/dist-alpha-site",
  "redirects": [
    { "source": "/demo", "destination": "/demo/", "permanent": false }
  ],
  "headers": [
    {
      "source": "/demo/assets/(.*)",
      "headers": [
        { "key": "Cache-Control", "value": "public, max-age=31536000, immutable" }
      ]
    },
    {
      "source": "/screenshots/(.*)",
      "headers": [
        { "key": "Cache-Control", "value": "public, max-age=86400, stale-while-revalidate=604800" }
      ]
    }
  ]
}
"""


def _discover_optional_plugin_ids() -> Set[str]:
    """Dynamically discover optional plugin directory names without hardcoding them."""
    found: Set[str] = set()
    plugins_dir = REPO_ROOT / "backend" / "app" / "apps"
    known_builtin = set(FORBIDDEN_APP_DIRS) | {"stocks", "__pycache__"}
    if plugins_dir.exists():
        for child in plugins_dir.iterdir():
            if child.is_dir() and child.name not in known_builtin and not child.name.startswith("."):
                found.add(child.name.lower())
    return found


def _copy_tree_filtered(src: Path, dst: Path) -> None:
    def _ignore(directory: str, names: List[str]) -> Set[str]:
        return {
            n
            for n in names
            if n == "__pycache__"
            or n.endswith((".pyc", ".pyo", ".db", ".db-wal", ".db-shm", ".env"))
        }

    shutil.copytree(src, dst, ignore=_ignore, dirs_exist_ok=True)


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def export_standalone_alpha(out_dir: Path, *, clean: bool = False) -> dict:
    if clean and out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Backend
    be_app = out_dir / "backend" / "app"
    (be_app / "apps").mkdir(parents=True, exist_ok=True)
    (be_app / "core").mkdir(parents=True, exist_ok=True)
    _copy_file(REPO_ROOT / "backend/app/__init__.py", be_app / "__init__.py")
    _copy_file(REPO_ROOT / "backend/app/alpha_main.py", be_app / "alpha_main.py")
    (be_app / "main.py").write_text(ALPHA_MAIN_WRAPPER_PY, encoding="utf-8")
    (be_app / "apps" / "__init__.py").write_text("", encoding="utf-8")
    _copy_tree_filtered(REPO_ROOT / "backend/app/apps/stocks", be_app / "apps/stocks")

    for name in BACKEND_CORE_FILES:
        src = REPO_ROOT / "backend/app/core" / name
        if src.exists():
            _copy_file(src, be_app / "core" / name)
    (be_app / "core/plugins.py").write_text(PLUGINS_STUB_PY, encoding="utf-8")

    # Standalone requirements
    _copy_file(REPO_ROOT / "backend/requirements-alpha.txt", out_dir / "backend/requirements.txt")

    # Tests
    be_tests = out_dir / "backend/tests"
    be_tests.mkdir(parents=True, exist_ok=True)
    if (REPO_ROOT / "backend/pytest.ini").exists():
        _copy_file(REPO_ROOT / "backend/pytest.ini", out_dir / "backend/pytest.ini")
    (be_tests / "conftest.py").write_text(ALPHA_CONFTEST_PY, encoding="utf-8")
    for tname in ALPHA_TEST_FILES:
        tsrc = REPO_ROOT / "backend/tests" / tname
        if tsrc.exists():
            _copy_file(tsrc, be_tests / tname)

    # 2. Frontend
    fe_out = out_dir / "frontend"
    fe_out.mkdir(parents=True, exist_ok=True)
    for fname in FRONTEND_ROOT_FILES:
        src = REPO_ROOT / "frontend" / fname
        if src.exists():
            _copy_file(src, fe_out / fname)
    _copy_file(REPO_ROOT / "frontend/alpha.html", fe_out / "alpha.html")
    _copy_file(REPO_ROOT / "frontend/alpha.html", fe_out / "index.html")
    _copy_file(REPO_ROOT / "frontend/vite.alpha.config.ts", fe_out / "vite.alpha.config.ts")
    _copy_file(REPO_ROOT / "frontend/vite.alpha.demo.config.ts", fe_out / "vite.alpha.demo.config.ts")

    # Trim package.json to Alpha-only metadata & scripts
    pkg = json.loads((REPO_ROOT / "frontend/package.json").read_text(encoding="utf-8"))
    pkg["name"] = "alpha-standalone-frontend"
    pkg["version"] = "1.7.0"
    pkg["scripts"] = {
        "dev": "vite --config vite.alpha.config.ts",
        "dev:alpha": "vite --config vite.alpha.config.ts",
        "build": "tsc && vite build --config vite.alpha.config.ts",
        "build:alpha": "tsc && vite build --config vite.alpha.config.ts",
        "build:demo": "tsc && vite build --config vite.alpha.demo.config.ts",
        "build:alpha:demo": "tsc && vite build --config vite.alpha.demo.config.ts",
        "build:site": "node scripts/build-alpha-site.mjs",
        "preview": "vite preview --config vite.alpha.config.ts --outDir dist-alpha",
    }
    (fe_out / "package.json").write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
    _copy_file(
        REPO_ROOT / "frontend/scripts/build-alpha-site.mjs",
        fe_out / "scripts/build-alpha-site.mjs",
    )

    # Frontend src
    for rel in FRONTEND_SRC_FILES:
        src = REPO_ROOT / "frontend/src" / rel
        if src.exists():
            _copy_file(src, fe_out / "src" / rel)
    _copy_tree_filtered(REPO_ROOT / "frontend/src/apps/stocks", fe_out / "src/apps/stocks")

    # Core frontend (skip non-Alpha desk/sidebar/companion/AppsTab files)
    skip_core_files = {
        "registry.tsx",
        "plugins.ts",
        "components/Sidebar.tsx",
        "components/MobileBottomNav.tsx",
        "components/DeskFrameView.tsx",
        "components/DeskVideoView.tsx",
        "desk/DeskTickerBar.tsx",
        "pages/CredenzaCompanionDeck.tsx",
        "pages/DailyBriefingPage.tsx",
        "pages/system/AppsTab.tsx",
    }
    fe_core_src = REPO_ROOT / "frontend/src/core"
    for p in fe_core_src.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(fe_core_src).as_posix()
        if rel in skip_core_files:
            continue
        _copy_file(p, fe_out / "src/core" / rel)
    (fe_out / "src/core/plugins.ts").write_text(
        '''import type React from "react";
import type { AppManifest, DailyBriefingResponse } from "./types";

export interface StandaloneRouteSpec {
  hash: string;
  loadingLabel: string;
  Component: React.LazyExoticComponent<
    React.ComponentType<{ onNavigateHash: (hash: string) => void }>
  >;
}

export interface PluginQuickAction {
  id: string;
  title: string;
  subtitle: string;
  badge: string;
  hash: string;
  icon?: React.ReactNode;
}

export interface SuiteAppPlugin {
  id: string;
  manifest: AppManifest;
  standaloneRoutes?: StandaloneRouteSpec[];
  quickActions?: PluginQuickAction[];
  readOnlyPostPrefixes?: string[];
  apiSegment?: string;
  getBriefingFallbackHeadline?: (
    data: DailyBriefingResponse,
    fmtMoney: (v?: number | null, digits?: number) => string
  ) => string | null;
  getBriefingNarrativeBit?: (
    data: DailyBriefingResponse,
    fmtMoney: (v?: number | null, digits?: number) => string
  ) => string | null;
  getBriefingTickerMetric?: (
    data: DailyBriefingResponse
  ) => { label: string; value: string | number } | null;
  BriefingSection?: React.ComponentType<{
    data: DailyBriefingResponse;
    onNavigateHash: (hash: string) => void;
    fmtMoney: (v?: number | null, digits?: number) => string;
  }>;
}

export const OPTIONAL_APP_PLUGINS: SuiteAppPlugin[] = [];
''',
        encoding="utf-8",
    )

    (fe_out / "src/core/pages/system/AppsTab.tsx").write_text(
        '''import React from "react";
import type { CredenzaThemeId } from "../../themes";
import type { RegisteredAppMeta } from "../../types";

interface AppsTabProps {
  registeredApps: RegisteredAppMeta[];
  enabledApps: Record<string, boolean>;
  enabledAppCount: number;
  onToggleApp: (appId: string) => void;
  uiTheme: CredenzaThemeId;
  savedUiTheme: CredenzaThemeId;
  onSelectUiTheme: (theme: CredenzaThemeId) => void;
}

export const AppsTab: React.FC<AppsTabProps> = () => null;
''',
        encoding="utf-8",
    )

    stock_detail_out = fe_out / "src/apps/stocks/pages/StockDetailPage.tsx"
    if stock_detail_out.exists():
        sd_txt = stock_detail_out.read_text(encoding="utf-8")
        sd_txt = sd_txt.replace('"../../sitroom/api"', '"../../../demo/emptySitroom"')
        sd_txt = sd_txt.replace('"../../sitroom/types"', '"../../../demo/emptySitroom"')
        stock_detail_out.write_text(sd_txt, encoding="utf-8")

    jobs_tab_out = fe_out / "src/core/pages/system/JobsScheduleTab.tsx"
    if jobs_tab_out.exists():
        jt_txt = jobs_tab_out.read_text(encoding="utf-8")
        jt_txt = jt_txt.replace('"../../../apps/sitroom/types"', '"../../../demo/emptySitroom"')
        jt_txt = jt_txt.replace('"../../../apps/sitroom/useSitRoomRefresh"', '"../../../demo/emptySitroom"')
        jt_txt = jt_txt.replace('"../../../apps/sitroom/api"', '"../../../demo/emptySitroom"')
        jobs_tab_out.write_text(jt_txt, encoding="utf-8")

    for drel in FRONTEND_DEMO_FILES:
        src = REPO_ROOT / "frontend/src/demo" / drel
        if src.exists():
            _copy_file(src, fe_out / "src/demo" / drel)
    _copy_file(REPO_ROOT / "frontend/src/demo/alphaDemoRouter.ts", fe_out / "src/demo/demoRouter.ts")
    (fe_out / "src/demo/publicSnapshot.ts").write_text(
        '''export interface PublicBriefcaseSnapshot {
  generated_at?: string;
}

export function getPublicBriefcaseSnapshot(): PublicBriefcaseSnapshot | null {
  return null;
}

export function subscribePublicSnapshot(
  _cb: (snap: PublicBriefcaseSnapshot | null) => void
): () => void {
  return () => {};
}

export function formatSnapshotAge(_iso?: string | null): string {
  return "";
}
''',
        encoding="utf-8",
    )

    for prel in FRONTEND_PUBLIC_FILES:
        src = REPO_ROOT / "frontend/public" / prel
        if src.exists():
            _copy_file(src, fe_out / "public" / prel)

    for srel in ALPHA_SCREENSHOT_FILES:
        src = REPO_ROOT / "docs/screenshots/alpha" / srel
        if src.exists():
            _copy_file(src, out_dir / "docs/screenshots" / srel)

    # 3. Root launchers, Docker & metadata
    _copy_file(REPO_ROOT / "manage-alpha.ps1", out_dir / "manage.ps1")
    _copy_file(REPO_ROOT / "start-alpha.ps1", out_dir / "start-alpha.ps1")
    _copy_file(REPO_ROOT / "start-alpha.sh", out_dir / "start-alpha.sh")
    if (REPO_ROOT / "Dockerfile.alpha").exists():
        _copy_file(REPO_ROOT / "Dockerfile.alpha", out_dir / "Dockerfile")
    if (REPO_ROOT / ".dockerignore.alpha").exists():
        _copy_file(REPO_ROOT / ".dockerignore.alpha", out_dir / ".dockerignore")
    if (REPO_ROOT / "docker-compose.alpha.yml").exists():
        compose_txt = (REPO_ROOT / "docker-compose.alpha.yml").read_text(encoding="utf-8")
        compose_txt = compose_txt.replace("dockerfile: Dockerfile.alpha", "dockerfile: Dockerfile")
        (out_dir / "docker-compose.yml").write_text(compose_txt, encoding="utf-8")
    for meta in (".gitignore", "LICENSE"):
        src = REPO_ROOT / meta
        if src.exists():
            _copy_file(src, out_dir / meta)
    (out_dir / ".env.example").write_text(ALPHA_ENV_EXAMPLE, encoding="utf-8")
    (out_dir / ".github/workflows").mkdir(parents=True, exist_ok=True)
    (out_dir / ".github/workflows/ci.yml").write_text(ALPHA_CI_YML, encoding="utf-8")
    (out_dir / ".github/workflows/deploy-pages.yml").write_text(ALPHA_PAGES_YML, encoding="utf-8")
    (out_dir / ".github/workflows/docker.yml").write_text(ALPHA_DOCKER_YML, encoding="utf-8")
    (out_dir / "vercel.json").write_text(ALPHA_VERCEL_JSON, encoding="utf-8")
    (out_dir / "README.md").write_text(ALPHA_README_MD, encoding="utf-8")

    # 3b. Scrub optional show references when running alongside tools/sync_public.py
    _scrub_fn = None
    try:
        from .sync_public import _scrub_public_show_references as _scrub_fn
    except ImportError:
        try:
            from sync_public import _scrub_public_show_references as _scrub_fn
        except ImportError:
            _scrub_fn = None
    if _scrub_fn is not None:
        _scrub_fn(out_dir)

    # 4. Run zero-trace hygiene audit
    errors = audit_exported_tree(out_dir)
    if errors:
        raise RuntimeError("Standalone Alpha export audit failed:\n- " + "\n- ".join(errors))
    file_count = sum(1 for p in out_dir.rglob("*") if p.is_file())
    return {"out_dir": str(out_dir), "file_count": file_count, "audit_errors": []}


def audit_exported_tree(out_dir: Path) -> List[str]:
    errors: List[str] = []
    optional_ids = _discover_optional_plugin_ids()
    forbidden_dirs = set(FORBIDDEN_APP_DIRS) | optional_ids

    for p in out_dir.rglob("*"):
        rel = p.relative_to(out_dir).as_posix()
        parts_low = {part.lower() for part in p.parts}
        for app_dir in ("backend/app/apps/", "frontend/src/apps/"):
            if rel.startswith(app_dir):
                first = rel[len(app_dir) :].split("/", 1)[0].lower()
                if first in forbidden_dirs:
                    errors.append(f"Forbidden app directory exported: {rel}")
        if p.is_file():
            low_name = p.name.lower()
            if low_name.endswith((".db", ".db-wal", ".db-shm", ".db-journal", ".sqlite", ".sqlite3", ".xlsx", ".pem", ".key")):
                errors.append(f"Forbidden local data/key file exported: {rel}")
            if low_name == ".env" or (low_name.startswith(".env.") and low_name != ".env.example"):
                errors.append(f"Forbidden env file exported: {rel}")
            if p.suffix.lower() in {".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".md", ".ps1", ".sh", ".html", ".css", ".yml", ".yaml"}:
                txt = p.read_text(encoding="utf-8", errors="replace")
                if SECRET_PATTERN.search(txt):
                    errors.append(f"Potential secret detected in: {rel}")
                for opt_id in optional_ids:
                    opt_pat = re.compile(
                        rf"(?:apps[/.]{re.escape(opt_id)}\b|/api/{re.escape(opt_id)}\b|#{re.escape(opt_id)}\b|{re.escape(opt_id)}_db\b|{re.escape(opt_id)}_router\b)",
                        re.I,
                    )
                    if opt_pat.search(txt):
                        errors.append(f"Optional plugin reference ({opt_id}) leaked in: {rel}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Export clean Standalone Alpha repository tree.")
    parser.add_argument("--out", type=Path, required=True, help="Destination directory for export.")
    parser.add_argument("--clean", action="store_true", help="Remove destination directory before exporting.")
    args = parser.parse_args()
    res = export_standalone_alpha(args.out.resolve(), clean=args.clean)
    print(f"Exported Standalone Alpha: {res['file_count']} files -> {res['out_dir']} (0 audit errors)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
