---
name: sidequest-ue5-extract
description: >-
  Extracts and ingests real Unreal Engine 4/5 game assets (maps, pins, crafting
  recipes, skill trees, quests, glossary, and icons) into Sidequest. Use when the
  user asks to extract, rip, probe, or import game files for an Unreal Engine
  title in Sidequest.
---

# Sidequest UE4/UE5 Game Extraction Playbook

This playbook extracts authentic maps, calibrated coordinates, POIs, recipes,
skills/tech, quests, encyclopedia entries, and UI icons from installed Unreal Engine
games into Sidequest (`c:\stockpicker`).

## Toolchain & Paths

- **.NET 10 Runtime:** `"$env:USERPROFILE\.dotnet\dotnet.exe"` *(system `dotnet` only has .NET 6/9; always invoke the `.NET 10` binary explicitly).*
- **Extractor Assembly:** `c:\stockpicker\tools\sidequest-ue-extract\bin\Release\net10.0\SidequestUeExtract.dll` (source: `c:\stockpicker\tools\sidequest-ue-extract\Program.cs`).
- **Python Environment:** `c:\stockpicker\backend\.venv\Scripts\python.exe`.
- **Exports Scratch Folder:** `c:\stockpicker\tools\sidequest-ue-extract\exports\` *(gitignored / scratch; never commit)*.
- **Target Sidequest Asset Folders:**
  - Maps: `c:\stockpicker\backend\sidequest_maps\<game_id>.webp` (max 4096px)
  - Icons: `c:\stockpicker\backend\sidequest_icons\<game_id>\`
- **Sandbox Rule:** Reading Steam libraries (`D:\SteamLibrary`, `E:\SteamLibrary`, `C:\Program Files (x86)\Steam`) or `%LOCALAPPDATA%` saves requires `BypassSandbox: true` on the `run_command` call that reads those paths.

## Step 0: Check MapGenie for High-Value Categories, Guides & Collectibles

Before extracting game files, inspect `https://mapgenie.io/<game-slug>` (or search MapGenie guides/checklists via the `browser` subagent — **never** bypass any CAPTCHA or bot gate):

1. Review MapGenie's category/filter tree for standout collections not covered by generic map pins (for example: **Manuals / Skill Books**, **Legendary Equipment / Unique Weapons**, **Hidden Treasures**, **Easter Eggs**).
2. Capture curated guides, acquisition notes, and locations (such as quest/boss/chest requirements) and cross-reference them with extracted game assets (`ITM_*` names, stats, rarity, descriptions, and real icons) inside Sidequest's **Compendium / Encyclopedia**.

## Step 1: Probe Install & Encryption

1. Probe the game directory via `POST /api/sidequest/steam-games/probe` (or run binary checks on `Paks/*.pak` & `Paks/*.utoc`):
   - **Shipping `.exe`:** needed for `gen-usmap` (`<Project>\Binaries\Win64\*-Shipping.exe` or `<Project>.exe`).
   - **Encryption (`encrypted`):** check `.pak` footer (`bEncryptedIndex` byte right before `0x5a6f12e1` magic) and `.utoc` (`-==--==--==--==-`, `version`, `EIoContainerFlags & 0x02`). If encrypted, obtain the community 64-hex AES key (`0x...`) via web search before running `--aes 0x...`.
   - **Save Directory:** check `%LOCALAPPDATA%\<Project>\Saved\SaveGames` for future Save Sync / Live Position support.

## Step 2: Generate `.usmap` Mappings

Run outside the sandbox to extract reflection mappings from the Shipping `.exe`:

```powershell
& "$env:USERPROFILE\.dotnet\dotnet.exe" 'c:\stockpicker\tools\sidequest-ue-extract\bin\Release\net10.0\SidequestUeExtract.dll' gen-usmap --exe '<InstallDir>\<Project>\Binaries\Win64\<Exe>.exe' --out 'c:\stockpicker\tools\sidequest-ue-extract\exports\<slug>.usmap'
```

## Step 3: Scan & Export Core Assets + `.locres`

1. Scan `Paks` (`--ue GAME_UE5_4`, `GAME_UE5_5`, or `GAME_UE5_6` with `--usmap` and optional `--aes`) to locate:
   - Map texture(s) or `MapTiles` grid + map config (`WBP_Map`, `AreaBounds`, `RegionMapConfig`, `DT_UI_Map`).
   - POIs / Mappins (`MappinCache` DataTables, `OWC_*` assets, or World Partition persistent/streaming `.umap` actors).
   - Gameplay tables: Crafting/Items, Traits/Tech Tree, Quests/Journal StringTables, Creatures/Glossary, and Icons/Atlases.
2. Export JSONs using `export-json --include-path --skip-errors`.
3. **Cooked Localization Rule:** In many UE5 titles, `StringTable` assets (`ST_Content_*`) have `"StringTable": null` because strings are stripped into `.locres`. Always dump the English localization file with `export-raw`:
   ```powershell
   & "$env:USERPROFILE\.dotnet\dotnet.exe" 'c:\stockpicker\tools\sidequest-ue-extract\bin\Release\net10.0\SidequestUeExtract.dll' export-raw --paks '<PaksDir>' --ue GAME_UE5_5 --aes '<AES>' --asset '<Game>/Content/Localization/<Table>/en/<Table>.locres' --out 'c:\stockpicker\tools\sidequest-ue-extract\exports\<slug>_en.locres'
   ```
   Parse the v2/v3 `.locres` binary in Python into `<slug>_locres_en.json` keyed by `[Namespace][Key]`.

## Step 4: Export Map & Icons

- **Single World Map Texture:** use `export-texture --usmap ...`, resize/encode to WebP (max 4096px) at `c:\stockpicker\backend\sidequest_maps\<game_id>.webp`.
- **Tiled World Map (e.g., `MapTile_4_{a}_{b}`):**
  - First export 3 corner/adjacent tiles (`0_0`, `0_1`, `1_0`) and compare edge pixel MSE in Python to prove `col` vs `row` order before stitching!
  - Batch export all tiles with `export-textures-batch --size 512`, stitch in Pillow, resize to max 4096px, and save `.webp`.
- **Icons:**
  - If icons are standalone `UTexture2D`: build a manifest JSON `{ "icon_name.webp": "Game/Content/.../T_Icon.uasset" }` and run `export-textures-batch --size 96 --skip-errors`.
  - If icons are `PaperSprite` frames (`T_Icon_*` in `Frames/`): `export-json` the sprites to read `BakedSourceUV`, `BakedSourceDimension`, and `BakedSourceTexture`, export the atlas texture(s) via `export-texture`, and crop sprites cleanly with Pillow into `c:\stockpicker\backend\sidequest_icons\<game_id>\`.

## Step 5: Mandatory Visual Verification Before Ingesting

**Never assume Unreal world axis orientation.** Different games map `(X, Y)` differently (North `+X` vs `-Y`, `swap_xy`, `flip_y`):

1. Render a resized PNG preview (`<slug>_verify_map.png`) of the stitched/exported map and inspect it with `read_file` to confirm zero seam/orientation errors.
2. Plot named landmarks/villages using candidate transforms onto `<slug>_verify_labels.png` and inspect with `read_file` until every settlement label lands directly on its illustrated map landmark.
3. After building the full pin list, render `<slug>_verify_pins.png` and verify all POIs sit inside the playable landmass/bounds.

## Step 6: Build & Run `ingest_<slug>.py`

Use [`ingest_bellwright.py`](file:///c:/stockpicker/tools/sidequest-ue-extract/ingest_bellwright.py), [`ingest_palworld.py`](file:///c:/stockpicker/tools/sidequest-ue-extract/ingest_palworld.py), or [`ingest_dawnwalker.py`](file:///c:/stockpicker/tools/sidequest-ue-extract/ingest_dawnwalker.py) as reference templates:

1. Strip Unreal rich-text tags (`<Bold>`, `</>`, `<img .../>`) from localized strings.
2. Build a `sidequest_pack` dict (`format="sidequest_pack"`, `pins`, `recipes`, `tech_nodes`, `quests`) with stable `source_key`s and `/api/sidequest/icons/<game_id>/...` URLs.
3. Connect via `get_sidequest_connection()` (`backend/app/apps/sidequest/db.py`), optionally clear initial AI placeholder rows for `<game_id>` on first real ingest, and call `commit_import_file(...)`.
4. Call `update_game(conn, game_id, { ... })` with `map_mode="custom_image"`, `map_image_url="/api/sidequest/maps/<game_id>.webp"`, real `regions`, real `base_x`/`base_y`/`base_label`, and `coord_calibration`.
5. Store curated bestiary/lore/character entries via `set_game_data(conn, game_id, "compendium", {"entries": ...}, commit=True)`.

## Step 7: Verify & Guardrails

1. Run `c:\stockpicker\backend\.venv\Scripts\python.exe -m pytest tests/test_sidequest.py -v` in `c:\stockpicker\backend`.
2. Query `/api/sidequest?game_id=<game_id>`, `/api/sidequest/games/<game_id>/compendium`, and `/api/sidequest/maps/<game_id>.webp` via `TestClient` to verify counts, icon coverage, and `HTTP 200` map serving.
3. **Never** stage/commit `.db*`, `exports/`, `.usmap`, or large ripped assets, and **never** run `git push` without explicit user approval per `AGENTS.md`.
