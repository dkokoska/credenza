# Credenza

[![CI](https://github.com/dkokoska/credenza/actions/workflows/ci.yml/badge.svg)](https://github.com/dkokoska/credenza/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](backend/requirements.txt)
[![React 18 + Vite](https://img.shields.io/badge/React-18-61DAFB.svg)](frontend/package.json)

**Credenza** is a local-first personal app suite built on **FastAPI**, **SQLite**, and **React + TypeScript + Tailwind CSS**. Ten focused everyday workspaces live behind one collapsible sidebar, alongside **Metis** (suite-wide AI mentor, Live Voice, SSE streaming, proactive briefings, and optional Gmail/Telegram comms), native **Local LLM (Ollama / Gemma 4)** routing, and a **Dual-Monitor Companion Deck** (`#/companion`) — zero cloud accounts, zero telemetry, and everything stored locally on your machine.

---

## Apps at a Glance (A–Z)

| App | Domain | Works Out of the Box (Keyless) | Optional AI / API Enhancements |
|---|---|---|---|
| **Alpha** | Quantitative Equity Terminal | S&P 500 screening & Quant Heatmap, multi-factor composite scoring, multi-anchor Price Target engine, 23×5 Opening Tape, Endgame scenarios, 2–5D Tactical Outlook & Bargain Radar, synced OHLCV charts, technical S/R levels, SEC EDGAR Form 4 & filings, multi-tranche Pre-Buy Pad, Portfolio P&L w/ next dividend dates, Closed Trades scorecard & 2-tier 60s/5m refresh | Local LLM / Gemini AI memos, copilot, YouTube video & AI News Pulse triage |
| **Briefcase** | Global Conflict & OSINT Tracker | Interactive Leaflet tactical map, Global + Americas/LatAm & US Domestic theaters, emerging theater discovery, custom theaters, geocoded OSINT pins, watch-rule escalation tracking & market proxy impact | Local LLM / Gemini 2-Minute President's Daily Brief & theater SitRep regeneration |
| **Bullpen** | Roto Draft & Statcast Lab | Blended preseason projections, 5x5 Roto auction dollars, live Snake / NFBC Draft Champions board, Statcast Breakout Radar & Scratch Pad | Gemini draft-room advisor & YouTube transcript breakdowns |
| **Chef** | Recipe Vault & Kitchen Companion | Full-text FTS5 search across bulk GitHub / Kaggle / JSON / URL recipe imports, What's for Dinner smart filters (cuisine, prep time, calories, favorites), editable Quick Add, tablet-friendly Cook Mode, grocery list & pantry staples | Local Ollama + FLUX Schnell batch dish photography & Gemini meal-pitch / recipe builder |
| **Darkroom** | Photo Archive, Studio & AI Lab | Configurable local vault root, RAW/HEIC/MP4 support, multi-axis sort & loupe viewer, parallel move-tracking vault rescan, 60fps non-destructive canvas recipes, offline GPS reverse geocoding, keyless Esri/OSM Photo Map, perceptual `dHash` burst culling, Wi-Fi QR phone drop w/ live upload progress & Takeout importer | Local Gemma 4 E4B Vision/OCR & burst picker (configurable batch size), Nano Banana 2.1 AI Lab, Wayfinder scrapbooks, Parlor photo packs & Tube TV cast |
| **Inkwell** | AI Rubric & Writing Coach | Custom/`.docx` rubric & assignment management, local stylometric analysis (burstiness, readability) & grading history | Gemini rubric-aligned grading, annotated feedback & scan OCR |
| **Parlor** | Couch Puzzles & 2-Device Wi-Fi Play | 7 real-time 2-device Wi-Fi games (**Connections**, **Crosswords** w/ picture packs, **Spectrum**, **Sudoku**, **Trivia Duel**, **Word Hunt**, **Wordle**) | Gemini Custom Theme Studio & spoiler-free Game Master coach |
| **Sidequest** | Game Maps, Crafting & Steam Atlas | Multi-game interactive world maps, custom glowing pins, live player telemetry, crafting dependency trees, tech tree, quest log, compendium & Steam library scanner | Gemini spoiler-free Guide Agent & AI game bootstrapper |
| **Tube** | Streaming Hub & Living Room Remotes | TVMaze discovery, live ESPN favorite-team tickers & GameCenter, queue/backlog manager & Fire TV (ADB) / Google TV remotes | TMDB catalog, US In Theaters, watch-provider tags & Watch Agent |
| **Wayfinder** | U.S. Vacation & Attractions Planner | Multi-day itinerary builder, OSRM route geometry & Leaflet maps, Open-Meteo climate/forecast, MLB/MiLB/ESPN game finder & `.ics` export | Google Places, Ticketmaster live events & Gemini Live Voice |

### Suite Platform Layer
- **Metis Mentor (Sidebar & `#/companion`):** Suite-wide AI Chief-of-Staff with SSE token streaming, context-aware dynamic tool pruning, Fast/Deep mode toggle, scaled Dock typography, interactive nudge response capture, `"Metis"` / `"Good morning, Metis"` / `"How was our day, Metis"` wake triggers, Gemini Live Voice, offline audio synthesis, synced Desk timers, self-updating memory, and optional Gmail (IMAP/SMTP or OAuth2) + Telegram Bot comms.
- **Credenza Companion Deck (`#/companion`):** Secondary-display experience (tuned for `2560×720`) featuring Desk Fallback (clock, weather, synced timer, portfolio/sports tickers, Ask AI), 24/7 Live Video Hub, lossless Spotify Music cockpit, panoramic Darkroom Frame (triptych/filmstrip), and live Sidequest companion map.
- **Local AI & Unified Scheduler:** Native **Ollama** adapter (supporting models such as **Gemma 4 E4B**) with per-app local/cloud routing, configurable background batch sizes (Chef FLUX photography & Darkroom Vision tagging), and SQLite-persisted job telemetry across restarts.

---

## Screenshots Showcase

### 1. Alpha — Quantitative Equity Analysis Terminal
![Alpha dashboard showing 23×5 Opening Tape, portfolio summary, macro sentiment, 2–5D Tactical Outlook, and Bargain & Capitulation Radar](docs/screenshots/01-alpha.png)

### 2. Alpha — S&P 500 Quant Heatmap
![Alpha Global Market Data view showing the interactive 500-equity S&P 500 Quant Heatmap treemap](docs/screenshots/01b-alpha-heatmap.png)

### 3. Briefcase — Global Conflict & OSINT Tracker
![Briefcase Tactical Dark Leaflet map with geocoded OSINT pins, Global and Americas theaters, Watch Alerts ticker, and Live Dispatches](docs/screenshots/02-briefcase.png)

### 4. Bullpen — Roto Draft & Statcast Lab
![Bullpen Preseason Roto Player Rater table with blended consensus projections and active Draft Champions status](docs/screenshots/03-bullpen.png)

### 5. Chef — Recipe Vault & Kitchen Companion
![Chef Recipe Vault with FTS5 search, nutrition macros, favorites, and FLUX-rendered dish photography](docs/screenshots/04-chef.png)

### 6. Darkroom — Photo Archive, Studio & AI Lab
![Darkroom Timeline view showing portable vault management, camera/location facets, culling flags, and ratings](docs/screenshots/05-darkroom.png)

### 7. Inkwell — AI Rubric & Writing Coach
![Inkwell Post-Grading Review Studio showing rubric scoring, AI stylometric authorship check, and student feedback](docs/screenshots/06-inkwell.png)

### 8. Parlor — Couch Puzzles & 2-Device Wi-Fi Play
![Parlor Couch Lobby showing all 7 alphabetical games, generic LAN phone URL, and active Wi-Fi rooms](docs/screenshots/07-parlor.png)

### 9. Sidequest — Interactive Game Maps, Crafting & Steam Atlas
![Sidequest multi-game atlas showing Palworld Palpagos map clusters and discovery progress](docs/screenshots/08-sidequest.png)

### 10. Tube — Streaming Hub & Living Room TV Remotes
![Tube Discover catalog grid with poster artwork, upcoming sports ticker, and streaming service badges](docs/screenshots/09-tube.png)

### 11. Wayfinder — U.S. Vacation, Sports & Attractions Planner
![Wayfinder Chicago itinerary and Day 1 interactive OpenStreetMap + OSRM route map](docs/screenshots/10-wayfinder.png)

### 12. Credenza Companion Deck & Metis Suite Mentor (2560×720 Dual-Monitor)
![Credenza 2560×720 Dual-Monitor Companion Deck with synced timer, weather, Metis executive brief, Desk Pad, 23×5 markets ticker, and live My Teams scoreboard](docs/screenshots/11-companion-metis.png)

---

## Quickstart

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and **npm**

### Windows (PowerShell)
```powershell
git clone https://github.com/dkokoska/credenza.git
cd credenza

# Build frontend, set up backend/.venv if needed, and launch on port 8080
.\manage.ps1 -Action rebuild

# Or start / restart later:
.\start.ps1
```

For two-device couch play (**Parlor**) or phone access on your home Wi-Fi, open Windows Firewall port `8080` on private networks once (elevated PowerShell):
```powershell
.\manage.ps1 -Action firewall
```

### macOS / Linux
```bash
git clone https://github.com/dkokoska/credenza.git
cd credenza

chmod +x start.sh
./start.sh
```

Or run setup manually:
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

cd ../frontend
npm ci
npm run build

cd ../backend
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

Then open **http://127.0.0.1:8080/** in your browser. All SQLite databases (`stockpicker.db`, `chef.db`, `photos.db`, `trips.db`, `games.db`, `sidequest.db`, `metis.db`) initialize automatically on first launch with sample seed data.

---

## Optional API Keys (`#/system`)

Every app runs keyless out of the box. You can optionally add personal API keys in **System Settings (`#/system`)** — keys stay strictly in your local SQLite database and are never committed or shared:

| Setting | Used For |
|---|---|
| `GEMINI_API_KEY` | All 10 app AI Agents, Metis suite mentor & Live Voice, Alpha briefs/copilots, Briefcase PDBs, Chef meal pitch, Darkroom AI Lab & Vision, Inkwell grading & OCR, Parlor custom themed puzzles, and Sidequest AI guide |
| `OLLAMA` (`#/system`) | Optional local LLM routing (e.g., Gemma 4 E4B) for offline chat, Darkroom Vision/OCR, Chef recipe parsing, Alpha YouTube/News triage & Briefcase SitReps |
| `TMDB_API_KEY` | Tube streaming provider filters, US *In Theaters*, Coming Soon movies, and cast/trailer enrichment |
| `GOOGLE_PLACES_API_KEY` | Wayfinder museum, restaurant, and landmark discovery |
| `TICKETMASTER_API_KEY` | Wayfinder live concerts, comedy, and sports ticket listings |

---

## Architecture & Tests

```text
credenza/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI entrypoint, lifespan SQLite init, SPA serving
│   │   ├── core/            # Shared settings, SQLite helpers, Metis mentor, Gemini toolkits & Live Voice
│   │   └── apps/            # stocks, sitroom, baseball, chef, photos, essays, games, sidequest, watchroom, trips
│   ├── tests/               # 234 pytest unit & FastAPI integration tests
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── core/            # Collapsible sidebar, registry, Metis UI, Companion Deck, System Settings
│   │   └── apps/            # 10 React + Tailwind app modules (lazy-loaded chunks)
│   └── package.json
├── docs/screenshots/        # README UI screenshots
├── .github/workflows/ci.yml # GitHub Actions CI (pytest + TypeScript/Vite build)
├── manage.ps1 / start.ps1   # Windows launcher & firewall helper
└── start.sh                 # macOS/Linux launcher
```

Run the backend test suite and frontend build locally:
```bash
# Backend tests (234 tests)
cd backend
pytest -v

# Frontend typecheck & production build
cd ../frontend
npm run build
```

---

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
