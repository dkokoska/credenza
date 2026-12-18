from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional

import requests

from .mapgenie_catalog import match_mapgenie_for_title

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
}

_DOTNET10_EXE = Path.home() / ".dotnet" / "dotnet.exe"
_EXTRACTOR_DLL = (
    Path(__file__).resolve().parent.parent.parent.parent.parent
    / "tools"
    / "sidequest-ue-extract"
    / "bin"
    / "Release"
    / "net10.0"
    / "SidequestUeExtract.dll"
)


def _wiki_slug_candidates(game_name: str) -> List[str]:
    clean = str(game_name or "").replace("™", "").replace("®", "").replace("©", "")
    clean = re.sub(
        r"\s*(?::|\-|\s)+(?:enhanced|remastered|resynced|definitive edition|complete edition|goty|sunset edition)\s*$",
        "",
        clean,
        flags=re.IGNORECASE,
    ).strip()
    parts = [p for p in re.split(r"[^a-zA-Z0-9]+", clean.lower()) if p]
    if not parts:
        return []
    no_the = parts[1:] if parts[0] == "the" and len(parts) > 1 else parts
    cands: List[str] = []
    for arr in (parts, no_the):
        joined = "".join(arr)
        hyphen = "-".join(arr)
        if joined and joined not in cands:
            cands.append(joined)
        if hyphen and hyphen != joined and hyphen not in cands:
            cands.append(hyphen)
    return cands[:3]


def _check_single_wiki(url: str, host: str, base_url: str) -> Optional[Dict[str, Any]]:
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=4.0)
        resp.encoding = "utf-8"
        if resp.status_code != 200:
            return None
        data = resp.json()
        stats = (data.get("query") or {}).get("statistics") or {}
        articles = int(stats.get("articles") or 0)
        if articles >= 25:
            return {"host": host, "url": base_url, "article_count": articles}
    except Exception:
        return None
    return None


def probe_wiki_sources(game_name: str) -> Dict[str, Any]:
    if os.environ.get("CREDENZA_TESTING") == "1":
        return {"found": False, "best": None, "sources": []}
    slugs = _wiki_slug_candidates(game_name)
    if not slugs:
        return {"found": False, "best": None, "sources": []}

    tasks = []
    for slug in slugs:
        tasks.append(
            (
                f"https://{slug}.wiki.gg/api.php?action=query&meta=siteinfo&siprop=statistics&format=json",
                f"{slug}.wiki.gg",
                f"https://{slug}.wiki.gg/",
            )
        )
        tasks.append(
            (
                f"https://{slug}.fandom.com/api.php?action=query&meta=siteinfo&siprop=statistics&format=json",
                f"{slug}.fandom.com",
                f"https://{slug}.fandom.com/",
            )
        )

    found: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_check_single_wiki, u, h, b) for u, h, b in tasks]
        for fut in futs:
            try:
                res = fut.result()
                if res:
                    found.append(res)
            except Exception:
                continue

    # Deduplicate by host and prefer wiki.gg slightly when article counts are close
    dedup: Dict[str, Dict[str, Any]] = {}
    for item in found:
        dedup[item["host"]] = item
    ranked = sorted(
        dedup.values(),
        key=lambda x: (
            0 if x["host"].endswith("wiki.gg") else 1,
            -int(x["article_count"]),
        ),
    )
    return {
        "found": len(ranked) > 0,
        "best": ranked[0] if ranked else None,
        "sources": ranked[:4],
    }


def _ue_version_enum(hint: str) -> str:
    low = (hint or "").lower()
    if "5.5" in low or "5.4" in low:
        return "GAME_UE5_5"
    if "5.1" in low or "5.2" in low or "5.3" in low:
        return "GAME_UE5_3"
    if "4.27" in low:
        return "GAME_UE4_27"
    return "GAME_UE5_4"


def run_ue5_fast_peek(
    paks_dir: str,
    usmap_path: str = "",
    ue_hint: str = "",
) -> Dict[str, Any]:
    if sys.platform != "win32":
        return {"available": False, "note": "Local UE5 extractor runs on Windows only."}
    if not paks_dir or not Path(paks_dir).is_dir():
        return {"available": False, "note": "No Unreal Paks directory detected."}
    if not _DOTNET10_EXE.is_file() or not _EXTRACTOR_DLL.is_file():
        return {"available": False, "note": "SidequestUeExtract binary or .NET 10 runtime not installed."}

    cmd = [
        str(_DOTNET10_EXE),
        str(_EXTRACTOR_DLL),
        "scan",
        "--paks",
        paks_dir,
        "--ue",
        _ue_version_enum(ue_hint),
    ]
    if usmap_path and Path(usmap_path).is_file():
        cmd.extend(["--usmap", usmap_path])

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=flags,
        )
    except subprocess.TimeoutExpired:
        return {"available": True, "ok": False, "note": "Fast peek timed out after 20s."}
    except Exception as exc:
        return {"available": True, "ok": False, "note": f"Fast peek error: {exc}"}

    output = f"{proc.stdout or ''}\n{proc.stderr or ''}"
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    counts = {
        "map_textures": 0,
        "quest_tables": 0,
        "recipe_item_tables": 0,
        "skill_tech_tables": 0,
        "icons_sprites": 0,
        "locres_files": 0,
    }
    for ln in lines:
        low = ln.lower()
        if any(k in low for k in ("maptile", "worldmap", "t_map", "wbp_map", "minimap")):
            counts["map_textures"] += 1
        if any(k in low for k in ("quest", "journal", "st_content", "objective")):
            counts["quest_tables"] += 1
        if any(k in low for k in ("recipe", "craft", "dt_item", "itm_")):
            counts["recipe_item_tables"] += 1
        if any(k in low for k in ("skill", "tech", "talent", "perk", "trait")):
            counts["skill_tech_tables"] += 1
        if any(k in low for k in ("t_icon", "/icons/", "sprite", "atlas")):
            counts["icons_sprites"] += 1
        if low.endswith(".locres") or ".locres" in low:
            counts["locres_files"] += 1

    return {
        "available": True,
        "ok": proc.returncode == 0,
        "total_lines": len(lines),
        "counts": counts,
        "note": (
            f"Scanned {len(lines)} asset matches."
            if proc.returncode == 0
            else "Scan exited non-zero (may require .usmap or AES key)."
        ),
    }


def build_pre_import_recon(
    conn: sqlite3.Connection,
    *,
    library_id: Optional[int] = None,
    game_name: str = "",
    install_path: str = "",
    deep_ue_peek: bool = False,
    probe_fn: Optional[Callable[[str, str], Any]] = None,
) -> Dict[str, Any]:
    lib_row = None
    if library_id is not None:
        lib_row = conn.execute(
            "SELECT id, title, install_path, mapgenie_url, engine FROM sq_library_games WHERE id = ?",
            (int(library_id),),
        ).fetchone()
        if lib_row:
            game_name = game_name or str(lib_row["title"] or "")
            install_path = install_path or str(lib_row["install_path"] or "")

    disk_probe: Optional[Dict[str, Any]] = None
    if install_path and probe_fn is not None:
        raw_p = probe_fn(install_path, game_name)
        disk_probe = raw_p.model_dump() if hasattr(raw_p, "model_dump") else dict(raw_p)

    # Check MapGenie (prefer saved URL on library row, else catalog match)
    saved_mg = str(lib_row["mapgenie_url"] or "").strip() if (lib_row and "mapgenie_url" in lib_row.keys()) else ""
    mg_match = match_mapgenie_for_title(game_name)
    if saved_mg:
        mapgenie = {
            "found": True,
            "source": "library",
            "title": mg_match["title"] if mg_match else game_name,
            "url": saved_mg.replace("?embed=light", "").replace("&embed=light", ""),
            "embed_url": saved_mg,
        }
    elif mg_match:
        mapgenie = {
            "found": True,
            "source": "catalog",
            "title": mg_match["title"],
            "url": mg_match["url"],
            "embed_url": mg_match["embed_url"],
        }
    else:
        mapgenie = {"found": False, "source": "", "title": "", "url": "", "embed_url": ""}

    wiki = probe_wiki_sources(game_name)

    ue_peek: Optional[Dict[str, Any]] = None
    if (
        deep_ue_peek
        and disk_probe
        and disk_probe.get("engine") == "Unreal Engine"
        and disk_probe.get("encrypted") is False
        and disk_probe.get("paks_dir")
    ):
        ue_peek = run_ue5_fast_peek(
            str(disk_probe["paks_dir"]),
            str(disk_probe.get("usmap_path") or ""),
            str(disk_probe.get("ue_version_hint") or ""),
        )

    # Build verdict & "What You Can Grab" bullets
    grab: List[str] = []
    is_ue = bool(disk_probe and disk_probe.get("engine") == "Unreal Engine")
    ue_unenc = bool(is_ue and disk_probe and disk_probe.get("encrypted") is False)
    ue_enc = bool(is_ue and disk_probe and disk_probe.get("encrypted") is True)
    has_mg = bool(mapgenie["found"])
    has_wiki = bool(wiki["found"])

    if ue_unenc:
        grab.append("Local UE5 assets: map textures, DataTables, POIs, icons, and .locres strings (no AES key needed).")
        if ue_peek and ue_peek.get("ok"):
            c = ue_peek.get("counts") or {}
            grab.append(
                f"Fast Peek hits: {c.get('map_textures', 0)} map assets, {c.get('quest_tables', 0)} quest tables, "
                f"{c.get('recipe_item_tables', 0)} recipe/item tables, {c.get('icons_sprites', 0)} icons."
            )
    elif ue_enc:
        grab.append("Local UE5 archive is AES-encrypted — grab the community 64-hex AES key first to rip maps/tables.")
    elif disk_probe and disk_probe.get("engine") in ("Unity", "Godot"):
        grab.append(f"{disk_probe['engine']} install detected — best paired with MapGenie, Wiki tables, or AssetRipper.")

    if disk_probe and int(disk_probe.get("save_file_count") or 0) > 0:
        grab.append(f"Detected {disk_probe['save_file_count']} local save file(s) — Save Sync / progression candidate.")

    if has_mg:
        grab.append(f"Interactive MapGenie map ready ({mapgenie['url']}).")
    if has_wiki and wiki.get("best"):
        b = wiki["best"]
        grab.append(f"Structured Wiki API live: {b['host']} ({b['article_count']:,} articles).")

    if ue_unenc and has_mg:
        verdict_badge = "Rip Local UE5 + MapGenie"
        verdict_summary = "Best-case combo: extract real game data locally and pair with curated MapGenie categories."
    elif ue_unenc:
        verdict_badge = "Rip Local UE5"
        verdict_summary = "Unencrypted Unreal archives ready for direct SidequestUeExtract pipeline."
    elif ue_enc and has_mg:
        verdict_badge = "MapGenie + AES Key"
        verdict_summary = "Use live MapGenie embed right now; add the AES key later for full local asset ripping."
    elif has_mg and has_wiki:
        verdict_badge = "MapGenie + Wiki Hybrid"
        verdict_summary = "Pair the live MapGenie interactive map with wiki-sourced quests and crafting data."
    elif has_mg:
        verdict_badge = "MapGenie + AI Starter"
        verdict_summary = "Live MapGenie map available immediately; let AI seed quests, crafting, and glossary."
    elif has_wiki:
        verdict_badge = "Wiki + AI Starter"
        verdict_summary = "Rich public wiki detected — great candidate for structured AI/wiki starter pack."
    else:
        verdict_badge = "AI Starter Pack"
        verdict_summary = "No local UE5 rips or MapGenie match found yet — start with an AI companion pack and custom pins."

    if not grab:
        grab.append("No external map or local UE5 archive matched — AI Auto-Build can scaffold quests, crafting, and glossary.")

    return {
        "game_name": game_name,
        "install_path": install_path,
        "verdict_badge": verdict_badge,
        "verdict_summary": verdict_summary,
        "what_you_can_grab": grab,
        "disk_probe": disk_probe,
        "ue_peek": ue_peek,
        "mapgenie": mapgenie,
        "wiki": wiki,
    }
