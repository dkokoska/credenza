import re
from typing import Any, Dict, List, Optional, Tuple

THEATERS: List[Dict[str, Any]] = [
    {
        "id": "global",
        "name": "Global Overview",
        "short_name": "Global",
        "description": "Cross-theater flashpoint monitoring across Middle East, Eastern Europe, East Asia, and maritime chokepoints.",
        "center_lat": 24.0,
        "center_lng": 34.0,
        "zoom": 2,
        "gdelt_query": '(airstrike OR missile OR shelling OR "drone strike" OR mobilization OR blockade OR warship OR "nuclear test") sourcelang:english',
        "market_channels": ["Crude Oil", "Gold", "VIX", "Defense"],
    },
    {
        "id": "iran_me",
        "name": "Iran & Middle East",
        "short_name": "Iran & ME",
        "description": "Iran, Israel, Lebanon, Gaza, Syria, Iraq, Yemen/Red Sea maritime corridor, and Strait of Hormuz.",
        "center_lat": 30.5,
        "center_lng": 47.0,
        "zoom": 5,
        "gdelt_query": '(Iran OR Tehran OR Hormuz OR Hezbollah OR Houthi OR Israel OR Gaza OR Lebanon OR "Red Sea") (strike OR missile OR drone OR attack OR military OR nuclear OR naval) sourcelang:english',
        "market_channels": ["Crude Oil", "Hormuz Shipping", "Gold", "Defense"],
    },
    {
        "id": "ukraine",
        "name": "Ukraine & Black Sea",
        "short_name": "Ukraine",
        "description": "Eastern and southern frontlines, Kursk salient, deep drone/missile strikes, energy grid, and Black Sea grain/naval corridor.",
        "center_lat": 48.5,
        "center_lng": 33.5,
        "zoom": 6,
        "gdelt_query": '(Ukraine OR Kyiv OR Donbas OR Crimea OR Kharkiv OR Odesa OR Donetsk OR Kursk) (strike OR missile OR drone OR frontline OR artillery OR attack OR Russian) sourcelang:english',
        "market_channels": ["Wheat / Grain", "European Gas", "Defense"],
    },
    {
        "id": "korea",
        "name": "Korean Peninsula",
        "short_name": "Korea",
        "description": "DPRK ballistic/ICBM launches, Yongbyon nuclear complex, DMZ provocations, and allied deterrence drills.",
        "center_lat": 38.2,
        "center_lng": 127.3,
        "zoom": 6,
        "gdelt_query": '("North Korea" OR Pyongyang OR "Korean Peninsula" OR DMZ OR ICBM OR "Kim Jong Un") (missile OR nuclear OR military OR drill OR launch OR troop OR provocation) sourcelang:english',
        "market_channels": ["Semiconductors", "Defense", "USD / Yen Safe Haven"],
    },
    {
        "id": "indo_pacific",
        "name": "Taiwan Strait & Indo-Pacific",
        "short_name": "Indo-Pacific",
        "description": "Taiwan ADIZ/median-line crossings, South China Sea reefs/blockades, and PLA naval exercises.",
        "center_lat": 22.5,
        "center_lng": 120.5,
        "zoom": 5,
        "gdelt_query": '(Taiwan OR "South China Sea" OR "Taiwan Strait" OR PLA OR Spratly OR Philippines) (military OR warship OR blockade OR incursion OR drill OR missile OR clash) sourcelang:english',
        "market_channels": ["Semiconductors", "TSM / Foundry Supply", "Container Shipping"],
    },
    {
        "id": "africa_other",
        "name": "Sudan, Red Sea & Sahel",
        "short_name": "Sudan / Red Sea",
        "description": "Sudan civil conflict, Bab el-Mandeb shipping interdiction, Horn of Africa, and Sahel insurgencies.",
        "center_lat": 14.5,
        "center_lng": 34.0,
        "zoom": 4,
        "gdelt_query": '(Sudan OR Khartoum OR Darfur OR "Bab el-Mandeb" OR Yemen OR Sahel OR Somalia) (attack OR clash OR airstrike OR rebel OR RSF OR Houthi OR militia) sourcelang:english',
        "market_channels": ["Red Sea Freight", "Gold", "Oil Transit"],
    },
]

THEATER_BY_ID: Dict[str, Dict[str, Any]] = {t["id"]: t for t in THEATERS}
REGIONAL_THEATER_IDS: List[str] = ["iran_me", "ukraine", "korea", "indo_pacific", "africa_other"]

STRATEGIC_SITES: List[Dict[str, Any]] = [
    {
        "id": "hormuz",
        "name": "Strait of Hormuz",
        "theater": "iran_me",
        "lat": 26.56,
        "lng": 56.25,
        "site_type": "chokepoint",
        "summary": "Critical global oil & LNG transit chokepoint (~20% of world petroleum consumption).",
        "market_channels": ["CL=F", "BZ=F", "XLE"],
    },
    {
        "id": "natanz",
        "name": "Natanz Nuclear Facility",
        "theater": "iran_me",
        "lat": 33.72,
        "lng": 51.72,
        "site_type": "nuclear",
        "summary": "Primary Iranian underground uranium enrichment complex.",
        "market_channels": ["CL=F", "GLD", "^VIX"],
    },
    {
        "id": "isfahan",
        "name": "Isfahan Air & Nuclear Hub",
        "theater": "iran_me",
        "lat": 32.65,
        "lng": 51.67,
        "site_type": "base",
        "summary": "Strategic airbase and nuclear technology research center in central Iran.",
        "market_channels": ["CL=F", "ITA"],
    },
    {
        "id": "tehran",
        "name": "Tehran",
        "theater": "iran_me",
        "lat": 35.69,
        "lng": 51.39,
        "site_type": "capital",
        "summary": "Command and political center of Iran.",
        "market_channels": ["CL=F", "BZ=F"],
    },
    {
        "id": "tel_aviv",
        "name": "Tel Aviv",
        "theater": "iran_me",
        "lat": 32.08,
        "lng": 34.78,
        "site_type": "capital",
        "summary": "Israeli defense headquarters (Kirya) and central metropolitan hub.",
        "market_channels": ["ITA", "GLD", "^VIX"],
    },
    {
        "id": "beirut",
        "name": "Beirut",
        "theater": "iran_me",
        "lat": 33.89,
        "lng": 35.50,
        "site_type": "frontline",
        "summary": "Levant escalation flashpoint and northern Israel-Lebanon theater axis.",
        "market_channels": ["CL=F", "GLD"],
    },
    {
        "id": "bab_el_mandeb",
        "name": "Bab el-Mandeb Strait",
        "theater": "africa_other",
        "lat": 12.58,
        "lng": 43.33,
        "site_type": "chokepoint",
        "summary": "Red Sea maritime chokepoint facing anti-ship missile and drone interdiction.",
        "market_channels": ["BZ=F", "WEAT", "XLE"],
    },
    {
        "id": "suez_canal",
        "name": "Suez Canal Corridor",
        "theater": "iran_me",
        "lat": 29.97,
        "lng": 32.55,
        "site_type": "chokepoint",
        "summary": "Europe–Asia shipping artery sensitive to Red Sea security conditions.",
        "market_channels": ["BZ=F", "XLE"],
    },
    {
        "id": "kyiv",
        "name": "Kyiv",
        "theater": "ukraine",
        "lat": 50.45,
        "lng": 30.52,
        "site_type": "capital",
        "summary": "Ukrainian capital and air-defense focal point against long-range drone/missile barrages.",
        "market_channels": ["ITA", "LMT", "RTX"],
    },
    {
        "id": "pokrovsk",
        "name": "Donetsk / Pokrovsk Front",
        "theater": "ukraine",
        "lat": 48.28,
        "lng": 37.18,
        "site_type": "frontline",
        "summary": "High-intensity Donbas ground combat and logistics sector.",
        "market_channels": ["LMT", "NOC", "ITA"],
    },
    {
        "id": "kharkiv",
        "name": "Kharkiv Sector",
        "theater": "ukraine",
        "lat": 49.99,
        "lng": 36.23,
        "site_type": "frontline",
        "summary": "Northeastern border defense zone and energy infrastructure target.",
        "market_channels": ["ITA", "WEAT"],
    },
    {
        "id": "sevastopol",
        "name": "Sevastopol / Crimea",
        "theater": "ukraine",
        "lat": 44.61,
        "lng": 33.52,
        "site_type": "base",
        "summary": "Black Sea naval staging base contested by USVs and long-range strike missiles.",
        "market_channels": ["WEAT", "BZ=F"],
    },
    {
        "id": "odesa",
        "name": "Odesa Maritime Corridor",
        "theater": "ukraine",
        "lat": 46.48,
        "lng": 30.72,
        "site_type": "chokepoint",
        "summary": "Primary Ukrainian Black Sea grain & commercial export port.",
        "market_channels": ["WEAT", "BZ=F"],
    },
    {
        "id": "pyongyang",
        "name": "Pyongyang",
        "theater": "korea",
        "lat": 39.04,
        "lng": 125.76,
        "site_type": "capital",
        "summary": "DPRK leadership, missile command, and strategic launch planning hub.",
        "market_channels": ["SMH", "ITA", "GLD"],
    },
    {
        "id": "korean_dmz",
        "name": "Korean DMZ / Panmunjom",
        "theater": "korea",
        "lat": 37.96,
        "lng": 126.68,
        "site_type": "frontline",
        "summary": "Heavily fortified inter-Korean border; flashpoint for artillery/border incidents.",
        "market_channels": ["SMH", "TSM", "^VIX"],
    },
    {
        "id": "yongbyon",
        "name": "Yongbyon Nuclear Complex",
        "theater": "korea",
        "lat": 39.80,
        "lng": 125.75,
        "site_type": "nuclear",
        "summary": "North Korean plutonium and uranium enrichment nuclear facility.",
        "market_channels": ["GLD", "LMT", "SMH"],
    },
    {
        "id": "taiwan_strait",
        "name": "Taiwan Strait Median Line",
        "theater": "indo_pacific",
        "lat": 24.15,
        "lng": 119.50,
        "site_type": "chokepoint",
        "summary": "High-stakes maritime & air corridor guarding global advanced semiconductor supply.",
        "market_channels": ["TSM", "SMH", "^VIX", "LMT"],
    },
    {
        "id": "taipei",
        "name": "Taipei / Hsinchu",
        "theater": "indo_pacific",
        "lat": 25.03,
        "lng": 121.56,
        "site_type": "capital",
        "summary": "Taiwan political capital and semiconductor manufacturing corridor.",
        "market_channels": ["TSM", "SMH"],
    },
    {
        "id": "spratly_shoals",
        "name": "Scarborough / Spratly Reefs",
        "theater": "indo_pacific",
        "lat": 15.15,
        "lng": 117.75,
        "site_type": "chokepoint",
        "summary": "Contested South China Sea maritime resupply & coast guard confrontation zone.",
        "market_channels": ["SMH", "BZ=F"],
    },
    {
        "id": "khartoum",
        "name": "Khartoum",
        "theater": "africa_other",
        "lat": 15.50,
        "lng": 32.56,
        "site_type": "frontline",
        "summary": "Epicenter of Sudan SAF–RSF urban fighting and humanitarian crisis.",
        "market_channels": ["GLD"],
    },
]

TACTICAL_OVERLAYS: List[Dict[str, Any]] = [
    {
        "id": "ukraine_frontline",
        "name": "Ukraine Eastern & Southern Frontline Axis",
        "theater": "ukraine",
        "overlay_type": "frontline",
        "color": "#fb7185",
        "summary": "Active contact zone stretching from Kharkiv/Kupiansk through Donbas/Pokrovsk to Zaporizhzhia & Kherson.",
        "points": [
            [50.28, 36.93],
            [49.71, 37.62],
            [48.59, 37.84],
            [48.28, 37.18],
            [47.84, 35.14],
            [46.64, 32.62],
        ],
    },
    {
        "id": "black_sea_grain",
        "name": "Black Sea Grain & Naval Corridor",
        "theater": "ukraine",
        "overlay_type": "shipping",
        "color": "#22d3ee",
        "summary": "Commercial grain export lane hugging the western Black Sea littoral from Odesa toward the Bosphorus.",
        "points": [
            [46.48, 30.72],
            [45.10, 29.85],
            [43.65, 28.75],
            [42.10, 28.15],
            [41.25, 29.10],
        ],
    },
    {
        "id": "hormuz_lane",
        "name": "Strait of Hormuz Tanker Corridor",
        "theater": "iran_me",
        "overlay_type": "shipping",
        "color": "#38bdf8",
        "summary": "Primary Persian Gulf–Gulf of Oman hydrocarbon transit TSS (~20% of global oil supply).",
        "points": [
            [27.85, 50.80],
            [26.75, 54.40],
            [26.56, 56.25],
            [26.15, 56.75],
            [24.90, 58.10],
        ],
    },
    {
        "id": "red_sea_corridor",
        "name": "Red Sea / Bab el-Mandeb Transit Lane",
        "theater": "africa_other",
        "overlay_type": "shipping",
        "color": "#f59e0b",
        "summary": "High-threat maritime corridor exposed to anti-ship missile, USV, and UAV interdiction.",
        "points": [
            [29.97, 32.55],
            [24.50, 36.40],
            [18.20, 40.20],
            [14.20, 42.65],
            [12.58, 43.33],
            [12.10, 45.60],
        ],
    },
    {
        "id": "korean_dmz_line",
        "name": "Korean Military Demarcation Line (DMZ)",
        "theater": "korea",
        "overlay_type": "demarcation",
        "color": "#f43f5e",
        "summary": "Fortified inter-Korean cease-fire demarcation line across the 38th parallel.",
        "points": [
            [37.75, 126.18],
            [37.96, 126.68],
            [38.24, 127.12],
            [38.30, 127.85],
            [38.61, 128.36],
        ],
    },
    {
        "id": "taiwan_median_line",
        "name": "Taiwan Strait Median Line",
        "theater": "indo_pacific",
        "overlay_type": "demarcation",
        "color": "#f97316",
        "summary": "Informal mid-strait air & naval buffer subject to frequent PLA crossings.",
        "points": [
            [26.30, 121.35],
            [25.25, 120.45],
            [24.15, 119.50],
            [23.00, 118.60],
            [22.10, 118.10],
        ],
    },
]

SPECIFIC_LOCATION_GAZETTEER: Dict[str, Tuple[float, float, str, str]] = {
    # Iran & Middle East
    "tehran": (35.69, 51.39, "Tehran, Iran", "iran_me"),
    "isfahan": (32.65, 51.67, "Isfahan, Iran", "iran_me"),
    "natanz": (33.72, 51.72, "Natanz, Iran", "iran_me"),
    "fordow": (34.88, 50.99, "Fordow, Iran", "iran_me"),
    "bushehr": (28.92, 50.82, "Bushehr, Iran", "iran_me"),
    "parchin": (35.52, 51.77, "Parchin, Iran", "iran_me"),
    "qom": (34.64, 50.88, "Qom, Iran", "iran_me"),
    "mashhad": (36.30, 59.61, "Mashhad, Iran", "iran_me"),
    "tabriz": (38.08, 46.29, "Tabriz, Iran", "iran_me"),
    "shiraz": (29.59, 52.58, "Shiraz, Iran", "iran_me"),
    "ahvaz": (31.32, 48.67, "Ahvaz, Iran", "iran_me"),
    "kermanshah": (34.31, 47.06, "Kermanshah, Iran", "iran_me"),
    "kharg island": (29.23, 50.32, "Kharg Island, Iran", "iran_me"),
    "chabahar": (25.29, 60.64, "Chabahar, Iran", "iran_me"),
    "strait of hormuz": (26.56, 56.25, "Strait of Hormuz", "iran_me"),
    "hormuz": (26.56, 56.25, "Strait of Hormuz", "iran_me"),
    "persian gulf": (26.50, 52.50, "Persian Gulf", "iran_me"),
    "bandar abbas": (27.18, 56.28, "Bandar Abbas, Iran", "iran_me"),
    "tel aviv": (32.08, 34.78, "Tel Aviv, Israel", "iran_me"),
    "jerusalem": (31.77, 35.21, "Jerusalem", "iran_me"),
    "haifa": (32.79, 34.99, "Haifa, Israel", "iran_me"),
    "eilat": (29.56, 34.95, "Eilat, Israel", "iran_me"),
    "golan heights": (33.00, 35.75, "Golan Heights", "iran_me"),
    "west bank": (32.00, 35.25, "West Bank", "iran_me"),
    "gaza city": (31.51, 34.45, "Gaza City", "iran_me"),
    "gaza": (31.50, 34.47, "Gaza", "iran_me"),
    "khan younis": (31.34, 34.30, "Khan Younis, Gaza", "iran_me"),
    "rafah": (31.29, 34.25, "Rafah", "iran_me"),
    "beirut": (33.89, 35.50, "Beirut, Lebanon", "iran_me"),
    "sidon": (33.56, 35.37, "Sidon, Lebanon", "iran_me"),
    "tyre": (33.27, 35.20, "Tyre, Lebanon", "iran_me"),
    "litani": (33.32, 35.42, "Litani River, Lebanon", "iran_me"),
    "baalbek": (34.01, 36.21, "Baalbek, Lebanon", "iran_me"),
    "damascus": (33.51, 36.28, "Damascus, Syria", "iran_me"),
    "aleppo": (36.20, 37.13, "Aleppo, Syria", "iran_me"),
    "idlib": (35.93, 36.63, "Idlib, Syria", "iran_me"),
    "latakia": (35.53, 35.79, "Latakia, Syria", "iran_me"),
    "tartus": (34.89, 35.89, "Tartus, Syria", "iran_me"),
    "deir ez-zor": (35.34, 40.14, "Deir ez-Zor, Syria", "iran_me"),
    "homs": (34.73, 36.72, "Homs, Syria", "iran_me"),
    "baghdad": (33.31, 44.36, "Baghdad, Iraq", "iran_me"),
    "erbil": (36.19, 44.01, "Erbil, Iraq", "iran_me"),
    "mosul": (36.34, 43.13, "Mosul, Iraq", "iran_me"),
    "basra": (30.51, 47.78, "Basra, Iraq", "iran_me"),
    "red sea": (20.00, 38.50, "Red Sea", "iran_me"),
    "suez canal": (29.97, 32.55, "Suez Canal", "iran_me"),
    "gulf of aden": (12.50, 46.50, "Gulf of Aden", "iran_me"),
    "hodeidah": (14.80, 42.95, "Hodeidah, Yemen", "iran_me"),
    "sanaa": (15.37, 44.19, "Sanaa, Yemen", "iran_me"),
    "aden": (12.78, 45.02, "Aden, Yemen", "iran_me"),
    "marib": (15.47, 45.32, "Marib, Yemen", "iran_me"),
    "bab el-mandeb": (12.58, 43.33, "Bab el-Mandeb", "africa_other"),
    # Ukraine & Black Sea
    "kyiv": (50.45, 30.52, "Kyiv, Ukraine", "ukraine"),
    "kiev": (50.45, 30.52, "Kyiv, Ukraine", "ukraine"),
    "kharkiv": (49.99, 36.23, "Kharkiv, Ukraine", "ukraine"),
    "sumy": (50.91, 34.80, "Sumy, Ukraine", "ukraine"),
    "chernihiv": (51.50, 31.29, "Chernihiv, Ukraine", "ukraine"),
    "poltava": (49.59, 34.55, "Poltava, Ukraine", "ukraine"),
    "odesa": (46.48, 30.72, "Odesa, Ukraine", "ukraine"),
    "odessa": (46.48, 30.72, "Odesa, Ukraine", "ukraine"),
    "mykolaiv": (46.97, 31.99, "Mykolaiv, Ukraine", "ukraine"),
    "kryvyi rih": (47.91, 33.39, "Kryvyi Rih, Ukraine", "ukraine"),
    "donetsk": (48.01, 37.80, "Donetsk, Ukraine", "ukraine"),
    "pokrovsk": (48.28, 37.18, "Pokrovsk, Ukraine", "ukraine"),
    "avdiivka": (48.14, 37.74, "Avdiivka Sector", "ukraine"),
    "bakhmut": (48.59, 38.00, "Bakhmut Sector", "ukraine"),
    "chasiv yar": (48.59, 37.84, "Chasiv Yar, Ukraine", "ukraine"),
    "kupiansk": (49.71, 37.62, "Kupiansk, Ukraine", "ukraine"),
    "lyman": (48.99, 37.80, "Lyman Sector", "ukraine"),
    "kramatorsk": (48.74, 37.58, "Kramatorsk, Ukraine", "ukraine"),
    "sloviansk": (48.85, 37.62, "Sloviansk, Ukraine", "ukraine"),
    "mariupol": (47.10, 37.55, "Mariupol", "ukraine"),
    "melitopol": (46.85, 35.37, "Melitopol", "ukraine"),
    "donbas": (48.20, 37.80, "Donbas Sector", "ukraine"),
    "zaporizhzhia": (47.84, 35.14, "Zaporizhzhia, Ukraine", "ukraine"),
    "dnipro": (48.46, 35.05, "Dnipro, Ukraine", "ukraine"),
    "kherson": (46.64, 32.62, "Kherson, Ukraine", "ukraine"),
    "crimea": (44.95, 34.10, "Crimea", "ukraine"),
    "sevastopol": (44.61, 33.52, "Sevastopol, Crimea", "ukraine"),
    "kerch bridge": (45.30, 36.51, "Kerch Strait Bridge", "ukraine"),
    "kerch": (45.35, 36.47, "Kerch, Crimea", "ukraine"),
    "novorossiysk": (44.72, 37.77, "Novorossiysk, Black Sea", "ukraine"),
    "kursk": (51.73, 36.19, "Kursk Sector", "ukraine"),
    "belgorod": (50.60, 36.59, "Belgorod Sector", "ukraine"),
    "rostov": (47.24, 39.70, "Rostov-on-Don", "ukraine"),
    "krasnodar": (45.04, 38.98, "Krasnodar", "ukraine"),
    "engels": (51.48, 46.20, "Engels Airbase", "ukraine"),
    "voronezh": (51.67, 39.20, "Voronezh", "ukraine"),
    "bryansk": (53.24, 34.37, "Bryansk", "ukraine"),
    "kaliningrad": (54.71, 20.45, "Kaliningrad", "ukraine"),
    "moscow": (55.76, 37.62, "Moscow, Russia", "ukraine"),
    "black sea": (43.40, 34.00, "Black Sea", "ukraine"),
    "lviv": (49.84, 24.03, "Lviv, Ukraine", "ukraine"),
    # Korean Peninsula
    "pyongyang": (39.04, 125.76, "Pyongyang, DPRK", "korea"),
    "seoul": (37.57, 126.98, "Seoul, South Korea", "korea"),
    "incheon": (37.46, 126.71, "Incheon, South Korea", "korea"),
    "busan": (35.18, 129.08, "Busan, South Korea", "korea"),
    "pyeongtaek": (36.99, 127.01, "Camp Humphreys / Pyeongtaek", "korea"),
    "osan": (37.09, 127.03, "Osan Air Base", "korea"),
    "dmz": (37.96, 126.68, "Korean DMZ", "korea"),
    "panmunjom": (37.96, 126.68, "Panmunjom DMZ", "korea"),
    "yeonpyeong": (37.66, 125.70, "Yeonpyeong Island", "korea"),
    "yongbyon": (39.80, 125.75, "Yongbyon, DPRK", "korea"),
    "punggye-ri": (41.28, 129.08, "Punggye-ri Test Site", "korea"),
    "wonsan": (39.15, 127.44, "Wonsan, DPRK", "korea"),
    "sohae": (39.66, 124.71, "Sohae Launch Facility", "korea"),
    "sinpo": (40.03, 128.19, "Sinpo Naval Yard, DPRK", "korea"),
    "hamhung": (39.92, 127.54, "Hamhung, DPRK", "korea"),
    "nampo": (38.73, 125.41, "Nampo, DPRK", "korea"),
    "kaesong": (37.97, 126.55, "Kaesong, DPRK", "korea"),
    "korean peninsula": (38.00, 127.20, "Korean Peninsula", "korea"),
    # Taiwan Strait & Indo-Pacific
    "taipei": (25.03, 121.56, "Taipei, Taiwan", "indo_pacific"),
    "hsinchu": (24.81, 120.97, "Hsinchu Semiconductor Hub", "indo_pacific"),
    "kaohsiung": (22.63, 120.30, "Kaohsiung, Taiwan", "indo_pacific"),
    "taichung": (24.15, 120.67, "Taichung, Taiwan", "indo_pacific"),
    "kinmen": (24.44, 118.33, "Kinmen Islands", "indo_pacific"),
    "matsu": (26.16, 119.93, "Matsu Islands", "indo_pacific"),
    "penghu": (23.57, 119.58, "Penghu Islands", "indo_pacific"),
    "taiwan strait": (24.15, 119.50, "Taiwan Strait", "indo_pacific"),
    "bashi channel": (21.50, 121.00, "Bashi Channel", "indo_pacific"),
    "xiamen": (24.48, 118.09, "Xiamen, China", "indo_pacific"),
    "hainan": (19.20, 109.75, "Hainan Island", "indo_pacific"),
    "south china sea": (14.50, 114.50, "South China Sea", "indo_pacific"),
    "second thomas shoal": (9.75, 115.86, "Second Thomas Shoal", "indo_pacific"),
    "scarborough": (15.15, 117.75, "Scarborough Shoal", "indo_pacific"),
    "mischief reef": (9.90, 115.53, "Mischief Reef", "indo_pacific"),
    "spratly": (10.70, 115.80, "Spratly Islands", "indo_pacific"),
    "manila": (14.60, 120.98, "Manila, Philippines", "indo_pacific"),
    "luzon": (16.50, 121.00, "Luzon, Philippines", "indo_pacific"),
    "subic bay": (14.82, 120.28, "Subic Bay", "indo_pacific"),
    "palawan": (9.84, 118.74, "Palawan, Philippines", "indo_pacific"),
    "okinawa": (26.21, 127.68, "Okinawa, Japan", "indo_pacific"),
    "yokosuka": (35.28, 139.67, "Yokosuka Naval Base", "indo_pacific"),
    "guam": (13.44, 144.79, "Guam", "indo_pacific"),
    # Sudan, Red Sea & Sahel
    "khartoum": (15.50, 32.56, "Khartoum, Sudan", "africa_other"),
    "omdurman": (15.64, 32.48, "Omdurman, Sudan", "africa_other"),
    "port sudan": (19.62, 37.22, "Port Sudan", "africa_other"),
    "el fasher": (13.63, 25.35, "El Fasher, Darfur", "africa_other"),
    "nyala": (12.05, 24.88, "Nyala, Sudan", "africa_other"),
    "darfur": (13.60, 25.35, "Darfur, Sudan", "africa_other"),
    "djibouti": (11.59, 43.15, "Djibouti / Bab el-Mandeb", "africa_other"),
    "mogadishu": (2.05, 45.32, "Mogadishu, Somalia", "africa_other"),
    "kismayo": (-0.36, 42.55, "Kismayo, Somalia", "africa_other"),
    "addis ababa": (9.03, 38.74, "Addis Ababa, Ethiopia", "africa_other"),
    "bamako": (12.64, -8.00, "Bamako, Mali", "africa_other"),
    "niamey": (13.51, 2.13, "Niamey, Niger", "africa_other"),
    "gao": (16.27, -0.04, "Gao, Mali", "africa_other"),
    "goma": (-1.68, 29.22, "Goma, DR Congo", "africa_other"),
    "port-au-prince": (18.54, -72.34, "Port-au-Prince, Haiti", "africa_other"),
}

COUNTRY_GAZETTEER: Dict[str, Tuple[float, float, str, str]] = {
    "iran": (32.43, 53.69, "Iran", "iran_me"),
    "israel": (31.50, 34.85, "Israel", "iran_me"),
    "lebanon": (33.85, 35.86, "Lebanon", "iran_me"),
    "syria": (34.80, 38.99, "Syria", "iran_me"),
    "iraq": (33.22, 43.68, "Iraq", "iran_me"),
    "yemen": (15.55, 48.52, "Yemen", "iran_me"),
    "ukraine": (48.38, 31.17, "Ukraine", "ukraine"),
    "north korea": (39.50, 126.50, "North Korea", "korea"),
    "dprk": (39.50, 126.50, "North Korea", "korea"),
    "south korea": (36.50, 127.80, "South Korea", "korea"),
    "taiwan": (23.70, 121.00, "Taiwan", "indo_pacific"),
    "philippines": (12.88, 121.77, "Philippines", "indo_pacific"),
    "myanmar": (19.76, 96.07, "Myanmar", "indo_pacific"),
    "sudan": (15.50, 32.56, "Sudan", "africa_other"),
    "somalia": (5.15, 46.20, "Somalia", "africa_other"),
    "sahel": (14.50, 2.00, "Sahel Region", "africa_other"),
    "mali": (17.57, -4.00, "Mali", "africa_other"),
}

LOCATION_GAZETTEER: Dict[str, Tuple[float, float, str, str]] = {
    **COUNTRY_GAZETTEER,
    **SPECIFIC_LOCATION_GAZETTEER,
}

_THEATER_PATTERNS: List[Tuple[str, re.Pattern]] = [
    (
        "iran_me",
        re.compile(
            r"\b(?:iran|iranian|tehran|hormuz|isfahan|natanz|irgc|hezbollah|houthi|israel|idf|gaza|hamas|beirut|lebanon|syria|damascus|iraq|red sea|yemen|netanyahu)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ukraine",
        re.compile(
            r"\b(?:ukraine|ukrainian|kyiv|kiev|zelensky|donbas|donetsk|pokrovsk|kharkiv|odesa|odessa|crimea|sevastopol|kursk|belgorod|black sea|zaporizhzhia|kherson|kremlin|moscow)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "korea",
        re.compile(
            r"\b(?:north korea|south korea|korean peninsula|pyongyang|seoul|dprk|kim jong|yongbyon|dmz|icbm|ballistic missile)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "indo_pacific",
        re.compile(
            r"\b(?:taiwan|taipei|taiwan strait|south china sea|pla\b|spratly|scarborough|philippines|manila|okinawa|guam|aukus|indo-pacific)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "africa_other",
        re.compile(
            r"\b(?:sudan|khartoum|darfur|rsf|sahel|mali|niger|burkina|somalia|al-shabaab|ethiopia|bab el-mandeb|haiti|myanmar)\b",
            re.IGNORECASE,
        ),
    ),
]

_CATEGORY_PATTERNS: List[Tuple[str, re.Pattern]] = [
    (
        "nuclear_wmd",
        re.compile(r"\b(?:nuclear|uranium|enrichment|warhead|icbm|atomic|radiological|iaea|plutonium|chemical weapon)\b", re.IGNORECASE),
    ),
    (
        "airstrike_missile",
        re.compile(r"\b(?:airstrike|air strike|missile|ballistic|drone strike|uav|barrage|bombardment|rocket|intercept|air defense)\b", re.IGNORECASE),
    ),
    (
        "naval_maritime",
        re.compile(r"\b(?:warship|navy|naval|carrier|destroyer|submarine|frigate|tanker|vessel|shipping|blockade|strait|maritime|usv)\b", re.IGNORECASE),
    ),
    (
        "energy_infra",
        re.compile(r"\b(?:oil|refinery|pipeline|power grid|substation|blackout|energy infrastructure|lng|tanker|export terminal)\b", re.IGNORECASE),
    ),
    (
        "ground_combat",
        re.compile(r"\b(?:frontline|artillery|shelling|offensive|assault|troop|battalion|infantry|armored|capture|clash|skirmish|invasion)\b", re.IGNORECASE),
    ),
    (
        "cyber_intel",
        re.compile(r"\b(?:cyber|hack|espionage|satellite|reconnaissance|intel|sabotage|jamming|electronic warfare)\b", re.IGNORECASE),
    ),
    (
        "diplomacy_sanctions",
        re.compile(r"\b(?:sanctions|ceasefire|treaty|talks|envoy|summit|embargo|ultimatum|alliance|nato|un security council)\b", re.IGNORECASE),
    ),
]

_CONFLICT_RELEVANT_RE = re.compile(
    r"\b(?:war|conflict|strike|airstrike|missile|drone|rocket|bomb|attack|military|army|navy|naval|troop|frontline|nuclear|icbm|sanction|ceasefire|escalation|clash|rebel|militia|artillery|defense|defence|security|blockade|warship|mobilization|hormuz|taiwan|ukraine|iran|israel|north korea|pyongyang|sudan|russia|gaza|hezbollah|houthi)\b",
    re.IGNORECASE,
)

_CRITICAL_KW_RE = re.compile(
    r"\b(?:nuclear|icbm|ballistic missile|missile strike|drone swarm|invasion|major strike|mass casualty|massive barrage|declaration of war|blockade|strait closed|strait of hormuz|tanker hit|tanker attacked|warship hit|sunk|mobilization|retaliatory strike|killed in strike)\b",
    re.IGNORECASE,
)
_HIGH_KW_RE = re.compile(
    r"\b(?:airstrike|missile|drone strike|shelling|artillery|offensive|clash|killed|casualties|warship|incursion|air defense|sabotage|assassination)\b",
    re.IGNORECASE,
)
_ELEVATED_KW_RE = re.compile(
    r"\b(?:drill|exercise|warning|sanction|deployment|patrol|build-?up|tension|alert|intercept|enrichment)\b",
    re.IGNORECASE,
)


def classify_theater(text: str, default_theater: str = "global") -> str:
    body = (text or "").strip()
    if not body:
        return default_theater
    scores: Dict[str, int] = {}
    for tid, pat in _THEATER_PATTERNS:
        hits = len(pat.findall(body))
        if hits > 0:
            scores[tid] = hits
    if scores:
        return max(scores.items(), key=lambda kv: kv[1])[0]
    return default_theater if default_theater in THEATER_BY_ID else "global"


def classify_category(text: str) -> str:
    body = (text or "").strip()
    if not body:
        return "general"
    for cat, pat in _CATEGORY_PATTERNS:
        if pat.search(body):
            return cat
    return "general"


def score_severity(
    text: str,
    tone: Optional[float] = None,
    mention_count: int = 1,
) -> Tuple[int, str]:
    body = (text or "").strip()
    score = 38
    if _CRITICAL_KW_RE.search(body):
        score += 44
    elif _HIGH_KW_RE.search(body):
        score += 26
    elif _ELEVATED_KW_RE.search(body):
        score += 12

    if tone is not None and tone < 0:
        score += min(18, int(abs(tone) * 2.2))

    if mention_count > 1:
        score += min(16, int(mention_count * 1.5))

    score = max(10, min(100, score))
    if score >= 78:
        label = "critical"
    elif score >= 60:
        label = "high"
    elif score >= 44:
        label = "elevated"
    else:
        label = "moderate"
    return score, label


def geocode_text(text: str, theater: str = "global") -> Optional[Tuple[float, float, str]]:
    lower = (text or "").lower()
    if not lower:
        return None
    # Match specific cities, ports, airbases, nuclear sites before broad country centroids
    for table in (SPECIFIC_LOCATION_GAZETTEER, COUNTRY_GAZETTEER):
        for key in sorted(table.keys(), key=len, reverse=True):
            if re.search(rf"\b{re.escape(key)}\b", lower):
                lat, lng, place, _ = table[key]
                return lat, lng, place
    if theater in THEATER_BY_ID and theater != "global":
        th = THEATER_BY_ID[theater]
        return float(th["center_lat"]), float(th["center_lng"]), th["name"]
    return None


def is_conflict_relevant(text: str, feed_theater: str = "global") -> bool:
    body = (text or "").strip()
    if not body:
        return False
    if feed_theater in ("iran_me", "ukraine", "korea", "indo_pacific"):
        return bool(_CONFLICT_RELEVANT_RE.search(body))
    return bool(_CONFLICT_RELEVANT_RE.search(body))
