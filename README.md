# Credenza

[![CI](https://github.com/dkokoska/credenza/actions/workflows/ci.yml/badge.svg)](https://github.com/dkokoska/credenza/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](backend/requirements.txt)
[![React 18 + Vite](https://img.shields.io/badge/React-18-61DAFB.svg)](frontend/package.json)

**Credenza** is a local-first personal app suite built on **FastAPI**, **SQLite**, and **React + TypeScript + Tailwind CSS**. Nine focused everyday workspaces live behind one collapsible sidebar, alongside **Metis** (suite-wide AI mentor, Live Voice, SSE streaming, proactive briefings, and optional Gmail/Telegram comms), native **Local LLM (Ollama / Gemma 4)** routing, and a **Dual-Monitor Companion Deck** (`#/companion`) — zero cloud accounts, zero telemetry, and everything stored locally on your machine.

---

## Apps at a Glance (A–Z)

| App | Domain | Works Out of the Box (Keyless) | Optional AI / API Enhancements |
|---|---|---|---|
| **Alpha** | Quantitative Equity Terminal | S&P 500 screening & Quant Heatmap, multi-factor composite scoring, multi-anchor Price Target engine, 23×5 Opening Tape, Endgame scenarios, 2–5D Tactical Outlook & Bargain Radar, 1W–1Y OHLCV charts, technical S/R levels, SEC EDGAR Form 4 & 10-Q/10-K filings, multi-tranche Pre-Buy Pad, Portfolio P&L w/ next dividend dates, Closed Trades scorecard & Alpha Lock w/ trusted LAN devices | Local LLM / Gemini Living Day Brief (morning + intraday check-ins), background GPU 10-Q/10-K analyzer, memos, copilot, YouTube video & AI News Pulse triage |
| **Briefcase** | Global Conflict & OSINT Tracker | Interactive Leaflet tactical map, 5-hub situation flow (Global, Theaters, Flashpoints, Domestic + Local & Campus tab, OSINT Wires), live Stage 2 telemetry (ADS-B military flights, USGS seismic, NASA EONET, NOAA SWPC, IODA blackouts, Federal Register EO/OFAC/BIS, Kalshi/Polymarket odds), Lemmy/Mastodon/HN Domestic Chatter, Cross-Check triangulation & market proxy impact | Local LLM / Gemini Living 2-Minute PDB (`+ Check-In` / `Reset Baseline`) & theater SitRep regeneration |
| **Bullpen** | Roto Draft & Statcast Lab | Blended preseason projections, 5x5 Roto auction dollars, live Snake / NFBC Draft Champions board, Statcast Breakout Radar & Scratch Pad | Gemini draft-room advisor & YouTube transcript breakdowns |
| **Chef** | Recipe Vault & Kitchen Companion | Full-text FTS5 search across bulk GitHub / Kaggle / JSON / URL recipe imports, pantry staples & grocery lists, What's for Dinner smart filters, editorial **Curated Lists** matching, editable Quick Add & tablet-friendly Cook Mode | Local Ollama + FLUX Schnell batch dish photography & Gemini meal-pitch / recipe builder |
| **Darkroom** | Photo Archive, Studio & AI Lab | Configurable local vault root, RAW/HEIC/MP4 support, multi-axis sort & loupe viewer, parallel move-tracking vault rescan, 60fps non-destructive canvas recipes, offline GPS reverse geocoding, keyless Esri/OSM Photo Map, perceptual `dHash` & blur/blank culling, Wi-Fi QR phone drop & Takeout importer | Local Gemma 4 E4B Vision/OCR, local Face Indexer & burst picker, Nano Banana 2.1 AI Lab, Wayfinder scrapbooks, Parlor photo packs & Tube TV cast |
| **Parlor** | Couch Puzzles & 2-Device Wi-Fi Play | 7 real-time 2-device Wi-Fi games (**Connections**, **Crosswords** w/ picture packs, **Spectrum**, **Sudoku**, **Trivia Duel**, **Word Hunt**, **Wordle**) | Gemini Custom Theme Studio & spoiler-free Game Master coach |
| **Sidequest** | Full Game Hub, Steam Atlas & Video Zone | Steam library & wishlist sync, bulk backlog organizer, interactive world maps, glowing pins, crafting trees, quests, achievement/patch/PCGamingWiki specs & **Curated Lists** | Twitch/IGDB time-to-beat & critic enrichment, Video Zone (1080p HLS Steam trailers, YouTube creators, Twitch live/clips) & spoiler-free Guide Agent |
| **Tube** | Streaming Hub & Living Room Remotes | TVMaze discovery, live ESPN favorite-team tickers & GameCenter, editorial **Curated Lists**, queue/backlog manager & Fire TV (ADB) / Google TV remotes | TMDB catalog, US In Theaters, watch-provider tags & Watch Agent |
| **Wayfinder** | U.S. Vacation & Attractions Planner | Multi-day itinerary builder, OSRM route geometry & Leaflet maps, Open-Meteo climate/forecast, MLB/MiLB/ESPN game finder & `.ics` export | Google Places, Ticketmaster live events & Gemini Live Voice |

### Suite Platform Layer
- **Metis Mentor & Reminders (Sidebar & `#/companion`):** Suite-wide AI Chief-of-Staff with SSE token streaming, Reminders & To-Dos (`new reminder - "..."` zero-LLM quick capture, due nudges, Dock Tasks toggle), Daily Briefing Hub (`The Credenza Chronicle`), `"Metis"` / `"Good morning, Metis"` / `"How was our day, Metis"` wake triggers, Gemini Live Voice, synced Desk timers, and optional Gmail (IMAP/SMTP or OAuth2) + Telegram Bot comms.
- **Credenza Companion Deck (`#/companion`):** Secondary-display experience (tuned for `2560×720`) featuring Desk Fallback (clock, weather, synced timer, portfolio/sports tickers, Ask AI), 24/7 Live Video Hub (incl. Sidequest Gaming streams/trailers), lossless Spotify Music cockpit, panoramic Darkroom Frame, and live Sidequest companion map.
- **Local AI & Unified Scheduler:** Native **Ollama** adapter (supporting models such as **Gemma 4 E4B**) with per-app local/cloud routing, two-lane fast/batch-GPU scheduling, and SQLite-persisted job telemetry across restarts.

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

### 7. Parlor — Couch Puzzles & 2-Device Wi-Fi Play
![Parlor Couch Lobby showing all 7 alphabetical games, generic LAN phone URL, and active Wi-Fi rooms](docs/screenshots/07-parlor.png)

### 8. Sidequest — Interactive Game Maps, Crafting & Steam Atlas
![Sidequest multi-game atlas showing Palworld Palpagos map clusters and discovery progress](docs/screenshots/08-sidequest.png)

### 9. Tube — Streaming Hub & Living Room TV Remotes
![Tube Discover catalog grid with poster artwork, upcoming sports ticker, and streaming service badges](docs/screenshots/09-tube.png)

### 10. Wayfinder — U.S. Vacation, Sports & Attractions Planner
![Wayfinder Chicago itinerary and Day 1 interactive OpenStreetMap + OSRM route map](docs/screenshots/10-wayfinder.png)

### 11. Credenza Companion Deck & Metis Suite Mentor (2560×720 Dual-Monitor)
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
| `GEMINI_API_KEY` | All 9 app AI Agents, Metis suite mentor & Live Voice, Alpha briefs/copilots, Briefcase PDBs, Chef meal pitch, Darkroom AI Lab & Vision, Parlor custom themed puzzles, and Sidequest AI guide |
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
│   │   └── apps/            # stocks, sitroom, baseball, chef, photos, games, sidequest, watchroom, trips
│   ├── tests/               # pytest unit & FastAPI integration tests
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── core/            # Collapsible sidebar, registry, Metis UI, Companion Deck, System Settings
│   │   └── apps/            # 9 React + Tailwind app modules (lazy-loaded chunks)
│   └── package.json
├── docs/screenshots/        # README UI screenshots
├── .github/workflows/ci.yml # GitHub Actions CI (pytest + TypeScript/Vite build)
├── manage.ps1 / start.ps1   # Windows launcher & firewall helper
└── start.sh                 # macOS/Linux launcher
```

Run the backend test suite and frontend build locally:
```bash
# Backend tests
cd backend
pytest -v

# Frontend typecheck & production build
cd ../frontend
npm run build
```

---

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
