from __future__ import annotations

import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

_EDITION_SUFFIX_RE = re.compile(
    r"\s*(?::|\-|\s)+(?:enhanced|remastered|resynced|definitive edition|complete edition|"
    r"game of the year(?: edition)?|goty(?: edition)?|deluxe edition|ultimate edition|"
    r"directors cut|director s cut|anniversary edition|special edition|gold edition|"
    r"sunset edition|legendary edition|royal|pc|edition)\s*$",
    re.IGNORECASE,
)

# Verified MapGenie interactive map directory (slug -> (canonical title, map_path)).
# Deliberately excludes titles confirmed absent on MapGenie (e.g. Bellwright, RuneScape: Dragonwilds, Soulmask).
MAPGENIE_CATALOG: List[Tuple[str, str, str]] = [
    ("7-days-to-die", "7 Days to Die", "7-days-to-die/maps/navezgane"),
    ("alan-wake-2", "Alan Wake 2", "alan-wake-2/maps/bright-falls"),
    ("arc-raiders", "ARC Raiders", "arc-raiders/maps/rust-belt"),
    ("assassins-creed-black-flag", "Assassin's Creed IV: Black Flag", "assassins-creed-black-flag/maps/caribbean"),
    ("assassins-creed-mirage", "Assassin's Creed Mirage", "assassins-creed-mirage/maps/baghdad"),
    ("assassins-creed-odyssey", "Assassin's Creed Odyssey", "assassins-creed-odyssey/maps/greece"),
    ("assassins-creed-origins", "Assassin's Creed Origins", "assassins-creed-origins/maps/egypt"),
    ("assassins-creed-shadows", "Assassin's Creed Shadows", "assassins-creed-shadows/maps/japan"),
    ("assassins-creed-valhalla", "Assassin's Creed Valhalla", "assassins-creed-valhalla/maps/england"),
    ("atomfall", "Atomfall", "atomfall/maps/quarantine-zone"),
    ("avowed", "Avowed", "avowed/maps/dawnshore"),
    ("baldurs-gate-3", "Baldur's Gate 3", "baldurs-gate-3/maps/wilderness"),
    ("banishers-ghosts-of-new-eden", "Banishers: Ghosts of New Eden", "banishers-ghosts-of-new-eden/maps/new-eden"),
    ("batman-arkham-knight", "Batman: Arkham Knight", "batman-arkham-knight/maps/gotham"),
    ("black-myth-wukong", "Black Myth: Wukong", "black-myth-wukong/maps/black-wind-mountain"),
    ("borderlands-2", "Borderlands 2", "borderlands-2/maps/pandora"),
    ("borderlands-3", "Borderlands 3", "borderlands-3/maps/pandora"),
    ("clair-obscur-expedition-33", "Clair Obscur: Expedition 33", "clair-obscur-expedition-33/maps/the-continent"),
    ("control", "Control", "control/maps/oldest-house"),
    ("coral-island", "Coral Island", "coral-island/maps/starlet-town"),
    ("crimson-desert", "Crimson Desert", "crimson-desert/maps/pywel"),
    ("cyberpunk-2077", "Cyberpunk 2077", "cyberpunk-2077/maps/night-city"),
    ("dark-souls", "Dark Souls", "dark-souls/maps/lordran"),
    ("dark-souls-3", "Dark Souls III", "dark-souls-3/maps/lothric"),
    ("days-gone", "Days Gone", "days-gone/maps/oregon"),
    ("dead-island-2", "Dead Island 2", "dead-island-2/maps/los-angeles"),
    ("death-stranding", "Death Stranding", "death-stranding/maps/central-region"),
    ("destiny-2", "Destiny 2", "destiny-2/maps/edz"),
    ("diablo-2-resurrected", "Diablo II: Resurrected", "diablo-2-resurrected/maps/sanctuary"),
    ("diablo-4", "Diablo IV", "diablo-4/maps/sanctuary"),
    ("divinity-original-sin-2", "Divinity: Original Sin 2", "divinity-original-sin-2/maps/fort-joy"),
    ("dragon-age-the-veilguard", "Dragon Age: The Veilguard", "dragon-age-the-veilguard/maps/world"),
    ("dragons-dogma-2", "Dragon's Dogma 2", "dragons-dogma-2/maps/world"),
    ("dragons-dogma-dark-arisen", "Dragon's Dogma: Dark Arisen", "dragons-dogma-dark-arisen/maps/gransys"),
    ("dune-awakening", "Dune: Awakening", "dune-awakening/maps/arrakis"),
    ("dying-light", "Dying Light", "dying-light/maps/slums"),
    ("dying-light-2", "Dying Light 2", "dying-light-2/maps/villedor"),
    ("elden-ring", "Elden Ring", "elden-ring/maps/the-lands-between"),
    ("enshrouded", "Enshrouded", "enshrouded/maps/embervale"),
    ("escape-from-tarkov", "Escape from Tarkov", "escape-from-tarkov/maps/customs"),
    ("fallout-4", "Fallout 4", "fallout-4/maps/commonwealth"),
    ("fallout-76", "Fallout 76", "fallout-76/maps/appalachia"),
    ("fallout-new-vegas", "Fallout: New Vegas", "fallout-new-vegas/maps/mojave"),
    ("far-cry-5", "Far Cry 5", "far-cry-5/maps/montana"),
    ("far-cry-6", "Far Cry 6", "far-cry-6/maps/yara"),
    ("final-fantasy-16", "Final Fantasy XVI", "final-fantasy-16/maps/valisthea"),
    ("final-fantasy-7-rebirth", "Final Fantasy VII Rebirth", "final-fantasy-7-rebirth/maps/world"),
    ("ghost-of-tsushima", "Ghost of Tsushima", "ghost-of-tsushima/maps/tsushima"),
    ("god-of-war", "God of War", "god-of-war/maps/midgard"),
    ("god-of-war-ragnarok", "God of War Ragnarok", "god-of-war-ragnarok/maps/midgard"),
    ("green-hell", "Green Hell", "green-hell/maps/amazonia"),
    ("grounded", "Grounded", "grounded/maps/yard"),
    ("gta-5", "Grand Theft Auto V", "gta-5/maps/los-santos"),
    ("helldivers-2", "Helldivers 2", "helldivers-2/maps/galaxy"),
    ("hogwarts-legacy", "Hogwarts Legacy", "hogwarts-legacy/maps/world"),
    ("hollow-knight", "Hollow Knight", "hollow-knight/maps/hallownest"),
    ("horizon-forbidden-west", "Horizon Forbidden West", "horizon-forbidden-west/maps/world"),
    ("horizon-zero-dawn", "Horizon Zero Dawn", "horizon-zero-dawn/maps/world"),
    ("immortals-fenyx-rising", "Immortals Fenyx Rising", "immortals-fenyx-rising/maps/golden-isle"),
    ("kingdom-come-deliverance", "Kingdom Come: Deliverance", "kingdom-come-deliverance/maps/bohemia"),
    ("kingdom-come-deliverance-2", "Kingdom Come: Deliverance II", "kingdom-come-deliverance-2/maps/trosky"),
    ("lies-of-p", "Lies of P", "lies-of-p/maps/krat"),
    ("like-a-dragon-infinite-wealth", "Like a Dragon: Infinite Wealth", "like-a-dragon-infinite-wealth/maps/honolulu"),
    ("mad-max", "Mad Max", "mad-max/maps/wasteland"),
    ("marvels-spider-man", "Marvel's Spider-Man", "marvels-spider-man/maps/manhattan"),
    ("marvels-spider-man-2", "Marvel's Spider-Man 2", "marvels-spider-man-2/maps/new-york"),
    ("mass-effect", "Mass Effect", "mass-effect/maps/galaxy"),
    ("mass-effect-2", "Mass Effect 2", "mass-effect-2/maps/galaxy"),
    ("mass-effect-3", "Mass Effect 3", "mass-effect-3/maps/galaxy"),
    ("metaphor-refantazio", "Metaphor: ReFantazio", "metaphor-refantazio/maps/euchronia"),
    ("middle-earth-shadow-of-mordor", "Middle-earth: Shadow of Mordor", "middle-earth-shadow-of-mordor/maps/udun"),
    ("middle-earth-shadow-of-war", "Middle-earth: Shadow of War", "middle-earth-shadow-of-war/maps/mordor"),
    ("monster-hunter-rise", "Monster Hunter Rise", "monster-hunter-rise/maps/shrine-ruins"),
    ("monster-hunter-wilds", "Monster Hunter Wilds", "monster-hunter-wilds/maps/windward-plains"),
    ("monster-hunter-world", "Monster Hunter: World", "monster-hunter-world/maps/ancient-forest"),
    ("mount-and-blade-2-bannerlord", "Mount & Blade II: Bannerlord", "mount-and-blade-2-bannerlord/maps/calradia"),
    ("my-time-at-sandrock", "My Time at Sandrock", "my-time-at-sandrock/maps/sandrock"),
    ("new-world", "New World", "new-world/maps/aeternum"),
    ("no-mans-sky", "No Man's Sky", "no-mans-sky/maps/galaxy"),
    ("oblivion-remastered", "The Elder Scrolls IV: Oblivion", "oblivion-remastered/maps/cyrodiil"),
    ("once-human", "Once Human", "once-human/maps/nalcott"),
    ("palworld", "Palworld", "palworld/maps/palpagos-islands"),
    ("path-of-exile-2", "Path of Exile 2", "path-of-exile-2/maps/wraeclast"),
    ("persona-5-royal", "Persona 5 Royal", "persona-5-royal/maps/tokyo"),
    ("project-zomboid", "Project Zomboid", "project-zomboid/maps/knox-county"),
    ("raft", "Raft", "raft/maps/world"),
    ("red-dead-redemption-2", "Red Dead Redemption 2", "red-dead-redemption-2/maps/world"),
    ("remnant-2", "Remnant II", "remnant-2/maps/world"),
    ("resident-evil-4", "Resident Evil 4", "resident-evil-4/maps/village"),
    ("sekiro", "Sekiro: Shadows Die Twice", "sekiro/maps/ashina"),
    ("silent-hill-2", "Silent Hill 2", "silent-hill-2/maps/silent-hill"),
    ("skyrim", "The Elder Scrolls V: Skyrim", "skyrim/maps/skyrim"),
    ("sleeping-dogs", "Sleeping Dogs", "sleeping-dogs/maps/hong-kong"),
    ("sons-of-the-forest", "Sons of the Forest", "sons-of-the-forest/maps/world"),
    ("stalker-2", "S.T.A.L.K.E.R. 2: Heart of Chornobyl", "stalker-2/maps/zone"),
    ("star-wars-jedi-fallen-order", "Star Wars Jedi: Fallen Order", "star-wars-jedi-fallen-order/maps/bogano"),
    ("star-wars-jedi-survivor", "Star Wars Jedi: Survivor", "star-wars-jedi-survivor/maps/koboh"),
    ("star-wars-outlaws", "Star Wars Outlaws", "star-wars-outlaws/maps/toshara"),
    ("stardew-valley", "Stardew Valley", "stardew-valley/maps/pelican-town"),
    ("starfield", "Starfield", "starfield/maps/galaxy"),
    ("state-of-decay-2", "State of Decay 2", "state-of-decay-2/maps/cascade-hills"),
    ("subnautica", "Subnautica", "subnautica/maps/world"),
    ("subnautica-below-zero", "Subnautica: Below Zero", "subnautica-below-zero/maps/world"),
    ("tainted-grail-the-fall-of-avalon", "Tainted Grail: The Fall of Avalon", "tainted-grail-the-fall-of-avalon/maps/horns-of-the-south"),
    ("the-blood-of-dawnwalker", "The Blood of Dawnwalker", "the-blood-of-dawnwalker/maps/vale-sangora"),
    ("the-division-2", "Tom Clancy's The Division 2", "the-division-2/maps/washington-dc"),
    ("the-elder-scrolls-online", "The Elder Scrolls Online", "the-elder-scrolls-online/maps/tamriel"),
    ("the-forest", "The Forest", "the-forest/maps/peninsula"),
    ("the-outer-worlds", "The Outer Worlds", "the-outer-worlds/maps/halcyon"),
    ("tiny-tinas-wonderlands", "Tiny Tina's Wonderlands", "tiny-tinas-wonderlands/maps/overworld"),
    ("v-rising", "V Rising", "v-rising/maps/vardoran"),
    ("warhammer-40000-rogue-trader", "Warhammer 40,000: Rogue Trader", "warhammer-40000-rogue-trader/maps/koronus-expanse"),
    ("watch-dogs-legion", "Watch Dogs: Legion", "watch-dogs-legion/maps/london"),
    ("where-winds-meet", "Where Winds Meet", "where-winds-meet/maps/qinghe"),
    ("witcher-3", "The Witcher 3: Wild Hunt", "witcher-3/maps/white-orchard"),
]

_ROMAN_TO_ARABIC = {
    " ii": " 2",
    " iii": " 3",
    " iv": " 4",
    " v": " 5",
    " vi": " 6",
    " vii": " 7",
    " xvi": " 16",
}

_ALIASES: Dict[str, str] = {
    "ac shadows": "assassins-creed-shadows",
    "ac valhalla": "assassins-creed-valhalla",
    "ac odyssey": "assassins-creed-odyssey",
    "ac origins": "assassins-creed-origins",
    "ac mirage": "assassins-creed-mirage",
    "ac black flag": "assassins-creed-black-flag",
    "assassins creed black flag": "assassins-creed-black-flag",
    "assassins creed 4 black flag": "assassins-creed-black-flag",
    "skyrim": "skyrim",
    "witcher 3": "witcher-3",
    "the witcher 3": "witcher-3",
    "new world aeternum": "new-world",
    "diablo 4": "diablo-4",
    "diablo iv": "diablo-4",
    "division 2": "the-division-2",
    "the division 2": "the-division-2",
    "tom clancys the division 2": "the-division-2",
    "gta v": "gta-5",
    "gta 5": "gta-5",
    "rdr2": "red-dead-redemption-2",
    "stalker 2": "stalker-2",
    "s t a l k e r 2 heart of chornobyl": "stalker-2",
    "oblivion": "oblivion-remastered",
    "the elder scrolls 4 oblivion": "oblivion-remastered",
    "the elder scrolls v skyrim": "skyrim",
    "spider man": "marvels-spider-man",
    "marvels spider man": "marvels-spider-man",
    "marvel s spider man": "marvels-spider-man",
    "sekiro": "sekiro",
    "tainted grail fall of avalon": "tainted-grail-the-fall-of-avalon",
    "dying light 2 stay human": "dying-light-2",
    "dying light 2": "dying-light-2",
    "dying light the following": "dying-light",
    "state of decay 2 juggernaut": "state-of-decay-2",
    "resident evil 4": "resident-evil-4",
    "mass effect legendary": "mass-effect",
    "borderlands 2": "borderlands-2",
    "borderlands 3": "borderlands-3",
    "dark souls 3": "dark-souls-3",
    "dark souls iii": "dark-souls-3",
    "cyberpunk 2077": "cyberpunk-2077",
    "baldurs gate 3": "baldurs-gate-3",
    "monster hunter world": "monster-hunter-world",
    "monster hunter rise": "monster-hunter-rise",
    "monster hunter wilds": "monster-hunter-wilds",
    "remnant 2": "remnant-2",
    "remnant ii": "remnant-2",
    "final fantasy 16": "final-fantasy-16",
    "final fantasy 7 rebirth": "final-fantasy-7-rebirth",
    "horizon zero dawn": "horizon-zero-dawn",
    "horizon forbidden west": "horizon-forbidden-west",
    "death stranding": "death-stranding",
    "ghost of tsushima": "ghost-of-tsushima",
    "ghost of tsushima directors cut": "ghost-of-tsushima",
    "warhammer 40000 rogue trader": "warhammer-40000-rogue-trader",
    "warhammer 40 000 rogue trader": "warhammer-40000-rogue-trader",
}


def normalize_game_match_key(title: str) -> str:
    clean = str(title or "").replace("™", "").replace("®", "").replace("©", "")
    clean = clean.replace("’", "'").replace("‘", "'")
    clean = clean.replace("'", "")
    # Strip trailing edition qualifiers before punctuation collapse
    for _ in range(3):
        nxt = _EDITION_SUFFIX_RE.sub("", clean).strip()
        if nxt == clean:
            break
        clean = nxt
    clean = re.sub(r"[^a-zA-Z0-9]+", " ", clean).lower().strip()
    clean = re.sub(r"\s+", " ", clean)
    for _ in range(2):
        nxt = _EDITION_SUFFIX_RE.sub("", clean).strip()
        if nxt == clean:
            break
        clean = nxt
    return clean


def _to_arabic_variant(key: str) -> str:
    out = f" {key} "
    for rom, dig in _ROMAN_TO_ARABIC.items():
        out = out.replace(f"{rom} ", f"{dig} ")
    return re.sub(r"\s+", " ", out).strip()


_BY_SLUG: Dict[str, Dict[str, str]] = {}
_BY_KEY: Dict[str, Dict[str, str]] = {}

for _slug, _title, _path in MAPGENIE_CATALOG:
    _entry = {
        "slug": _slug,
        "title": _title,
        "url": f"https://mapgenie.io/{_path}",
        "embed_url": f"https://mapgenie.io/{_path}?embed=light",
    }
    _BY_SLUG[_slug] = _entry
    _k = normalize_game_match_key(_title)
    _BY_KEY[_k] = _entry
    _BY_KEY[_to_arabic_variant(_k)] = _entry
    if _k.startswith("the "):
        _BY_KEY[_k[4:]] = _entry

for _alias_raw, _target_slug in _ALIASES.items():
    if _target_slug in _BY_SLUG:
        _BY_KEY[normalize_game_match_key(_alias_raw)] = _BY_SLUG[_target_slug]


def match_mapgenie_for_title(title: str) -> Optional[Dict[str, str]]:
    if not title or not str(title).strip():
        return None
    key = normalize_game_match_key(title)
    if not key:
        return None
    for cand in (key, _to_arabic_variant(key), key[4:] if key.startswith("the ") else ""):
        if cand and cand in _BY_KEY:
            return dict(_BY_KEY[cand])
    # Try prefix before colon (e.g. "Game Title: Subtitle Edition")
    if ":" in str(title):
        base = str(title).split(":", 1)[0]
        base_k = normalize_game_match_key(base)
        if base_k and len(base_k) >= 6 and base_k in _BY_KEY:
            return dict(_BY_KEY[base_k])
    return None


def sweep_library_mapgenie(
    conn: sqlite3.Connection,
    *,
    overwrite: bool = False,
) -> Dict[str, Any]:
    rows = conn.execute(
        "SELECT id, title, mapgenie_url, companion_game_id FROM sq_library_games ORDER BY playtime_forever_min DESC"
    ).fetchall()
    updated_lib = 0
    matched_lib = 0
    sample_matches: List[Dict[str, str]] = []

    for r in rows:
        existing = str(r["mapgenie_url"] or "").strip()
        match = match_mapgenie_for_title(str(r["title"] or ""))
        if not match:
            if existing:
                matched_lib += 1
            continue
        matched_lib += 1
        if len(sample_matches) < 20:
            sample_matches.append({"title": str(r["title"]), "url": match["url"], "embed_url": match["embed_url"]})
        if overwrite or not existing:
            conn.execute(
                "UPDATE sq_library_games SET mapgenie_url = ? WHERE id = ?",
                (match["embed_url"], int(r["id"])),
            )
            updated_lib += 1

    # Also fill blank map_embed_url on Companion games (never touch bellwright)
    updated_comp = 0
    comp_rows = conn.execute("SELECT id, name, map_embed_url FROM sq_games").fetchall()
    for gr in comp_rows:
        gid = str(gr["id"] or "").lower()
        if gid == "bellwright":
            continue
        existing_embed = str(gr["map_embed_url"] or "").strip()
        if existing_embed and not overwrite:
            continue
        match = match_mapgenie_for_title(str(gr["name"] or ""))
        if match:
            conn.execute(
                "UPDATE sq_games SET map_embed_url = ? WHERE id = ?",
                (match["embed_url"], str(gr["id"])),
            )
            updated_comp += 1

    conn.commit()
    return {
        "total_library": len(rows),
        "matched_library": matched_lib,
        "updated_library": updated_lib,
        "updated_companions": updated_comp,
        "catalog_size": len(MAPGENIE_CATALOG),
        "sample_matches": sample_matches,
    }
