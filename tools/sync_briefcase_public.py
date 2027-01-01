#!/usr/bin/env python3
"""Materialize a clean, zero-trace Standalone Briefcase repository export.

Usage:
    python tools/sync_briefcase_public.py --out /path/to/briefcase
    python tools/sync_briefcase_public.py --out /path/to/briefcase --clean
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
from typing import List, Set

REPO_ROOT = Path(__file__).resolve().parent.parent

# Core backend modules required by Standalone Briefcase (allowlist only — zero sibling apps)
BACKEND_CORE_FILES: tuple[str, ...] = (
    "__init__.py",
    "agent_router.py",
    "agent_runtime.py",
    "agent_toolkits.py",
    "alpha_lock.py",
    "atlas_scraper.py",
    "backup_vault.py",
    "cache_utils.py",
    "clips.py",
    "curated_lists.py",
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
    "omnisearch.py",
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
    "stocks",
    "trips",
    "watchroom",
)

SECRET_PATTERN = re.compile(
    r"AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z]{20,}|ghp_[0-9A-Za-z]{20,}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"
)

PLUGINS_STUB_PY = '''"""No-op optional plugin loader for Standalone Briefcase."""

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
    backup_db_paths: Dict[str, Any] = field(default_factory=dict)


def discover_app_plugins() -> List[AppPlugin]:
    return []


def get_app_plugin(app_id: str) -> Optional[AppPlugin]:
    return None
'''

BRIEFCASE_MAIN_WRAPPER_PY = '''"""Compatibility entrypoint forwarding to standalone Briefcase app."""

from .briefcase_main import app

__all__ = ["app"]
'''

BRIEFCASE_CONFTEST_PY = '''"""Pytest isolation fixture for Standalone Briefcase tests."""

from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("BRIEFCASE_STANDALONE", "1")
os.environ.setdefault("CREDENZA_APP_SCOPE", "briefcase")
os.environ.setdefault("CREDENZA_TESTING", "1")

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest

from app.core import database, runtime_scope


@pytest.fixture(autouse=True)
def _isolate_briefcase_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "briefcase_test.db"
    monkeypatch.setenv("BRIEFCASE_STANDALONE", "1")
    monkeypatch.setenv("CREDENZA_APP_SCOPE", "briefcase")
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    monkeypatch.setenv("BRIEFCASE_DB_PATH", str(db_file))
    monkeypatch.setattr(database, "DB_PATH", db_file)
    runtime_scope.set_app_scope_override(None)
    database.init_db()
    yield
    runtime_scope.set_app_scope_override(None)
'''

BRIEFCASE_ENV_EXAMPLE = """# Standalone Briefcase configuration
BRIEFCASE_STANDALONE=1
CREDENZA_APP_SCOPE=briefcase
PORT=8086
# BRIEFCASE_DATA_DIR=/data

# Optional access token gate for VPS / reverse-proxy self-hosting
# When set, all /api/* endpoints (except /api/health & unlock) require this token.
BRIEFCASE_ACCESS_TOKEN=

# Optional cloud & local AI providers
GEMINI_API_KEY=
FIRECRAWL_API_KEY=
# ATLAS_SCRAPER_URL=http://127.0.0.1:8004
"""

BRIEFCASE_README_MD = r"""<div align="center">
  <img src="frontend/public/briefcase-icon-192.png" width="84" height="84" alt="Briefcase Tactical Globe logo" />
  <h1>Briefcase — OSINT &amp; Global Intelligence Terminal</h1>
  <p><strong>Local-first tactical Command Map, multi-stream convergence radar, persistent investigation dossiers, Active Theater SitReps, Homeland Watch, and Mnemosyne v2.5 local or cloud AI briefings.</strong></p>

  <p>
    <a href="https://github.com/dkokoska/briefcase/actions/workflows/ci.yml"><img src="https://github.com/dkokoska/briefcase/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <a href="https://dkokoska.github.io/briefcase/"><img src="https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-be123c?logo=githubpages&logoColor=white" alt="Live Demo" /></a>
    <a href="https://github.com/dkokoska/briefcase/pkgs/container/briefcase"><img src="https://img.shields.io/badge/GHCR-ghcr.io%2Fdkokoska%2Fbriefcase-e11d48?logo=docker&logoColor=white" alt="GHCR Docker Image" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-9f1239" alt="MIT License" /></a>
  </p>

  <p>
    <a href="https://dkokoska.github.io/briefcase/"><strong>Launch Live Browser Demo</strong></a> ·
    <a href="#screenshots">Screenshots</a> ·
    <a href="#quick-start">Quick Start</a> ·
    <a href="#features">Features</a> ·
    <a href="#data-sources--feeds">Data Sources</a> ·
    <a href="#configuration--data">Configuration &amp; Data</a>
  </p>
</div>

![Briefcase — Command Map & Global OSINT Terminal](docs/screenshots/01-briefcase-map.png)

---

## Features

| Area | What Briefcase Includes |
| --- | --- |
| **Command Map &amp; Timeline Scrubber** | Interactive Leaflet dark tactical map with conflict incidents, strategic chokepoints &amp; corridors, ADS-B military air tracks, GPS jamming zones, seismic/wildfire hazards, and a time-window scrubber |
| **Situation Desk &amp; Convergence Radar** | Daily global posture briefs with intraday delta check-ins, z-score multi-stream convergence alerts across RSS, telemetry, and military air activity, plus keyword escalation watch rules |
| **Investigation Dossiers** | Persistent case files where you pin articles, telemetry anomalies, and analyst notes — synthesize briefs on demand and export as **Markdown (`.md`)** or **Print / Save PDF** |
| **Active Theaters &amp; Prediction Odds** | Theater-level SitReps with **`.md` / PDF export**, 7D event volume timelines, category breakdowns, **Polymarket** &amp; **Kalshi** odds, and custom watch theaters with GDELT query tuning |
| **Homeland Watch &amp; Local Safety** | Ground-Truth vs. Social Chatter corroboration, FEMA disaster declarations, DHS NTAS bulletins, CISA ICS advisories, Federal Directives dossier analysis, and ZIP/state-scoped NWS active alerts |
| **OSINT Wire &amp; Video Briefings** | Curated RSS feeds with **OPML import/export** and local fallback support, corroborated event cluster briefs, and YouTube Atom video feeds with on-demand AI executive summaries |
| **Threat Cross-Check Calibration** | Four-pillar calibration comparing OSINT media intensity, prediction market odds, macro proxy spreads, and hard physical telemetry (State Dept, ReliefWeb, GDACS, CISA KEV, IODA) |
| **Whisper Agent &amp; Scoped Metis** | Tool-grounded OSINT analyst plus scoped **Metis** (**Mnemosyne v2.5** — dedicated `metis.db`, bi-temporal memory, Zettelkasten knowledge graph, 4-stage sleep consolidation, Desk Pad Markdown, unified tool routing, reminders/tasks, web search &amp; scrape, optional Gmail/Telegram comms) |
| **Dark-Native Terminal UX** | **15 dark themes**, surface zoom scaling, **`/` or `Ctrl+J`** Quick Jump, `g m/d/c/t/h/n/v/w/s` chords, **`?`** Shortcuts sheet, installable PWA with service worker, and optional **`BRIEFCASE_ACCESS_TOKEN`** gate |

---

## Screenshots

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Situation Desk &amp; Convergence Radar</strong><br/>
      <sub>Daily global intelligence brief, intraday delta check-ins, multi-stream z-score convergence alerts &amp; watch rules</sub><br/><br/>
      <img src="docs/screenshots/02-briefcase-desk.png" alt="Briefcase Situation Desk and Convergence Radar" />
    </td>
    <td width="50%" valign="top">
      <strong>Investigation Dossiers</strong><br/>
      <sub>Persistent case vaults pinning articles, telemetry anomalies &amp; analyst notes with on-demand AI case synthesis</sub><br/><br/>
      <img src="docs/screenshots/03-briefcase-dossiers.png" alt="Briefcase Investigation Dossiers" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Active Theaters &amp; SitReps</strong><br/>
      <sub>Theater escalation scoring, 7D volume timelines, Polymarket/Kalshi odds &amp; structured theater SitReps</sub><br/><br/>
      <img src="docs/screenshots/04-briefcase-theaters.png" alt="Briefcase Active Theaters and SitReps" />
    </td>
    <td width="50%" valign="top">
      <strong>Homeland Watch &amp; Local Safety</strong><br/>
      <sub>Ground-truth vs. chatter calibration, FEMA/NTAS/CISA ICS feeds, federal directives &amp; NWS local safety alerts</sub><br/><br/>
      <img src="docs/screenshots/05-briefcase-homeland.png" alt="Briefcase Homeland Watch and Local Safety" />
    </td>
  </tr>
</table>

---

## Quick Start

### 1. Try the Live Site & Browser Demo (Zero Install)
Open **[https://intelbriefs.com](https://intelbriefs.com)** (live public OSINT snapshot + browser terminal at `/demo/`) or the GitHub Pages mirror **[https://dkokoska.github.io/briefcase/](https://dkokoska.github.io/briefcase/)** — runs entirely in your browser with state stored in `localStorage`.

### 2. Docker (One Command)
```bash
# Run the prebuilt image (no local build required)
docker run -d --name briefcase -p 8086:8086 -v briefcase_data:/data ghcr.io/dkokoska/briefcase:latest

# Or build locally with Docker Compose
cp .env.example .env  # optional
docker compose up -d --build
```
Open `http://127.0.0.1:8086`. Your SQLite database (`briefcase.db`) persists in `/data`.

### 3. macOS / Linux
```bash
./start-briefcase.sh
```
Auto-creates `backend/.venv`, installs dependencies, builds the frontend if needed, and serves on `http://127.0.0.1:8086`.

### 4. Windows / Manual
```powershell
.\start-briefcase.ps1
# or manage lifecycle: .\manage.ps1 start|stop|restart|rebuild|status|logs|dev
```
Or run manually:
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
$env:BRIEFCASE_STANDALONE="1"
$env:CREDENZA_APP_SCOPE="briefcase"
uvicorn app.main:app --host 0.0.0.0 --port 8086
```
```powershell
cd frontend
npm ci
npm run build
# or dev server on :5175 proxying /api -> :8086
npm run dev
```

---

## Data Sources &amp; Feeds

### Built-In (Zero API Keys Required)

| Domain | Sources |
| --- | --- |
| **Conflict &amp; Event Mapping** | **GDELT Project** (`GEO 2.0` &amp; `DOC 2.0` APIs) — global event geocoding, volume timelines &amp; tone tracking |
| **Air Tracks &amp; GNSS Jamming** | **ADS-B.lol** (`/v2/mil`) — military aircraft patrol/tanker/recon tracks &amp; NACp GPS degradation clusters |
| **Physical &amp; Space Hazards** | **USGS Earthquakes** (`M4.5+` GeoJSON), **NASA EONET** (wildfires, volcanoes, storms), **NOAA SWPC** (planetary Kp index &amp; alerts) |
| **Outages &amp; Official Advisories** | **IODA** (Georgia Tech internet outages), **U.S. State Dept** (Travel Advisories RSS), **ReliefWeb**, **GDACS**, **CISA** (KEV catalog &amp; ICS advisories) |
| **Homeland &amp; Federal Filings** | **FEMA** OpenFEMA disaster declarations, **DHS NTAS** XML feed, **Federal Register API**, **NWS Active Alerts** (`api.weather.gov`) |
| **Prediction Markets &amp; Media** | **Polymarket** &amp; **Kalshi** event odds, curated RSS wires, and **YouTube** Atom feeds &amp; transcripts |

### Optional Enhancements

- **Local AI (Free):** Ollama / `llama-server` (strict local privacy mode for triage, briefs &amp; Whisper Agent)
- **`GEMINI_API_KEY`:** Cloud Gemini briefs, video summaries, dossier synthesis, and Metis Live Voice
- **`FIRECRAWL_API_KEY`:** JS-rendered web extraction for deeper source reading
- **ACLED Account:** Optional regional conflict event density overlay (configured inside System Settings)
- **`ATLAS_SCRAPER_URL`:** Optional local headless-browser fallback scraper for RSS/web pages behind bot walls

> *Note: All external feeds are cached locally in SQLite to stay polite to public endpoints. Availability depends on upstream providers.*

---

## Configuration &amp; Data

All data stays strictly on your machine:
- **`briefcase.db`** — System Settings (AI model preferences, dark theme, optional API keys, scheduler intervals), custom theaters, RSS feeds, watch rules, investigation dossiers, and cached briefs.
- **`metis.db`** — dedicated **Mnemosyne v2.5** memory store (episodes, Zettelkasten notes/links, Desk Pad notes, debates &amp; rituals).
- **`BRIEFCASE_DATA_DIR`** — optional env var to store all SQLite files in a dedicated directory (used by Docker at `/data`).
- **`BRIEFCASE_ACCESS_TOKEN`** — optional env var to lock `/api/*` behind a Bearer token / HTTP-only session cookie prompt when hosting on a VPS or reverse proxy.

Copy `.env.example` to `.env` if you prefer setting optional keys via environment variables instead of the **System Settings** UI. Every API key is optional — Briefcase works out of the box with zero cloud keys.

---

## Architecture &amp; Testing

```text
backend/
  app/briefcase_main.py  # Standalone FastAPI entrypoint (serves built SPA + API)
  app/apps/sitroom/      # Command Map, convergence, dossiers, theaters, homeland, telemetry
  app/core/              # SQLite settings, scheduler, local/cloud LLM router, Metis & Whisper
  tests/                 # Isolated pytest suite (zero live network calls)
frontend/
  src/BriefcaseStandaloneApp.tsx  # Standalone shell, sidebar, mobile bottom nav & settings
  src/apps/sitroom/               # Leaflet Command Map, Desk, Dossiers, Theaters, Homeland, OSINT
  src/demo/                       # Static browser demo router for GitHub Pages
```

```bash
cd backend && python -m pytest -v
cd frontend && npm run build && npm run build:demo
```

---

## Disclaimer

Briefcase is an open-source personal OSINT research and situational-awareness tool built solely on public feeds. Automated classifications, escalation scores, and AI-generated briefs may contain inaccuracies or lag real-world events — always verify against primary sources.
"""

BRIEFCASE_CI_YML = """name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  backend:
    name: Backend Pytest
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
      - name: Install backend dependencies
        working-directory: backend
        run: pip install -r requirements.txt
      - name: Run Briefcase tests
        working-directory: backend
        env:
          BRIEFCASE_STANDALONE: "1"
          CREDENZA_APP_SCOPE: briefcase
          CREDENZA_TESTING: "1"
        run: pytest -v

  frontend:
    name: Frontend Build & Demo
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
      - name: Build Briefcase, Demo & Site
        working-directory: frontend
        run: |
          npm run build
          npm run build:demo
          npm run build:site
"""

BRIEFCASE_PAGES_YML = """name: Deploy GitHub Pages Demo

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
    name: Build Static Briefcase Demo
    if: github.repository == 'dkokoska/briefcase'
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
        working-directory: frontend/dist-briefcase-demo
        run: |
          touch .nojekyll
          cp index.html 404.html
      - name: Upload Pages artifact
        uses: actions/upload-pages-artifact@v5
        with:
          path: frontend/dist-briefcase-demo

  deploy:
    name: Deploy to GitHub Pages
    needs: build
    if: github.repository == 'dkokoska/briefcase'
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - name: Deploy to GitHub Pages
        id: deployment
        uses: actions/deploy-pages@v5
"""

BRIEFCASE_DOCKER_YML = """name: Publish Docker Image (GHCR)

on:
  push:
    tags: ["v*"]
  workflow_dispatch:

permissions:
  contents: read
  packages: write

jobs:
  docker:
    name: Build & Push ghcr.io/dkokoska/briefcase
    if: github.repository == 'dkokoska/briefcase'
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
          images: ghcr.io/dkokoska/briefcase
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

BRIEFCASE_TEST_FILES: tuple[str, ...] = (
    "test_briefcase_standalone.py",
    "test_sitroom.py",
    "test_sitroom_synthesis_alerts.py",
)

FRONTEND_ROOT_FILES: tuple[str, ...] = (
    "package-lock.json",
    "postcss.config.js",
    "tailwind.config.js",
    "tsconfig.json",
    "tsconfig.node.json",
)

FRONTEND_SRC_FILES: tuple[str, ...] = (
    "BriefcaseStandaloneApp.tsx",
    "briefcaseMain.tsx",
    "index.css",
    "vite-env.d.ts",
)

BRIEFCASE_SCREENSHOT_FILES: tuple[str, ...] = (
    "01-briefcase-map.png",
    "02-briefcase-desk.png",
    "03-briefcase-dossiers.png",
    "04-briefcase-theaters.png",
    "05-briefcase-homeland.png",
)

FRONTEND_PUBLIC_FILES: tuple[str, ...] = (
    "briefcase-favicon.svg",
    "briefcase-icon-192.png",
    "briefcase-icon-512.png",
    "briefcase-apple-touch-icon.png",
    "manifest-briefcase.webmanifest",
    "briefcase-public-snapshot.json",
    "metis/metis-idle.png",
    "metis/metis-blink.png",
    "metis/metis-speak.png",
    "metis/metis-depth.png",
    "sw.js",
)

FRONTEND_DEMO_FILES: tuple[str, ...] = (
    "DemoBanner.tsx",
    "briefcaseDemoRouter.ts",
    "demoMedia.ts",
    "demoStore.ts",
    "emptyAppsTab.tsx",
    "emptyPlugins.ts",
    "emptySitroom.ts",
    "isDemo.ts",
    "publicSnapshot.ts",
    "handlers/core.ts",
    "handlers/metis.ts",
    "handlers/sitroom.ts",
)

BRIEFCASE_VERCEL_JSON = """{
  "installCommand": "cd frontend && npm ci",
  "buildCommand": "cd frontend && npm run build:site",
  "outputDirectory": "frontend/dist-briefcase-site",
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

BRIEFCASE_SNAPSHOT_API_MJS = """export default async function handler(req, res) {
  if (req.method !== "GET" && req.method !== "HEAD") {
    res.status(405).json({ error: "method_not_allowed" });
    return;
  }
  const rawUrl = (process.env.PUBLIC_SNAPSHOT_BLOB_URL || "").trim();
  if (!rawUrl) {
    res.setHeader("Cache-Control", "no-store");
    res.status(404).json({ error: "snapshot_unavailable" });
    return;
  }
  let parsed;
  try {
    parsed = new URL(rawUrl);
  } catch {
    res.status(500).json({ error: "invalid_snapshot_url" });
    return;
  }
  if (
    parsed.protocol !== "https:" ||
    !parsed.hostname.endsWith(".public.blob.vercel-storage.com")
  ) {
    res.status(500).json({ error: "disallowed_snapshot_host" });
    return;
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5000);
  try {
    const upstream = await fetch(parsed.href, {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!upstream.ok) {
      res.setHeader("Cache-Control", "no-store");
      res.status(502).json({ error: "upstream_error" });
      return;
    }
    const text = await upstream.text();
    res.setHeader("Content-Type", "application/json; charset=utf-8");
    res.setHeader("Cache-Control", "public, s-maxage=300, stale-while-revalidate=3600");
    res.status(200).send(text);
  } catch {
    res.setHeader("Cache-Control", "no-store");
    res.status(502).json({ error: "upstream_timeout" });
  } finally {
    clearTimeout(timer);
  }
}
"""

EMPTY_ALPHA_PIN_MODAL_TSX = '''import React from "react";

interface AlphaPinModalProps {
  open: boolean;
  pinEnabled?: boolean;
  onClose: () => void;
  onSavedToast?: (tone: "ok" | "err", message: string) => void;
}

export const AlphaPinModal: React.FC<AlphaPinModalProps> = () => null;
'''

SKIP_CORE_FILES: set[str] = {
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


def _discover_optional_plugin_ids() -> Set[str]:
    """Dynamically discover optional plugin directory names without hardcoding them."""
    found: Set[str] = set()
    plugins_dir = REPO_ROOT / "backend" / "app" / "apps"
    known_builtin = set(FORBIDDEN_APP_DIRS) | {"sitroom", "__pycache__"}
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


def export_standalone_briefcase(out_dir: Path, *, clean: bool = False) -> dict:
    if clean and out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Backend
    be_app = out_dir / "backend" / "app"
    (be_app / "apps").mkdir(parents=True, exist_ok=True)
    (be_app / "core").mkdir(parents=True, exist_ok=True)
    _copy_file(REPO_ROOT / "backend/app/__init__.py", be_app / "__init__.py")
    _copy_file(REPO_ROOT / "backend/app/briefcase_main.py", be_app / "briefcase_main.py")
    (be_app / "main.py").write_text(BRIEFCASE_MAIN_WRAPPER_PY, encoding="utf-8")
    (be_app / "apps" / "__init__.py").write_text("", encoding="utf-8")
    _copy_tree_filtered(REPO_ROOT / "backend/app/apps/sitroom", be_app / "apps/sitroom")

    for name in BACKEND_CORE_FILES:
        src = REPO_ROOT / "backend/app/core" / name
        if src.exists():
            _copy_file(src, be_app / "core" / name)
    (be_app / "core/plugins.py").write_text(PLUGINS_STUB_PY, encoding="utf-8")

    # Standalone requirements
    _copy_file(REPO_ROOT / "backend/requirements-briefcase.txt", out_dir / "backend/requirements.txt")

    # Tests
    be_tests = out_dir / "backend/tests"
    be_tests.mkdir(parents=True, exist_ok=True)
    if (REPO_ROOT / "backend/pytest.ini").exists():
        _copy_file(REPO_ROOT / "backend/pytest.ini", out_dir / "backend/pytest.ini")
    (be_tests / "conftest.py").write_text(BRIEFCASE_CONFTEST_PY, encoding="utf-8")
    for tname in BRIEFCASE_TEST_FILES:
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
    _copy_file(REPO_ROOT / "frontend/briefcase.html", fe_out / "briefcase.html")
    _copy_file(REPO_ROOT / "frontend/briefcase.html", fe_out / "index.html")
    _copy_file(REPO_ROOT / "frontend/vite.briefcase.config.ts", fe_out / "vite.briefcase.config.ts")
    _copy_file(REPO_ROOT / "frontend/vite.briefcase.demo.config.ts", fe_out / "vite.briefcase.demo.config.ts")

    # Trim package.json to Briefcase-only metadata & scripts
    pkg = json.loads((REPO_ROOT / "frontend/package.json").read_text(encoding="utf-8"))
    pkg["name"] = "briefcase-standalone-frontend"
    pkg["version"] = "1.6.0"
    pkg["scripts"] = {
        "dev": "vite --config vite.briefcase.config.ts",
        "dev:briefcase": "vite --config vite.briefcase.config.ts",
        "build": "tsc && vite build --config vite.briefcase.config.ts",
        "build:briefcase": "tsc && vite build --config vite.briefcase.config.ts",
        "build:demo": "tsc && vite build --config vite.briefcase.demo.config.ts",
        "build:briefcase:demo": "tsc && vite build --config vite.briefcase.demo.config.ts",
        "build:site": "node scripts/build-briefcase-site.mjs",
        "preview": "vite preview --config vite.briefcase.config.ts --outDir dist-briefcase",
    }
    (fe_out / "package.json").write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
    _copy_file(
        REPO_ROOT / "frontend/scripts/build-briefcase-site.mjs",
        fe_out / "scripts/build-briefcase-site.mjs",
    )

    for rel in FRONTEND_SRC_FILES:
        src = REPO_ROOT / "frontend/src" / rel
        if src.exists():
            _copy_file(src, fe_out / "src" / rel)
    _copy_tree_filtered(REPO_ROOT / "frontend/src/apps/sitroom", fe_out / "src/apps/sitroom")

    fe_core_src = REPO_ROOT / "frontend/src/core"
    for p in fe_core_src.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(fe_core_src).as_posix()
        if rel in SKIP_CORE_FILES:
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

    # Stub AlphaPinModal import in SystemSettingsPage so sibling stocks dir is never exported
    sys_settings_out = fe_out / "src/core/pages/SystemSettingsPage.tsx"
    if sys_settings_out.exists():
        stub_path = fe_out / "src/demo/emptyAlphaPinModal.tsx"
        stub_path.parent.mkdir(parents=True, exist_ok=True)
        stub_path.write_text(EMPTY_ALPHA_PIN_MODAL_TSX, encoding="utf-8")
        ss_txt = sys_settings_out.read_text(encoding="utf-8")
        ss_txt = ss_txt.replace('"../../apps/stocks/components/AlphaPinModal"', '"../../demo/emptyAlphaPinModal"')
        sys_settings_out.write_text(ss_txt, encoding="utf-8")

    for drel in FRONTEND_DEMO_FILES:
        src = REPO_ROOT / "frontend/src/demo" / drel
        if src.exists():
            _copy_file(src, fe_out / "src/demo" / drel)
    _copy_file(REPO_ROOT / "frontend/src/demo/briefcaseDemoRouter.ts", fe_out / "src/demo/demoRouter.ts")

    for prel in FRONTEND_PUBLIC_FILES:
        src = REPO_ROOT / "frontend/public" / prel
        if src.exists():
            _copy_file(src, fe_out / "public" / prel)

    for srel in BRIEFCASE_SCREENSHOT_FILES:
        src = REPO_ROOT / "docs/screenshots/briefcase" / srel
        if src.exists():
            _copy_file(src, out_dir / "docs/screenshots" / srel)

    # 3. Root launchers, Docker & metadata
    _copy_file(REPO_ROOT / "start-briefcase.sh", out_dir / "start-briefcase.sh")
    if (REPO_ROOT / "manage-briefcase.ps1").exists():
        _copy_file(REPO_ROOT / "manage-briefcase.ps1", out_dir / "manage.ps1")
    if (REPO_ROOT / "start-briefcase.ps1").exists():
        _copy_file(REPO_ROOT / "start-briefcase.ps1", out_dir / "start-briefcase.ps1")
    if (REPO_ROOT / "Dockerfile.briefcase").exists():
        _copy_file(REPO_ROOT / "Dockerfile.briefcase", out_dir / "Dockerfile")
    if (REPO_ROOT / ".dockerignore.briefcase").exists():
        _copy_file(REPO_ROOT / ".dockerignore.briefcase", out_dir / ".dockerignore")
    if (REPO_ROOT / "docker-compose.briefcase.yml").exists():
        compose_txt = (REPO_ROOT / "docker-compose.briefcase.yml").read_text(encoding="utf-8")
        compose_txt = compose_txt.replace("dockerfile: Dockerfile.briefcase", "dockerfile: Dockerfile")
        (out_dir / "docker-compose.yml").write_text(compose_txt, encoding="utf-8")
    for meta in (".gitignore", "LICENSE"):
        src = REPO_ROOT / meta
        if src.exists():
            _copy_file(src, out_dir / meta)
    (out_dir / ".env.example").write_text(BRIEFCASE_ENV_EXAMPLE, encoding="utf-8")
    (out_dir / ".github/workflows").mkdir(parents=True, exist_ok=True)
    (out_dir / ".github/workflows/ci.yml").write_text(BRIEFCASE_CI_YML, encoding="utf-8")
    (out_dir / ".github/workflows/deploy-pages.yml").write_text(BRIEFCASE_PAGES_YML, encoding="utf-8")
    (out_dir / ".github/workflows/docker.yml").write_text(BRIEFCASE_DOCKER_YML, encoding="utf-8")
    (out_dir / "vercel.json").write_text(BRIEFCASE_VERCEL_JSON, encoding="utf-8")
    (out_dir / "api").mkdir(parents=True, exist_ok=True)
    (out_dir / "api/snapshot.mjs").write_text(BRIEFCASE_SNAPSHOT_API_MJS, encoding="utf-8")
    (out_dir / "README.md").write_text(BRIEFCASE_README_MD, encoding="utf-8")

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
        raise RuntimeError("Standalone Briefcase export audit failed:\n- " + "\n- ".join(errors))
    file_count = sum(1 for p in out_dir.rglob("*") if p.is_file())
    return {"out_dir": str(out_dir), "file_count": file_count, "audit_errors": []}


def audit_exported_tree(out_dir: Path) -> List[str]:
    errors: List[str] = []
    optional_ids = _discover_optional_plugin_ids()
    forbidden_dirs = set(FORBIDDEN_APP_DIRS) | optional_ids

    for p in out_dir.rglob("*"):
        rel = p.relative_to(out_dir).as_posix()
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
    parser = argparse.ArgumentParser(description="Export clean Standalone Briefcase repository tree.")
    parser.add_argument("--out", type=Path, required=True, help="Destination directory for export.")
    parser.add_argument("--clean", action="store_true", help="Remove destination directory before exporting.")
    args = parser.parse_args()
    res = export_standalone_briefcase(args.out.resolve(), clean=args.clean)
    print(f"Exported Standalone Briefcase: {res['file_count']} files -> {res['out_dir']} (0 audit errors)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
