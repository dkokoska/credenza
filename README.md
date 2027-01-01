<h1><img src="docs/logo.svg" alt="Credenza logo" width="38" height="38" align="left" /> Credenza</h1>

[![Live Interactive Demo](https://img.shields.io/badge/Live_Demo-GitHub_Pages-06b6d4?logo=githubpages&logoColor=white)](https://dkokoska.github.io/credenza/)
[![CI](https://github.com/dkokoska/credenza/actions/workflows/ci.yml/badge.svg)](https://github.com/dkokoska/credenza/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](backend/requirements.txt)
[![React 18 + Vite](https://img.shields.io/badge/React-18-61DAFB.svg)](frontend/package.json)

**Local-first personal command center:** 10 focused dark-mode apps built on **FastAPI**, **SQLite**, and **React + TypeScript + Tailwind CSS** — unified by **Metis** (suite-wide AI chief-of-staff powered by **Mnemosyne v2.5**: bi-temporal memory, Zettelkasten knowledge graph, 4-stage sleep consolidation, two-voice debates & Live Voice), local **Ollama / Gemma 4** routing, **The Credenza Chronicle** suite front page, and a dual-monitor **Companion Deck** (`#/companion`). Zero cloud accounts, zero telemetry, and all data kept locally on your machine.

> **Try it in your browser:** Launch the **[Live Interactive Demo](https://dkokoska.github.io/credenza/)** (runs the full 10-app suite, Front Page, Metis Studio, Companion Deck, Target Lock, Reel, and Parlor puzzles 100% client-side on synthetic sample data with zero install).

![The Credenza Chronicle front page synthesizing markets, world theaters, tonight's kitchen plan, streaming queue, and active travel](docs/screenshots/00-chronicle-hero.png)

---

## Apps at a Glance (A–Z)

| App | Domain | Works Out of the Box (Keyless) | Optional AI / API Enhancements |
|---|---|---|---|
| **Alpha** | Quantitative Equity Terminal | S&P 500 screening & Quant Heatmap, multi-factor composite scoring, multi-anchor Price Target engine, **6-pillar Macro Horizon** (Street-calibrated Pillars 1–5 + Labor & Wages), **AI Private Credit Monitor** (SEC EDGAR BDC X-ray, 10-Q mark-to-par parser, Borrower Mini Dossier & Track Borrower probe), **AI Diffusion Monitor**, 23×5 Opening Tape, Endgame scenarios, 2–5D Tactical Outlook & Bargain Radar, 1W–1Y OHLCV charts, technical S/R levels, SEC EDGAR Form 4 & 10-Q/10-K filings, multi-tranche Antechamber, Portfolio P&L w/ next dividend dates, Closed Trades scorecard, Wave 4 context tooltips & Alpha Lock w/ trusted LAN devices | Local LLM / Gemini Living Day Brief (morning + intraday check-ins), background GPU 10-Q/10-K analyzer, memos, copilot, YouTube video & AI News Pulse triage |
| **Briefcase** | Global Conflict & OSINT Tracker | Interactive Leaflet tactical map, 5-hub situation flow (Global, Theaters, Flashpoints, Domestic + Local & Campus tab, OSINT Wires), live Stage 2 telemetry (ADS-B military flights, USGS seismic, NASA EONET, NOAA SWPC, IODA blackouts, Federal Register EO/OFAC/BIS, Kalshi/Polymarket odds), Lemmy/Mastodon/HN Domestic Chatter, Cross-Check triangulation & market proxy impact | Local LLM / Gemini Living 2-Minute PDB (`+ Check-In` / `Reset Baseline`) & theater SitRep regeneration |
| **Bullpen** | Roto Draft & Statcast Lab | Blended preseason projections, 5×5 Roto auction dollars, live Snake / NFBC Draft Champions board, Statcast Breakout Radar & Scratch Pad | Gemini draft-room advisor & YouTube transcript breakdowns |
| **Chef** | Recipe Vault & Kitchen Companion | Full-text FTS5 search across bulk GitHub / Kaggle / JSON / URL recipe imports, pantry staples & grocery lists, What's for Dinner smart filters, editorial **Curated Lists** matching, editable Quick Add & tablet-friendly Cook Mode | Local Ollama + FLUX Schnell batch dish photography & Gemini meal-pitch / recipe builder |
| **Darkroom** | Photo Archive, Studio & AI Lab | Configurable local vault root, RAW/HEIC/MP4 support, multi-axis sort & loupe viewer, parallel move-tracking vault rescan, 60fps non-destructive canvas recipes, offline GPS reverse geocoding, keyless Esri/OSM Photo Map, perceptual `dHash` & blur/blank culling, Wi-Fi QR phone drop & Takeout importer | Local Gemma 4 E4B Vision/OCR, local Face Indexer & burst picker, Nano Banana 2.1 AI Lab, Wayfinder scrapbooks, Parlor photo packs & Tube TV cast |
| **Parlor** | Couch Puzzles & 2-Device Wi-Fi Play | 7 real-time 2-device Wi-Fi games (**Connections**, **Crosswords** w/ picture packs, **Spectrum**, **Sudoku**, **Trivia Duel**, **Word Hunt**, **Wordle**) | Gemini Custom Theme Studio & spoiler-free Game Master coach |
| **Reel** | YouTube Inbox, Queue & Audio Studio | Chronological subscription inbox with custom folders & Shorts filter, mobile Queue-first UX, sticky **Screen-Off Audio Mode** (range-capped streaming + Media Session), SponsorBlock, PWA Share Target & cross-app Send-to-Reel | On-demand AI Briefs, transcript chapters, Telegram URL auto-queue & Metis Zettelkasten/Debate handoff |
| **Sidequest** | Full Game Hub, Steam Atlas & Video Zone | Steam library & wishlist sync, bulk backlog organizer, interactive world maps, glowing pins, crafting trees, quests, achievement/patch/PCGamingWiki specs & **Curated Lists** | Twitch/IGDB time-to-beat & critic enrichment, Video Zone (1080p HLS Steam trailers, YouTube creators, Twitch live/clips) & spoiler-free Guide Agent |
| **Tube** | Streaming Hub & Living Room Remotes | TVMaze discovery, live ESPN favorite-team tickers & GameCenter, editorial **Curated Lists**, queue/backlog manager & Fire TV (ADB) / Google TV remotes | TMDB catalog, US In Theaters, watch-provider tags & Watch Agent |
| **Wayfinder** | U.S. Vacation & Attractions Planner | Multi-day itinerary builder, OSRM route geometry & Leaflet maps, Open-Meteo climate/forecast, MLB/MiLB/ESPN game finder & `.ics` export | Google Places, Ticketmaster live events & Gemini Live Voice |

### Suite Platform Layer
- **Metis Studio (`#/metis`) & Mnemosyne v2.5:** Dedicated `metis.db` chief-of-staff with **bi-temporal episodic memory**, CPU semantic recall, **Zettelkasten knowledge graph** + interactive Zettel Interview stage, 4-stage sleep consolidation & dreaming, Markdown **Desk Pad** with Saved Notes, **two-voice Debate Desk**, **Mood Engine**, Morning Huddle, unified tool routing/pruning, Reminders & To-Dos (`new reminder - "..."` zero-LLM quick capture), Gemini Live Voice, synced Desk timers, and optional Gmail (IMAP/SMTP or OAuth2) + Telegram Bot comms.
- **Credenza Companion Deck (`#/companion`):** Secondary-display experience (tuned for ultrawide docks) featuring Desk Fallback (clock, weather, synced timer, portfolio/sports tickers, Ask AI), 24/7 Live Video Hub (incl. Sidequest Gaming streams/trailers), lossless Spotify Music cockpit, panoramic Darkroom Frame, and live Sidequest companion map.
- **Local AI & Unified Scheduler:** Native **Ollama** adapter (supporting models such as **Gemma 4 E4B**) with per-app local/cloud routing, two-lane fast/batch-GPU scheduling, and SQLite-persisted job telemetry across restarts.

---

## Screenshots Showcase

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Alpha — Quantitative Terminal Home</strong><br/>
      <sub>23×5 opening tape, portfolio telemetry, tactical outlook, local watchlist sweep & bargain radar</sub><br/><br/>
      <img src="docs/screenshots/01-alpha-home.png" alt="Alpha Terminal Home" />
    </td>
    <td width="50%" valign="top">
      <strong>Alpha — Sticky Stock Detail & Guardrails</strong><br/>
      <sub>Position badge, tactical falling-knife guardrails, fundamentals & interactive 1W–All candlestick chart</sub><br/><br/>
      <img src="docs/screenshots/01b-alpha-detail.png" alt="Alpha Stock Detail" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Briefcase — Situation Desk & Flashpoints</strong><br/>
      <sub>Live posture HUD, IODA blackouts, prediction odds, market proxies & cross-check triangulation</sub><br/><br/>
      <img src="docs/screenshots/02-briefcase.png" alt="Briefcase Situation Desk" />
    </td>
    <td width="50%" valign="top">
      <strong>Briefcase — Live OSINT Command Map</strong><br/>
      <sub>Geocoded pins, ACLED admin clusters, maritime chokepoints, corridors & real-time dispatches</sub><br/><br/>
      <img src="docs/screenshots/02b-briefcase-map.png" alt="Briefcase Command Map" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Sidequest — Full Steam Library & Game Hub</strong><br/>
      <sub>Catalog sync, critic scores, achievement progress, install size, shelf filters & interactive world atlases</sub><br/><br/>
      <img src="docs/screenshots/03-sidequest-hub.png" alt="Sidequest Game Hub" />
    </td>
    <td width="50%" valign="top">
      <strong>Sidequest — Video Zone & 1080p Trailers</strong><br/>
      <sub>Library-matched YouTube creator feeds, official 1080p HLS Steam trailers, Twitch streams & Watch Later</sub><br/><br/>
      <img src="docs/screenshots/03b-sidequest-videos.png" alt="Sidequest Video Zone" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Chef — Recipe Vault & Culinary Library</strong><br/>
      <sub>83k+ FTS5-indexed recipes, nutrition macros, FLUX-painted dish photos & tablet Cook Mode</sub><br/><br/>
      <img src="docs/screenshots/04-chef.png" alt="Chef Recipe Vault" />
    </td>
    <td width="50%" valign="top">
      <strong>Darkroom — Photo Archive & AI Studio</strong><br/>
      <sub>Portable vault scrubber, camera/location EXIF facets, dHash & blur culling, non-destructive studio & Phone Drop</sub><br/><br/>
      <img src="docs/screenshots/05-darkroom.png" alt="Darkroom Photo Timeline" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Tube — Streaming Hub & Live Sports</strong><br/>
      <sub>12-service discovery, favorite-team scoreboard ticker, curated lists & Fire TV / Google TV LAN remotes</sub><br/><br/>
      <img src="docs/screenshots/06-tube.png" alt="Tube Streaming Hub" />
    </td>
    <td width="50%" valign="top">
      <strong>Bullpen — Preseason Roto Player Rater</strong><br/>
      <sub>Blended consensus projections, 5×5 auction dollar values, ADP variance, Radar signals & live DC draft board</sub><br/><br/>
      <img src="docs/screenshots/07-bullpen.png" alt="Bullpen Player Rater" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Parlor — 2-Device Wi-Fi Couch Lobby</strong><br/>
      <sub>Zero-install phone/tablet URL for Sudoku, Crosswords, Wordle, Connections, Spectrum, Trivia Duel & Word Hunt</sub><br/><br/>
      <img src="docs/screenshots/08-parlor.png" alt="Parlor Couch Lobby" />
    </td>
    <td width="50%" valign="top">
      <strong>Wayfinder — U.S. Itinerary & OSRM Map</strong><br/>
      <sub>Day-by-day route optimization, OpenStreetMap + OSRM transit legs, live forecasts & ballpark schedules</sub><br/><br/>
      <img src="docs/screenshots/09-wayfinder.png" alt="Wayfinder Itinerary Map" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Reel — YouTube Inbox, Queue &amp; Audio Studio</strong><br/>
      <sub>Chronological subscription inbox, custom folders, Shorts filter, mobile Queue-first UX &amp; sticky Screen-Off Audio Mode</sub><br/><br/>
      <img src="docs/screenshots/11-reel.png" alt="Reel YouTube Inbox and Queue" />
    </td>
    <td width="50%" valign="top">
      <strong>Metis Studio — Mnemosyne v2.5 &amp; Morning Huddle</strong><br/>
      <sub>Bi-temporal memory, Zettelkasten graph, two-voice Debate Desk, Mood Engine &amp; Markdown Desk Pad</sub><br/><br/>
      <img src="docs/screenshots/12-metis-studio.png" alt="Metis Studio and Mnemosyne v2.5" />
    </td>
  </tr>
</table>

### Dual-Monitor Companion Deck & Metis Mentor (`#/companion`)
![Credenza ultrawide Companion Deck showing 23×5 market ticker, live weather & timer, Metis chat workspace, Desk Pad, and live My Teams scoreboard](docs/screenshots/10-companion-metis.png)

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

Then open **http://127.0.0.1:8080/** in your browser. All SQLite databases (`stockpicker.db`, `alpha.db`, `chef.db`, `photos.db`, `trips.db`, `games.db`, `sidequest.db`, `reel.db`, `metis.db`) initialize automatically on first launch with sample seed data.

### Linux / Ubuntu Server Deployment & Migration Notes

If you deploy Credenza as an always-on service on Ubuntu Server or migrate an existing Windows instance to Linux, keep these checks in mind:

- **Systemd limits & crash diagnostics:** Set `LimitNOFILE=65536` (Ubuntu's default `1024` soft limit can cause transient `sqlite3.OperationalError: unable to open database file` under concurrent WAL access) and `Environment="PYTHONFAULTHANDLER=1"` (prints native C-extension tracebacks to `journalctl`). Both are preconfigured in [deploy/credenza.service](deploy/credenza.service).
- **Recommended system packages:** Install `ffmpeg` (Darkroom video thumbnails and multimodal frame sampling), `sqlite3` (CLI diagnostics/backups), and `rsync` (resumable vault transfers):
  ```bash
  sudo apt install -y ffmpeg sqlite3 rsync
  ```
- **Optional GPU/ML dependencies:** Background jobs such as Chef FLUX dish painting and Darkroom local face clustering / visual embeddings require PyTorch (`torch`). On Linux, Python 3.12/3.13 venvs currently have the broadest CUDA wheel compatibility; if `torch` is not installed, disable those jobs in **System Settings (`#/system`)**.
- **Expand Ubuntu Server LVM before large media imports:** Ubuntu Server defaults to a `100G` root LV even on multi-TB NVMe drives. Check `lsblk` / `df -h`, and expand if needed:
  ```bash
  sudo lvextend -r -l +100%FREE /dev/ubuntu-vg/ubuntu-lv
  ```
- **Migrating an existing Windows instance to Linux:**
  - **Darkroom vault portability:** `.credenza/photos.db` stores POSIX forward-slash relative paths, so copying the entire vault directory including `.credenza/` and `thumbs/` preserves albums, favorites, develop edits, and thumbnails without re-indexing. Point **Darkroom → Import & Vault** to the new Linux path and run an incremental scan.
  - **File permissions:** SMB/NTFS transfers can leave media folders world-writable (`0707`). Normalize them with `find <dir> -type d -exec chmod 755 {} + && find <dir> -type f -exec chmod 644 {} +`.
  - **Loopback URLs & port changes:** Prefer `http://127.0.0.1:...` over LAN IPs for local Ollama/proxy URLs so DHCP changes never break routing. If changing ports (e.g., `:8080` → `:8000`), update your Spotify OAuth Redirect URI in both Credenza and the Spotify Developer Dashboard, and clear any Windows-only Sidequest Steam library paths.

---

## Optional API Keys (`#/system`)

Every app runs keyless out of the box. You can optionally add personal API keys in **System Settings (`#/system`)** — keys stay strictly in your local SQLite database and are never committed or shared:

| Setting | Used For |
|---|---|
| `GEMINI_API_KEY` | All 10 app AI Agents, Metis Studio (Mnemosyne v2.5) & Live Voice, Alpha briefs/copilots, Briefcase PDBs, Chef meal pitch, Darkroom AI Lab & Vision, Parlor custom themed puzzles, Reel AI Briefs, and Sidequest AI guide |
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
│   │   ├── core/            # Shared settings, SQLite helpers, Metis mentor, plugin loader & Live Voice
│   │   └── apps/            # stocks, sitroom, baseball, chef, photos, games, reel, sidequest, watchroom, trips
│   ├── tests/               # pytest unit & FastAPI integration tests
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
