from typing import Any, Dict, List, Optional

STREAMING_SERVICES: List[Dict[str, Any]] = [
    {
        "id": "netflix",
        "name": "Netflix",
        "short_name": "NFLX",
        "tmdb_provider_ids": [8],
        "tmdb_network_ids": [],
        "firetv_package": "com.netflix.ninja",
        "firetv_activity": ".MainActivity",
        "googletv_app_link": "https://www.netflix.com",
        "accent": "#e50914",
        "web_url": "https://www.netflix.com",
        "tvmaze_keywords": ["netflix"],
        "news_keywords": ["netflix"],
    },
    {
        "id": "disney",
        "name": "Disney+",
        "short_name": "DIS+",
        "tmdb_provider_ids": [337],
        "tmdb_network_ids": [],
        "firetv_package": "com.disney.disneyplus",
        "firetv_activity": "com.bamtechmedia.dominguez.main.MainActivity",
        "googletv_app_link": "https://www.disneyplus.com",
        "accent": "#38bdf8",
        "web_url": "https://www.disneyplus.com",
        "tvmaze_keywords": ["disney+", "disney plus", "disney"],
        "news_keywords": ["disney+", "disney plus", "marvel", "star wars", "pixar"],
    },
    {
        "id": "hulu",
        "name": "Hulu",
        "short_name": "HULU",
        "tmdb_provider_ids": [15],
        "tmdb_network_ids": [],
        "firetv_package": "com.hulu.plus",
        "firetv_activity": ".WKFactivity",
        "googletv_app_link": "https://www.hulu.com",
        "accent": "#10b981",
        "web_url": "https://www.hulu.com",
        "tvmaze_keywords": ["hulu"],
        "news_keywords": ["hulu", "fx on hulu"],
    },
    {
        "id": "paramount",
        "name": "Paramount+",
        "short_name": "PARA+",
        "tmdb_provider_ids": [531, 2303],
        "tmdb_network_ids": [],
        "firetv_package": "com.cbs.app",
        "firetv_activity": "com.cbs.ott.mda.view.SplashActivity",
        "googletv_app_link": "https://www.paramountplus.com",
        "accent": "#60a5fa",
        "web_url": "https://www.paramountplus.com",
        "tvmaze_keywords": ["paramount+", "paramount plus", "showtime", "cbs"],
        "news_keywords": ["paramount+", "paramount plus", "showtime"],
    },
    {
        "id": "peacock",
        "name": "Peacock",
        "short_name": "PCK",
        "tmdb_provider_ids": [386, 387],
        "tmdb_network_ids": [],
        "firetv_package": "com.peacocktv.peacockandroid",
        "firetv_activity": "com.peacocktv.uiview.3foot.MainActivity",
        "googletv_app_link": "https://www.peacocktv.com",
        "accent": "#facc15",
        "web_url": "https://www.peacocktv.com",
        "tvmaze_keywords": ["peacock", "nbc"],
        "news_keywords": ["peacock"],
    },
    {
        "id": "prime",
        "name": "Prime Video",
        "short_name": "PRIME",
        "tmdb_provider_ids": [9],
        "tmdb_network_ids": [],
        "firetv_package": "com.amazon.firebat",
        "firetv_activity": "com.amazon.firebat.deeplink.DeepLinkRoutingActivity",
        "googletv_app_link": "https://app.primevideo.com",
        "accent": "#0ea5e9",
        "web_url": "https://www.amazon.com/gp/video/storefront",
        "tvmaze_keywords": ["prime video", "amazon prime", "amazon", "freevee"],
        "news_keywords": ["prime video", "amazon prime", "mgm+"],
    },
    {
        "id": "max",
        "name": "HBO Max",
        "short_name": "MAX",
        "tmdb_provider_ids": [1899],
        "tmdb_network_ids": [],
        "firetv_package": "com.wbd.stream",
        "firetv_activity": "com.hbo.max.main.MainActivity",
        "googletv_app_link": "https://play.max.com",
        "accent": "#a855f7",
        "web_url": "https://www.max.com",
        "tvmaze_keywords": ["max", "hbo max", "hbo"],
        "news_keywords": ["hbo", "hbo max", "max"],
    },
    {
        "id": "appletv",
        "name": "Apple TV+",
        "short_name": "ATV+",
        "tmdb_provider_ids": [350],
        "tmdb_network_ids": [],
        "firetv_package": "com.apple.atve.amazon.appletv",
        "firetv_activity": "com.apple.atve.amazon.appletv.MainActivity",
        "googletv_app_link": "https://tv.apple.com",
        "accent": "#e2e8f0",
        "web_url": "https://tv.apple.com",
        "tvmaze_keywords": ["apple tv+", "apple tv"],
        "news_keywords": ["apple tv+", "apple tv"],
    },
    {
        "id": "espn",
        "name": "ESPN",
        "short_name": "ESPN",
        "tmdb_provider_ids": [],
        "tmdb_network_ids": [29],
        "firetv_package": "com.espn.score_center",
        "firetv_activity": "com.espn.score_center.ui.SplashActivity",
        "googletv_app_link": "https://www.espn.com/watch/",
        "accent": "#ef4444",
        "web_url": "https://www.espn.com/watch/",
        "tvmaze_keywords": ["espn", "espn+", "espn plus"],
        "news_keywords": ["espn", "espn+", "30 for 30"],
    },
    {
        "id": "foxone",
        "name": "FOX One",
        "short_name": "FOX1",
        "tmdb_provider_ids": [],
        "tmdb_network_ids": [19],
        "firetv_package": "com.fox.foxone",
        "firetv_activity": ".MainActivity",
        "googletv_app_link": "https://www.fox.com",
        "accent": "#3b82f6",
        "web_url": "https://www.fox.com",
        "tvmaze_keywords": ["fox one", "fox sports", "fs1", "fox"],
        "news_keywords": ["fox one", "fox sports", "fox"],
    },
    {
        "id": "youtube",
        "name": "YouTube",
        "short_name": "YT",
        "tmdb_provider_ids": [188, 192],
        "tmdb_network_ids": [],
        "firetv_package": "com.google.android.youtube.tv",
        "firetv_activity": "dev.cobalt.app.MainActivity",
        "googletv_app_link": "https://www.youtube.com",
        "accent": "#f43f5e",
        "web_url": "https://www.youtube.com",
        "tvmaze_keywords": ["youtube", "youtube premium"],
        "news_keywords": ["youtube", "youtube tv"],
    },
    {
        "id": "discovery",
        "name": "Discovery+",
        "short_name": "DISC+",
        "tmdb_provider_ids": [520, 584],
        "tmdb_network_ids": [64],
        "firetv_package": "com.discovery.discoveryplus.firetv",
        "firetv_activity": ".MainActivity",
        "googletv_app_link": "https://www.discoveryplus.com",
        "accent": "#2563eb",
        "web_url": "https://www.discoveryplus.com",
        "tvmaze_keywords": [
            "discovery+",
            "discovery plus",
            "discovery channel",
            "hgtv",
            "food network",
            "tlc",
            "investigation discovery",
            "animal planet",
            "magnolia network",
        ],
        "news_keywords": [
            "discovery+",
            "discovery plus",
            "discovery channel",
            "hgtv",
            "food network",
            "tlc",
        ],
    },
]

FIRETV_EXTRA_APPS: Dict[str, Dict[str, Any]] = {}

SERVICE_BY_ID: Dict[str, Dict[str, Any]] = {s["id"]: s for s in STREAMING_SERVICES}
_PROVIDER_TO_SERVICE: Dict[int, str] = {}
for _svc in STREAMING_SERVICES:
    for _pid in _svc["tmdb_provider_ids"]:
        _PROVIDER_TO_SERVICE[int(_pid)] = _svc["id"]


def match_service_by_tmdb_provider(provider_id: int) -> Optional[str]:
    return _PROVIDER_TO_SERVICE.get(int(provider_id))


def match_service_from_network(network_name: Optional[str]) -> Optional[str]:
    text = (network_name or "").strip().lower()
    if not text:
        return None
    for svc in STREAMING_SERVICES:
        for kw in svc["tvmaze_keywords"]:
            if kw == text or (len(kw) >= 4 and kw in text) or (kw == "max" and text in ("max", "hbo", "hbo max")):
                return svc["id"]
    return None


def match_services_from_text(text: Optional[str]) -> List[str]:
    blob = (text or "").lower()
    if not blob:
        return []
    matched: List[str] = []
    for svc in STREAMING_SERVICES:
        for kw in svc["news_keywords"]:
            if kw in blob:
                if svc["id"] not in matched:
                    matched.append(svc["id"])
                break
    return matched
