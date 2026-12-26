from __future__ import annotations

from dataclasses import dataclass, field
import importlib
import logging
from pathlib import Path
import sqlite3
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SuiteAppPlugin:
    """Contract for optional Credenza app plugins located under app/apps/*/plugin.py."""

    app_id: str
    app_definition: Any = None
    api_prefixes: Tuple[str, ...] = ()
    init_dbs: Tuple[Callable[[], None], ...] = ()
    get_router: Optional[Callable[[], Any]] = None
    register_agent: Optional[Callable[[], None]] = None
    job_startup_delays: Dict[str, float] = field(default_factory=dict)
    run_job: Optional[Callable[[str, sqlite3.Connection], Optional[str]]] = None
    metis_aliases: Tuple[str, ...] = ()
    metis_tool_description: str = ""
    metis_app_id_hint: str = ""
    metis_query: Optional[
        Callable[[str, str, str, Dict[str, Dict[str, Any]]], Tuple[Dict[str, Any], str]]
    ] = None
    briefing_key: str = ""
    build_briefing_section: Optional[Callable[[sqlite3.Connection, bool], Dict[str, Any]]] = None
    format_briefing_spoken: Optional[Callable[[Dict[str, Any]], Optional[str]]] = None
    format_briefing_editorial_ctx: Optional[Callable[[Dict[str, Any]], Any]] = None
    format_briefing_telegram: Optional[Callable[[Dict[str, Any]], Optional[str]]] = None
    backup_db_paths: Optional[Callable[[], List[Tuple[str, Path, bool]]]] = None
    isolate_test_state: Optional[Callable[[Path, Any], None]] = None


_PLUGINS_CACHE: Optional[List[SuiteAppPlugin]] = None


def discover_app_plugins(*, refresh: bool = False) -> List[SuiteAppPlugin]:
    """Discover and cache optional app plugins providing app/apps/<name>/plugin.py."""
    global _PLUGINS_CACHE
    if _PLUGINS_CACHE is not None and not refresh:
        return list(_PLUGINS_CACHE)

    discovered: List[SuiteAppPlugin] = []
    apps_dir = Path(__file__).resolve().parent.parent / "apps"
    if apps_dir.is_dir():
        for child in sorted(apps_dir.iterdir(), key=lambda p: p.name):
            if not child.is_dir():
                continue
            if not (child / "plugin.py").is_file():
                continue
            try:
                mod = importlib.import_module(f"..apps.{child.name}.plugin", package=__package__)
                factory = getattr(mod, "get_plugin", None)
                if callable(factory):
                    plugin = factory()
                    if isinstance(plugin, SuiteAppPlugin):
                        discovered.append(plugin)
            except Exception as exc:
                logger.warning("Failed to load suite plugin %s: %s", child.name, exc)

    _PLUGINS_CACHE = discovered
    return list(discovered)


def get_app_plugin(app_id: str) -> Optional[SuiteAppPlugin]:
    clean = (app_id or "").strip().lower()
    if not clean:
        return None
    for plugin in discover_app_plugins():
        if plugin.app_id == clean:
            return plugin
    return None
