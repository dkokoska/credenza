import urllib.error
import urllib.parse
import urllib.request

import pytest
import requests

from app.apps.chef import db as chef_db
from app.apps.games import db as games_db
from app.apps.photos import db as photos_db
from app.apps.sidequest import db as sidequest_db
from app.apps.stocks import db as stocks_db
from app.apps.trips import db as trips_db
from app.core import database, metis_nooner, metis_store, runtime_scope


_LOOPBACK_HOSTS = {"", "localhost", "127.0.0.1", "::1", "testserver"}


def _is_allowed_url(raw_url: object) -> bool:
    url_str = str(raw_url or "").strip()
    if not url_str:
        return True
    parsed = urllib.parse.urlparse(url_str)
    if parsed.scheme in ("file", "data", ""):
        return True
    host = (parsed.hostname or "").strip().lower()
    return host in _LOOPBACK_HOSTS


@pytest.fixture(autouse=True)
def _isolate_test_environment(tmp_path, monkeypatch):
    """Isolate app SQLite DBs & Photos vault, disable lifespan daemons, and fail-fast outbound HTTP."""
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    monkeypatch.setenv("METIS_DISABLE_EMBEDDINGS", "1")

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "core_default.db")
    monkeypatch.setattr(stocks_db, "ALPHA_DB_PATH", None)
    monkeypatch.delenv("ALPHA_DB_PATH", raising=False)
    monkeypatch.setattr(metis_store, "METIS_DB_PATH", None)
    monkeypatch.delenv("METIS_DB_PATH", raising=False)
    metis_store.reset_metis_db_state()
    monkeypatch.delenv("ALPHA_STANDALONE", raising=False)
    monkeypatch.delenv("CREDENZA_APP_SCOPE", raising=False)
    runtime_scope.set_app_scope_override(None)
    stocks_db.reset_alpha_db_state()
    monkeypatch.setattr(chef_db, "CHEF_DB_PATH", tmp_path / "chef.db")
    monkeypatch.setattr(trips_db, "TRIPS_DB_PATH", tmp_path / "trips.db")
    monkeypatch.setattr(games_db, "GAMES_DB_PATH", tmp_path / "games.db")
    monkeypatch.setattr(sidequest_db, "SIDEQUEST_DB_PATH", tmp_path / "sidequest.db")
    monkeypatch.setattr(photos_db, "PHOTOS_ROOT_OVERRIDE", tmp_path / "photos_vault")
    monkeypatch.setattr(metis_nooner, "_NOONER_AUDIO_DIR", tmp_path / "metis_nooner")
    photos_db._PHOTOS_INITIALIZED_PATHS.clear()

    orig_session_request = requests.Session.request
    orig_urllib_open = urllib.request.OpenerDirector.open

    def guarded_session_request(self, method, url, *args, **kwargs):
        if not _is_allowed_url(url):
            raise requests.exceptions.ConnectionError(
                f"Blocked unmocked outbound HTTP request in tests: {url}"
            )
        return orig_session_request(self, method, url, *args, **kwargs)

    def guarded_urllib_open(self, fullurl, *args, **kwargs):
        target = getattr(fullurl, "full_url", fullurl)
        if not _is_allowed_url(target):
            raise urllib.error.URLError(
                f"Blocked unmocked outbound HTTP request in tests: {target}"
            )
        return orig_urllib_open(self, fullurl, *args, **kwargs)

    monkeypatch.setattr(requests.Session, "request", guarded_session_request)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", guarded_urllib_open)
