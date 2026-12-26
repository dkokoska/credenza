import base64
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import struct
import sys
from typing import Any, Dict
import zipfile

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from PIL.TiffImagePlugin import IFDRational
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.games import db as games_db
from app.apps.photos import db as photos_db
from app.apps.trips import db as trips_db
from app.core import agent_toolkits, database, metis_agent


class _FakeHttpResp:
    def __init__(self, status_code: int = 200, payload: Any = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _make_jpeg_bytes(
    color=(40, 120, 210),
    size=(240, 180),
    *,
    dt_str: str | None = None,
    gps_lat: float | None = None,
    gps_lon: float | None = None,
    stripe: bool = True,
) -> bytes:
    im = Image.new("RGB", size, color)
    if stripe:
        draw = ImageDraw.Draw(im)
        draw.rectangle([20, 20, size[0] - 20, size[1] // 2], fill=(245, 205, 80))
        draw.line([0, 0, size[0], size[1]], fill=(255, 255, 255), width=6)

    exif = im.getexif()
    if dt_str:
        # 36867 = DateTimeOriginal, 306 = DateTime, 271 = Make, 272 = Model
        exif[306] = dt_str
        exif[36867] = dt_str
        exif[271] = "CredenzaCam"
        exif[272] = "LensOne"

    if gps_lat is not None and gps_lon is not None:
        def _to_dms(val: float):
            aval = abs(val)
            deg = int(aval)
            rem = (aval - deg) * 60.0
            mins = int(rem)
            secs = round((rem - mins) * 60.0, 4)
            return (IFDRational(deg, 1), IFDRational(mins, 1), IFDRational(int(secs * 10000), 10000))

        # IFD 0x8825 = GPSInfo
        exif[0x8825] = {
            1: "N" if gps_lat >= 0 else "S",
            2: _to_dms(gps_lat),
            3: "E" if gps_lon >= 0 else "W",
            4: _to_dms(gps_lon),
        }

    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=92, exif=exif.tobytes())
    return buf.getvalue()


def _make_synthetic_dng_bytes(embedded_jpg: bytes) -> bytes:
    """Minimal little-endian TIFF containing a standard JPEG preview stream."""
    # Header: 'II', 42, IFD offset 8; IFD with 1 dummy entry (NewSubfileType) + 4-byte next=0 + trailing JPEG bytes
    header = struct.pack("<2sHI", b"II", 42, 8)
    ifd = struct.pack("<HHIII", 1, 254, 4, 1, 0) + struct.pack("<I", 0)
    return header + ifd + b"\x00\x00" + embedded_jpg


def _make_minimal_mp4_bytes(duration_sec: int = 8) -> bytes:
    """Minimal ISO BMFF bytes with ftyp + mvhd box (timescale=1000)."""
    ftyp = b"\x00\x00\x00\x14ftypisom\x00\x00\x02\x00isom"
    timescale = 1000
    duration = duration_sec * timescale
    mvhd_body = struct.pack(">BBBBIIII", 0, 0, 0, 0, 0, 0, timescale, duration) + (b"\x00" * 80)
    mvhd_size = 8 + len(mvhd_body)
    mvhd = struct.pack(">I4s", mvhd_size, b"mvhd") + mvhd_body
    # Pad so range slicing works cleanly across > 128 bytes
    mdat_payload = b"CREDENZA_VIDEO_PAYLOAD_" * 8
    mdat = struct.pack(">I4s", 8 + len(mdat_payload), b"mdat") + mdat_payload
    return ftyp + mvhd + mdat


@pytest.fixture
def photos_env(tmp_path, monkeypatch):
    core_db = tmp_path / "core.db"
    trips_file = tmp_path / "trips.db"
    games_file = tmp_path / "games.db"
    vault_root = tmp_path / "credpic_vault"
    vault_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(trips_db, "TRIPS_DB_PATH", trips_file)
    monkeypatch.setattr(games_db, "GAMES_DB_PATH", games_file)
    monkeypatch.setattr(photos_db, "PHOTOS_ROOT_OVERRIDE", vault_root)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    database.init_db(core_db)
    trips_db.init_trips_db(trips_file)
    games_db.init_games_db(games_file)
    games_db._GAMES_INITIALIZED_PATHS.add(str(games_file.resolve()))
    photos_db.init_photos_db(vault_root)

    with TestClient(main.app) as client:
        yield {
            "core_db": core_db,
            "trips_db": trips_file,
            "games_db": games_file,
            "vault_root": vault_root,
            "tmp_path": tmp_path,
            "client": client,
        }


def test_folder_scan_exif_geocoder_and_search(photos_env):
    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # Create in-place existing subfolders inside vault
    sub = vault / "Family" / "Chicago_2025"
    sub.mkdir(parents=True, exist_ok=True)
    jpg_path = sub / "lakefront_sunset.jpg"
    jpg_path.write_bytes(
        _make_jpeg_bytes(
            color=(30, 90, 190),
            dt_str="2025:07:14 18:45:00",
            gps_lat=41.881832,
            gps_lon=-87.623177,
        )
    )

    r_scan = client.post("/api/photos/scan")
    assert r_scan.status_code == 200
    assert r_scan.json()["added"] == 1

    r_status = client.get("/api/photos/status")
    assert r_status.status_code == 200
    st = r_status.json()
    assert st["total_items"] == 1
    assert st["photo_count"] == 1

    # Folder tree preserves in-place hierarchy
    r_folders = client.get("/api/photos/folders")
    assert r_folders.status_code == 200
    folders = {f["folder_rel"]: f["count"] for f in r_folders.json()}
    assert folders["Family/Chicago_2025"] == 1

    # Timeline bucket YYYY-MM
    r_buckets = client.get("/api/photos/timeline-buckets")
    assert r_buckets.status_code == 200
    assert any(b["year_month"] == "2025-07" and b["count"] == 1 for b in r_buckets.json())

    # Search FTS by offline reverse-geocoded city or camera model
    r_items = client.get("/api/photos/items", params={"q": "Chicago"})
    assert r_items.status_code == 200
    items = r_items.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["location_label"] == "Chicago, IL"
    assert item["year_month"] == "2025-07"
    assert len(item["palette"]) >= 1
    assert item["sharpness"] > 0

    # Thumbnails exist & load cleanly
    r_thumb = client.get(f"/api/photos/items/{item['id']}/thumb?size=sm")
    assert r_thumb.status_code == 200
    assert len(r_thumb.content) > 50


def test_upload_dedup_raw_video_range_and_trash_lifecycle(photos_env):
    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # 1. Browser upload + SHA-256 dedup
    photo_bytes = _make_jpeg_bytes(dt_str="2026:03:09 11:15:00", color=(180, 70, 50))
    r_up1 = client.post(
        "/api/photos/upload",
        files=[("files", ("spring_hike.jpg", photo_bytes, "image/jpeg"))],
    )
    assert r_up1.status_code == 200
    d1 = r_up1.json()
    assert d1["imported_count"] == 1
    assert d1["duplicate_count"] == 0
    pid = d1["items"][0]["id"]
    assert d1["items"][0]["rel_path"].startswith("2026/2026-03/")

    r_up2 = client.post(
        "/api/photos/upload",
        files=[("files", ("spring_hike_copy.jpg", photo_bytes, "image/jpeg"))],
    )
    assert r_up2.status_code == 200
    d2 = r_up2.json()
    assert d2["imported_count"] == 0
    assert d2["duplicate_count"] == 1

    # 2. RAW .dng embedded JPEG extraction & MP4 206 Range streaming
    raw_dir = vault / "RAW_Drop"
    raw_dir.mkdir(parents=True, exist_ok=True)
    dng_path = raw_dir / "studio_shot.dng"
    dng_path.write_bytes(_make_synthetic_dng_bytes(_make_jpeg_bytes(color=(120, 40, 140))))

    mp4_bytes = _make_minimal_mp4_bytes(duration_sec=12)
    mp4_path = raw_dir / "home_clip.mp4"
    mp4_path.write_bytes(mp4_bytes)

    r_scan = client.post("/api/photos/scan")
    assert r_scan.status_code == 200
    assert r_scan.json()["added"] == 2

    raw_list = client.get("/api/photos/items", params={"media_type": "raw"}).json()["items"]
    assert len(raw_list) == 1
    raw_thumb = client.get(f"/api/photos/items/{raw_list[0]['id']}/thumb?size=lg")
    assert raw_thumb.status_code == 200

    vid_list = client.get("/api/photos/items", params={"media_type": "video"}).json()["items"]
    assert len(vid_list) == 1
    assert vid_list[0]["duration_sec"] == pytest.approx(12.0, abs=0.5)

    r_range = client.get(
        f"/api/photos/items/{vid_list[0]['id']}/media",
        headers={"Range": "bytes=0-63"},
    )
    assert r_range.status_code == 206
    assert r_range.headers["content-range"].startswith(f"bytes 0-63/{len(mp4_bytes)}")
    assert r_range.content == mp4_bytes[:64]

    # 3. Soft trash -> restore -> re-trash -> empty
    r_trash = client.post("/api/photos/items/batch", json={"photo_ids": [pid], "action": "trash"})
    assert r_trash.status_code == 200
    assert (vault / ".credenza" / ".trash").exists()
    assert len(client.get("/api/photos/items", params={"trashed": True}).json()["items"]) == 1

    r_restore = client.post("/api/photos/items/batch", json={"photo_ids": [pid], "action": "restore"})
    assert r_restore.status_code == 200
    assert len(client.get("/api/photos/items", params={"trashed": True}).json()["items"]) == 0

    client.post("/api/photos/items/batch", json={"photo_ids": [pid], "action": "trash"})
    r_empty = client.post("/api/photos/trash/empty")
    assert r_empty.status_code == 200
    assert r_empty.json()["deleted"] == 1
    assert client.get(f"/api/photos/items/{pid}").status_code == 404


def test_burst_culling_and_nondestructive_recipe_export(photos_env):
    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # Two visually identical bursts (different bytes so not sha256 identical)
    b1 = _make_jpeg_bytes(color=(60, 140, 200), dt_str="2026:01:10 10:00:00")
    b2 = _make_jpeg_bytes(color=(63, 142, 201), dt_str="2026:01:10 10:00:02")

    p1 = vault / "burst_a.jpg"
    p2 = vault / "burst_b.jpg"
    p1.write_bytes(b1)
    p2.write_bytes(b2)
    orig_bytes = p1.read_bytes()

    client.post("/api/photos/scan")

    dups = client.get("/api/photos/duplicates").json()
    assert len(dups["burst_groups"]) >= 1
    grp = dups["burst_groups"][0]
    keep_id = grp["recommended_keep_id"]
    remove_ids = [it["id"] for it in grp["items"] if it["id"] != keep_id]

    r_res = client.post(
        "/api/photos/duplicates/resolve",
        json={"keep_id": keep_id, "remove_ids": remove_ids, "mode": "reject"},
    )
    assert r_res.status_code == 200
    assert client.get(f"/api/photos/items/{remove_ids[0]}").json()["flag"] == "reject"

    # Non-destructive Darkroom recipe + export to Creations/
    recipe = {
        "exposure": 0.45,
        "contrast": 1.15,
        "saturation": 1.1,
        "temperature": 12.0,
        "tint": -4.0,
        "highlights": 0.1,
        "shadows": 0.2,
        "vignette": 0.15,
        "sharpen": 0.3,
        "grayscale": False,
        "rotate_deg": 90,
        "flip_h": True,
        "crop": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
        "preset_name": "Crisp Gold",
    }
    r_rec = client.put(f"/api/photos/items/{keep_id}/recipe", json=recipe)
    assert r_rec.status_code == 200
    assert r_rec.json()["has_edits"] is True
    assert r_rec.json()["thumb_version"] >= 2

    # Original file must remain byte-for-byte identical
    kept_item = client.get(f"/api/photos/items/{keep_id}").json()
    assert (vault / kept_item["rel_path"]).read_bytes() == orig_bytes

    r_exp = client.post(
        f"/api/photos/items/{keep_id}/export",
        json={"format": "jpeg", "quality": 90, "save_to_creations": True},
    )
    assert r_exp.status_code == 200
    created = r_exp.json()["item"]
    assert created["parent_id"] == keep_id
    assert created["rel_path"].startswith("Creations/")
    assert (vault / created["rel_path"]).exists()


def test_takeout_zip_import_and_phone_drop_qr(photos_env):
    tmp: Path = photos_env["tmp_path"]
    client: TestClient = photos_env["client"]

    # Build a synthetic Google Takeout zip with sidecar .json metadata
    zip_path = tmp / "takeout_sample.zip"
    img_bytes = _make_jpeg_bytes(color=(25, 160, 95), stripe=False)
    sidecar = {
        "title": "golden_gate_view.jpg",
        "description": "Fog rolling over the Marin headlands",
        "favorited": True,
        "photoTakenTime": {"timestamp": "1721066400"},  # 2024-07-15 UTC
        "geoData": {"latitude": 37.8199, "longitude": -122.4783, "altitude": 60.0},
    }
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("Takeout/Google Photos/Summer 2024/golden_gate_view.jpg", img_bytes)
        zf.writestr(
            "Takeout/Google Photos/Summer 2024/golden_gate_view.jpg.supplemental-metadata.json",
            json.dumps(sidecar),
        )

    r_imp = client.post(
        "/api/photos/import-takeout",
        files={"file": ("takeout_sample.zip", zip_path.read_bytes(), "application/zip")},
    )
    assert r_imp.status_code == 200
    res = r_imp.json()
    assert res["imported"] == 1
    assert res["total_files"] == 1

    st_done = client.get("/api/photos/import-status").json()
    assert st_done["running"] is False
    assert st_done["phase"] == "done"
    assert st_done["imported"] == 1
    assert st_done["total_files"] == 1

    # Also test background folder import endpoint & status polling
    tdir = tmp / "takeout_folder"
    tdir.mkdir(parents=True, exist_ok=True)
    (tdir / "bg_shot.jpg").write_bytes(_make_jpeg_bytes(color=(190, 80, 120), dt_str="2025:08:02 10:00:00"))
    r_bg = client.post(
        "/api/photos/import-takeout?background=true",
        json={"source_dir": str(tdir)},
    )
    assert r_bg.status_code == 200
    assert r_bg.json().get("started") is True or r_bg.json().get("phase") in ("scanning", "importing", "done")
    import time as _t
    for _ in range(40):
        cur_st = client.get("/api/photos/import-status").json()
        if not cur_st["running"]:
            break
        _t.sleep(0.05)
    assert cur_st["phase"] == "done"
    assert cur_st["imported"] == 1

    items = client.get("/api/photos/items", params={"q": "Marin"}).json()["items"]
    assert len(items) == 1
    assert items[0]["year_month"] == "2024-07"
    assert items[0]["location_label"] == "San Francisco, CA"
    assert "Marin" in items[0]["notes"]
    assert items[0]["favorite"] is True

    # Phone Wi-Fi Drop QR + TV ambient SVG
    r_qr = client.get("/api/photos/phone-drop-info?port=8080")
    assert r_qr.status_code == 200
    qr = r_qr.json()
    assert "/#/photos/upload" in qr["upload_url"]
    assert "/#/photos/tv" in qr["tv_url"]
    assert "<svg" in qr["upload_qr_svg"]
    assert "<svg" in qr["tv_qr_svg"]


def test_local_vision_and_gemini_nano_banana_lab(photos_env, monkeypatch):
    client: TestClient = photos_env["client"]
    core_db: Path = photos_env["core_db"]

    up = client.post(
        "/api/photos/upload",
        files=[("files", ("receipt_coffee.jpg", _make_jpeg_bytes(dt_str="2026:04:01 09:00:00"), "image/jpeg"))],
    ).json()
    pid = up["items"][0]["id"]

    # Enable Local LLM in settings & mock vision endpoint
    conn = database.get_connection(core_db)
    database.save_core_settings(
        conn,
        {
            "local_llm_enabled": True,
            "local_llm_url": "http://127.0.0.1:1234",
            "gemini_api_key": "fake-gemini-key",
        },
    )
    conn.close()

    from app.apps.photos import ai_studio

    monkeypatch.setattr(ai_studio, "get_loaded_local_model", lambda _url: ("qwen2.5-vl-7b", ["vision"]))

    out_img_b64 = base64.b64encode(_make_jpeg_bytes(color=(15, 220, 175))).decode("ascii")
    captured_requests: list[dict[str, Any]] = []

    def _fake_post(url: str, json: Any = None, headers: Any = None, timeout: Any = None):
        captured_requests.append({"url": url, "json": json, "headers": headers})
        if "/v1/chat/completions" in url:
            return _FakeHttpResp(
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    '{"caption": "Espresso cup next to sourdough croissant", '
                                    '"scene": "Food", '
                                    '"tags": ["espresso", "cafe", "breakfast"], '
                                    '"ocr_text": "SAWADA COFFEE CHICAGO $6.50"}'
                                )
                            }
                        }
                    ]
                },
            )
        if "/v1beta/interactions" in url:
            return _FakeHttpResp(
                200,
                {
                    "id": "int_nano_12345",
                    "outputs": [{"type": "image", "mime_type": "image/jpeg", "data": out_img_b64}],
                },
            )
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(ai_studio.requests, "post", _fake_post)

    # 1. Local Vision & OCR (auto resolves to local first)
    r_vis = client.post("/api/photos/ai/vision", json={"photo_ids": [pid], "provider": "local"})
    assert r_vis.status_code == 200
    vis_item = r_vis.json()["items"][0]
    assert "Espresso" in vis_item["ai_caption"]
    assert "SAWADA COFFEE" in vis_item["ocr_text"]
    assert len(client.get("/api/photos/items", params={"q": "SAWADA"}).json()["items"]) == 1

    # 2. Gemini Nano Banana 2.1 AI Lab generation -> saved to Creations/
    r_gen = client.post(
        "/api/photos/ai/generate",
        json={
            "photo_id": pid,
            "prompt": "Make this look like 35mm Kodak Portra film",
            "preset": "film_35mm",
            "model": "gemini-nano-banana-2.1",
            "aspect_ratio": "16:9",
        },
    )
    assert r_gen.status_code == 200
    gen_res = r_gen.json()
    assert gen_res["interaction_id"] == "int_nano_12345"
    assert gen_res["item"]["parent_id"] == pid
    assert gen_res["item"]["rel_path"].startswith("Creations/")

    inter_reqs = [c for c in captured_requests if "/v1beta/interactions" in c["url"]]
    assert len(inter_reqs) == 1
    assert inter_reqs[0]["headers"]["Api-Revision"] == "2026-05-20"
    assert inter_reqs[0]["json"]["model"] == "gemini-nano-banana-2.1"


def test_cross_suite_integrations_wayfinder_parlor_tube_agent_and_metis(photos_env, monkeypatch):
    client: TestClient = photos_env["client"]
    core_db: Path = photos_env["core_db"]
    trips_file: Path = photos_env["trips_db"]
    vault: Path = photos_env["vault_root"]

    # Seed photo matching Chicago trip AND matching a deterministic MM-DD for On This Day
    ref_now = datetime(2026, 7, 14, 15, 0, tzinfo=timezone.utc)
    past_dt = "2024:07:14 14:20:00"
    past_iso_date = "2024-07-14"

    f_trip = vault / "Chicago_Visit" / "bean_reflection.jpg"
    f_trip.parent.mkdir(parents=True, exist_ok=True)
    f_trip.write_bytes(
        _make_jpeg_bytes(color=(90, 150, 220), dt_str=past_dt, gps_lat=41.8827, gps_lon=-87.6233)
    )
    client.post("/api/photos/scan")
    pid = client.get("/api/photos/items").json()["items"][0]["id"]
    client.patch(
        f"/api/photos/items/{pid}",
        json={"favorite": True, "user_tags": ["Millennium Park", "Architecture"], "location_label": "Chicago, IL"},
    )

    # 1. Wayfinder trip matching & scrapbook album creation
    now_iso = ref_now.isoformat()
    tconn = trips_db.get_trips_connection(trips_file)
    cur = tconn.execute(
        """
        INSERT INTO trips (name, destination_city, dest_lat, dest_lon, start_date, end_date, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("Windy City Weekend", "Chicago, IL", 41.88, -87.63, past_iso_date, past_iso_date, now_iso, now_iso),
    )
    trip_id = int(cur.lastrowid)
    tconn.commit()
    tconn.close()

    r_match = client.get(f"/api/photos/trip-matches/{trip_id}")
    assert r_match.status_code == 200
    assert r_match.json()["total_matches"] == 1

    r_album = client.post(f"/api/photos/trip-matches/{trip_id}/create-album")
    assert r_album.status_code == 200
    assert r_album.json()["matched"] == 1

    # 2. Parlor playable Trivia + Picture Crossword packs
    r_triv = client.post(
        "/api/photos/parlor-pack",
        json={"game_type": "trivia", "title": "Chicago Quiz", "photo_ids": [pid]},
    )
    assert r_triv.status_code == 200
    assert r_triv.json()["launch_hash"].startswith("#/games/trivia")

    r_xw = client.post(
        "/api/photos/parlor-pack",
        json={"game_type": "crossword", "title": "Chicago Clues", "photo_ids": [pid]},
    )
    assert r_xw.status_code == 200
    assert r_xw.json()["launch_hash"].startswith("#/games/crossword")

    # 3. Tube Fire TV cast (mocked ADB shell)
    cconn = database.get_connection(core_db)
    cur_tv = cconn.execute(
        """
        INSERT INTO watchroom_tv_devices (name, device_type, host, port, is_default, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("Living Room Fire TV", "firetv", "192.168.1.77", 5555, 1, now_iso),
    )
    tv_id = int(cur_tv.lastrowid)
    cconn.commit()
    cconn.close()

    from app.apps.photos import integrations

    adb_cmds: list[str] = []
    monkeypatch.setattr(integrations, "get_device_or_raise", lambda conn, did: {"id": did, "name": "Living Room Fire TV", "device_type": "firetv"})
    monkeypatch.setattr(integrations, "_run_adb_shell", lambda conn, did, cmds: adb_cmds.extend(cmds) or "Starting: Intent")

    r_cast = client.post("/api/photos/cast-tv", json={"device_id": tv_id, "source": "favorites", "port": 8080})
    assert r_cast.status_code == 200
    assert "#/photos/tv" in r_cast.json()["tv_url"]
    assert any("android.intent.action.VIEW" in c for c in adb_cmds)

    # 4. Darkroom Agent toolkit
    cconn = database.get_connection(core_db)
    ag_res, _ = agent_toolkits._exec_photos_tool(cconn, "search_photos_archive", {"query": "Chicago"}, {})
    assert ag_res["count"] == 1

    # 5. Metis Desk Frame Mode + Suite Query + Morning Brief On This Day
    nav_res, _ = metis_agent.execute_metis_tool(
        cconn,
        "navigate_credenza_ui",
        {"target_screen": "photos_studio", "desk_mode": "frame", "frame_source": "favorites"},
        {},
    )
    assert nav_res["commands"][0]["hash"] == "#/photos/studio"
    assert nav_res["commands"][1]["mode"] == "frame"
    assert nav_res["commands"][1]["frame_source"] == "favorites"

    sq_res, _ = metis_agent.execute_metis_tool(
        cconn,
        "query_suite_app",
        {"app_id": "photos", "query": "Chicago"},
        {},
    )
    assert sq_res["count"] == 1
    assert len(sq_res["items"]) == 1

    brief = metis_agent.compose_executive_briefing(cconn, brief_type="morning", now_utc=ref_now)
    assert "On This Day" in brief["body"]
    cconn.close()


def test_update_vault_prunes_deleted_files_and_orphan_thumbs(photos_env):
    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    sub = vault / "Keep_And_Delete"
    sub.mkdir(parents=True, exist_ok=True)
    keep_path = sub / "keep_sunset.jpg"
    del_path = sub / "delete_me_later.jpg"
    keep_path.write_bytes(_make_jpeg_bytes(color=(30, 90, 190), dt_str="2025:07:14 18:45:00"))
    del_path.write_bytes(_make_jpeg_bytes(color=(210, 60, 80), dt_str="2025:07:15 09:30:00"))

    r_init = client.post("/api/photos/scan")
    assert r_init.status_code == 200
    assert r_init.json()["total"] == 2

    items = client.get("/api/photos/items").json()["items"]
    by_name = {it["filename"]: it for it in items}
    del_id = by_name["delete_me_later.jpg"]["id"]
    keep_id = by_name["keep_sunset.jpg"]["id"]

    thumbs_dir = vault / ".credenza" / "thumbs"
    assert (thumbs_dir / "sm" / f"{del_id}.webp").exists()
    assert (thumbs_dir / "lg" / f"{del_id}.webp").exists()

    # Create an album referencing the soon-to-be-deleted photo as cover
    r_alb = client.post(
        "/api/photos/albums",
        json={"name": "Prune Check Album", "description": "test", "photo_ids": [del_id]},
    )
    assert r_alb.status_code == 200
    alb_id = r_alb.json()["id"]
    client.patch(f"/api/photos/albums/{alb_id}", json={"cover_photo_id": del_id})

    # Delete the file directly on disk and leave an orphan thumbnail file
    del_path.unlink()
    orphan_wp = thumbs_dir / "sm" / "999999.webp"
    orphan_wp.write_bytes(b"stale")

    # Even before rescanning, /thumb immediately returns 404 when the source file is missing
    assert client.get(f"/api/photos/items/{del_id}/thumb?size=sm").status_code == 404

    # /update-vault reconciles DB, FTS, albums, and cached thumbnails
    r_upd = client.post("/api/photos/update-vault")
    assert r_upd.status_code == 200
    upd = r_upd.json()
    assert upd["removed"] == 1
    assert upd["unchanged"] >= 1
    assert upd["orphan_thumbs_removed"] >= 1
    assert upd["total"] == 1

    assert not (thumbs_dir / "sm" / f"{del_id}.webp").exists()
    assert not (thumbs_dir / "lg" / f"{del_id}.webp").exists()
    assert not orphan_wp.exists()
    assert (thumbs_dir / "sm" / f"{keep_id}.webp").exists()

    assert client.get("/api/photos/items", params={"q": "delete_me_later"}).json()["items"] == []
    albums = client.get("/api/photos/albums").json()
    prune_alb = next(a for a in albums if a["id"] == alb_id)
    assert prune_alb["item_count"] == 0
    assert prune_alb["cover_photo_id"] is None


def test_sorting_facets_parallel_move_tracking_and_date_repair(photos_env):
    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # Seed 4 varied photos with different dates, filenames, sizes, sharpness & camera/location
    f_alpha = vault / "Trip_A" / "alpha_wide.jpg"
    f_alpha.parent.mkdir(parents=True, exist_ok=True)
    f_alpha.write_bytes(
        _make_jpeg_bytes(
            color=(40, 80, 120),
            size=(320, 240),
            dt_str="2024:05:10 10:00:00",
            gps_lat=41.88,
            gps_lon=-87.63,
        )
    )
    f_beta = vault / "Trip_B" / "IMG_20220704_153000.jpg"
    f_beta.parent.mkdir(parents=True, exist_ok=True)
    # No EXIF header so infer_from_path can fix it later
    im_plain = Image.new("RGB", (480, 360), (220, 140, 60))
    buf_plain = io.BytesIO()
    im_plain.save(buf_plain, format="JPEG", quality=95)
    f_beta.write_bytes(buf_plain.getvalue())

    f_gamma = vault / "Trip_A" / "zeta_small.jpg"
    f_gamma.write_bytes(_make_jpeg_bytes(color=(15, 190, 90), size=(160, 120), dt_str="2025:11:01 12:00:00", stripe=False))

    f_delta = vault / "Trip_C" / "delta_bright.jpg"
    f_delta.parent.mkdir(parents=True, exist_ok=True)
    f_delta.write_bytes(_make_jpeg_bytes(color=(200, 50, 90), size=(640, 480), dt_str="2026:02:02 09:00:00"))

    r_scan = client.post("/api/photos/scan")
    assert r_scan.status_code == 200
    assert r_scan.json()["added"] == 4

    all_items = client.get("/api/photos/items", params={"limit": 50}).json()["items"]
    by_name = {it["filename"]: it for it in all_items}
    alpha_id = by_name["alpha_wide.jpg"]["id"]
    beta_id = by_name["IMG_20220704_153000.jpg"]["id"]
    gamma_id = by_name["zeta_small.jpg"]["id"]
    delta_id = by_name["delta_bright.jpg"]["id"]

    client.patch(f"/api/photos/items/{alpha_id}", json={"rating": 5, "favorite": True, "flag": "pick"})
    client.patch(f"/api/photos/items/{gamma_id}", json={"flag": "reject"})
    client.put(
        f"/api/photos/items/{alpha_id}/recipe",
        json={"preset": "kodak_gold", "exposure": 0.25},
    )
    alb = client.post(
        "/api/photos/albums",
        json={"name": "Move Preserve Album", "photo_ids": [alpha_id]},
    ).json()

    # 1. Multi-axis sorting & hide_rejects & deterministic seeded random pagination
    r_fn = client.get("/api/photos/items", params={"sort_by": "filename", "sort_dir": "asc"}).json()["items"]
    assert [it["filename"] for it in r_fn] == sorted([it["filename"] for it in r_fn], key=str.lower)

    r_sharp = client.get("/api/photos/items", params={"sort_by": "sharpness", "sort_dir": "desc"}).json()["items"]
    assert r_sharp[0]["sharpness"] >= r_sharp[-1]["sharpness"]

    r_size = client.get("/api/photos/items", params={"sort_by": "file_size", "sort_dir": "desc"}).json()["items"]
    assert r_size[0]["file_size"] >= r_size[-1]["file_size"]

    r_rate = client.get("/api/photos/items", params={"sort_by": "rating", "sort_dir": "desc"}).json()["items"]
    assert r_rate[0]["id"] == alpha_id

    r_no_rej = client.get("/api/photos/items", params={"hide_rejects": True}).json()["items"]
    assert all(it["id"] != gamma_id for it in r_no_rej)

    rnd_p1 = [it["id"] for it in client.get("/api/photos/items", params={"sort_by": "random", "random_seed": 42, "limit": 2, "offset": 0}).json()["items"]]
    rnd_p2 = [it["id"] for it in client.get("/api/photos/items", params={"sort_by": "random", "random_seed": 42, "limit": 2, "offset": 2}).json()["items"]]
    assert len(set(rnd_p1) | set(rnd_p2)) == 4

    # 2. Facets & EXIF filters
    fct = client.get("/api/photos/facets").json()
    assert fct["flags"]["pick"] >= 1
    assert fct["flags"]["reject"] >= 1
    assert fct["no_exif_camera_count"] >= 1
    no_cam = client.get("/api/photos/items", params={"no_camera_exif": True}).json()["items"]
    assert any(it["id"] == beta_id for it in no_cam)
    chi = client.get("/api/photos/items", params={"location_label": "Chicago, IL"}).json()["items"]
    assert len(chi) == 1 and chi[0]["id"] == alpha_id

    # 3. Parallel multi-core scan + SHA-256 move tracking preserving ratings/edits/albums + scan/status
    moved_dest = vault / "Curated_Best" / "alpha_wide_renamed.jpg"
    moved_dest.parent.mkdir(parents=True, exist_ok=True)
    moved_dest.write_bytes(f_alpha.read_bytes())
    f_alpha.unlink()

    extra_dir = vault / "Bulk_New"
    extra_dir.mkdir(parents=True, exist_ok=True)
    for idx in range(4):
        (extra_dir / f"parallel_{idx}.jpg").write_bytes(
            _make_jpeg_bytes(color=(10 + idx * 30, 100, 200 - idx * 20), dt_str=f"2026:05:0{idx + 1} 12:00:00")
        )

    r_move_scan = client.post("/api/photos/update-vault")
    assert r_move_scan.status_code == 200
    mv_data = r_move_scan.json()
    assert mv_data["moved"] == 1
    assert mv_data["added"] == 4
    assert mv_data["removed"] == 0

    st_prog = client.get("/api/photos/scan/status").json()
    assert st_prog["running"] is False
    assert st_prog["phase"] == "done"
    assert st_prog["moved"] == 1

    moved_item = client.get(f"/api/photos/items/{alpha_id}").json()
    assert moved_item["rel_path"] == "Curated_Best/alpha_wide_renamed.jpg"
    assert moved_item["rating"] == 5
    assert moved_item["favorite"] is True
    assert moved_item["has_edits"] is True
    alb_items = client.get("/api/photos/items", params={"album_id": alb["id"]}).json()["items"]
    assert any(it["id"] == alpha_id for it in alb_items)

    # 4. Bulk Date/EXIF Repair + single-item PATCH captured_at
    r_inf = client.post(
        "/api/photos/items/repair-dates",
        json={"photo_ids": [beta_id], "mode": "infer_from_path", "location_label": "Lake Tahoe"},
    )
    assert r_inf.status_code == 200
    assert r_inf.json()["updated"] == 1
    beta_after = client.get(f"/api/photos/items/{beta_id}").json()
    assert beta_after["captured_date"] == "2022-07-04"
    assert beta_after["location_label"] == "Lake Tahoe"

    r_shift = client.post(
        "/api/photos/items/repair-dates",
        json={"photo_ids": [beta_id], "mode": "shift_hours", "shift_hours": 12.0},
    )
    assert r_shift.status_code == 200
    assert client.get(f"/api/photos/items/{beta_id}").json()["captured_date"] == "2022-07-05"

    r_set = client.post(
        "/api/photos/items/repair-dates",
        json={"photo_ids": [delta_id], "mode": "set_date", "captured_at": "2020-01-15T08:00:00"},
    )
    assert r_set.status_code == 200
    assert client.get(f"/api/photos/items/{delta_id}").json()["captured_date"] == "2020-01-15"

    r_patch_dt = client.patch(f"/api/photos/items/{delta_id}", json={"captured_at": "2021-06-20"})
    assert r_patch_dt.status_code == 200
    assert r_patch_dt.json()["captured_date"] == "2021-06-20"


def test_gemma4_multiframe_video_vision_and_burst_ai_picker(photos_env, monkeypatch):
    vault: Path = photos_env["vault_root"]
    core_db: Path = photos_env["core_db"]
    client: TestClient = photos_env["client"]

    conn = database.get_connection(core_db)
    database.save_core_settings(
        conn,
        {
            "local_llm_enabled": True,
            "local_llm_url": "http://127.0.0.1:8081",
            "local_llm_model": "gemma-4-E4B-it",
        },
    )
    conn.close()

    # Create 2 visually similar burst JPEGs and 1 synthetic .mp4 entry
    b1 = _make_jpeg_bytes(color=(80, 120, 210), dt_str="2026:07:01 11:00:00")
    b2 = _make_jpeg_bytes(color=(82, 121, 208), dt_str="2026:07:01 11:00:01")
    (vault / "portrait_blink.jpg").write_bytes(b1)
    (vault / "portrait_smile.jpg").write_bytes(b2)
    (vault / "beach_clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")

    client.post("/api/photos/scan")
    items = client.get("/api/photos/items").json()["items"]
    by_name = {it["filename"]: it for it in items}
    id_blink = by_name["portrait_blink.jpg"]["id"]
    id_smile = by_name["portrait_smile.jpg"]["id"]
    id_vid = by_name["beach_clip.mp4"]["id"]

    from app.apps.photos import ai_studio

    monkeypatch.setattr(ai_studio, "get_loaded_local_model", lambda _url: ("gemma-4-E4B-it", ["text", "image", "audio"]))
    monkeypatch.setattr(
        ai_studio,
        "extract_video_sample_frames",
        lambda *_args, **_kwargs: [_make_jpeg_bytes(color=(10, 80, 140)), _make_jpeg_bytes(color=(20, 120, 180)), _make_jpeg_bytes(color=(30, 150, 220))],
    )

    seen_calls: list[dict[str, Any]] = []

    def _fake_post(url: str, json: Any = None, timeout: Any = None):
        seen_calls.append(json)
        blocks = json["messages"][0]["content"]
        img_count = sum(1 for b in blocks if isinstance(b, dict) and b.get("type") == "image_url")
        prompt_text = str(blocks[0].get("text") or "")
        if "burst sequence" in prompt_text:
            return _FakeHttpResp(
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    f"<|thought|>Candidate {id_smile} has eyes open<|thought|>"
                                    f'{{"winner_id": {id_smile}, "reason": "Subject eyes are open with natural smile and crisp focus.", '
                                    f'"notes": {{"{id_smile}": "Eyes open, sharp smile", "{id_blink}": "Mid-blink"}}}}'
                                )
                            }
                        }
                    ]
                },
            )
        # Video multi-frame response
        assert img_count == 3
        return _FakeHttpResp(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "content": (
                                '{"caption": "Golden retriever running through surf at sunset", '
                                '"scene": "Pets", "tags": ["dog", "beach", "ocean"], "ocr_text": "MARIN BEACH"}'
                            )
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(ai_studio.requests, "post", _fake_post)

    # 1. Multi-frame video tagging via Gemma 4 "image" modality
    r_vid = client.post("/api/photos/ai/vision", json={"photo_ids": [id_vid], "provider": "local"})
    assert r_vid.status_code == 200
    vid_item = r_vid.json()["items"][0]
    assert "Golden retriever" in vid_item["ai_caption"]
    assert "MARIN BEACH" in vid_item["ocr_text"]
    assert len(client.get("/api/photos/items", params={"q": "retriever"}).json()["items"]) == 1

    # 2. Local Vision Burst Winner Picker endpoint
    r_pick = client.post("/api/photos/duplicates/ai-pick", json={"photo_ids": [id_blink, id_smile]})
    assert r_pick.status_code == 200
    pick = r_pick.json()
    assert pick["winner_id"] == id_smile
    assert "eyes are open" in pick["reason"]
    assert pick["model"] == "local:gemma-4-E4B-it"
    assert pick["notes"][str(id_blink)] == "Mid-blink"


def test_photos_vision_skips_placeholder_videos_clears_bogus_tags_and_uses_batch_size(photos_env, monkeypatch):
    from app.apps.photos import ai_studio, db as photos_db
    from app.core import database, scheduler

    core_db = photos_env["core_db"]
    root = photos_env["vault_root"]
    client = photos_env["client"]
    for idx, dt in enumerate(
        (
            "2026:07:01 10:00:00",
            "2026:07:02 10:00:00",
            "2026:07:03 10:00:00",
        ),
        start=1,
    ):
        (root / f"real_photo_{idx}.jpg").write_bytes(
            _make_jpeg_bytes(color=(30 * idx, 90, 180), dt_str=dt)
        )
    (root / "no_ffmpeg_clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")

    client.post("/api/photos/scan")
    items = client.get("/api/photos/items").json()["items"]
    by_name = {it["filename"]: it for it in items}
    id_p1 = by_name["real_photo_1.jpg"]["id"]
    id_p2 = by_name["real_photo_2.jpg"]["id"]
    id_p3 = by_name["real_photo_3.jpg"]["id"]
    id_vid = by_name["no_ffmpeg_clip.mp4"]["id"]

    called_ids: list[int] = []
    monkeypatch.setattr(ai_studio, "has_ffmpeg_video_support", lambda: False)
    monkeypatch.setattr(ai_studio, "extract_video_sample_frames", lambda *_a, **_kw: [])

    def _fake_local_vision(_conn, _imgs, **_kw):
        return {
            "caption": "Sunny mountain hike overlooking a pine valley.",
            "scene": "Landscape",
            "tags": ["mountain", "hike"],
            "ocr_text": "",
        }, "local:gemma4:e4b"

    monkeypatch.setattr(ai_studio, "_call_local_vision_json", _fake_local_vision)

    core_conn = database.get_connection(core_db)
    pconn = photos_db.get_photos_connection(root)
    try:
        # 1. Explicit call against video with no extracted frames skips cleanly without LLM invocation
        orig_analyze = ai_studio.analyze_photos_vision
        res_vid = orig_analyze(core_conn, pconn, root, [id_vid], provider="local")
        assert res_vid["analyzed"] == 0
        assert res_vid["skipped_videos"] == 1
        assert "install ffmpeg" in res_vid["errors"][0]

        vid_row = pconn.execute("SELECT ai_analyzed_at, ai_caption FROM photos WHERE id = ?", (id_vid,)).fetchone()
        assert not vid_row["ai_analyzed_at"]
        assert (vid_row["ai_caption"] or "") == ""

        # 2. Scheduler job respects photos_vision_batch_size=2 and excludes placeholder videos
        database.save_core_settings(
            core_conn,
            {"local_llm_enabled": True, "photos_vision_batch_size": 2},
        )
        job_res = scheduler.execute_job_sync("photos_local_vision", manual=True, conn_override=core_conn)
        assert job_res["status"] == "ok", job_res
        assert job_res["telemetry"]["last_summary"] == "Tagged 2/2 photos locally"

        analyzed_rows = pconn.execute(
            "SELECT id, media_type FROM photos WHERE ai_analyzed_at IS NOT NULL AND ai_analyzed_at != '' ORDER BY id"
        ).fetchall()
        analyzed_ids = {int(r["id"]) for r in analyzed_rows}
        assert analyzed_ids == {id_p2, id_p3}
        assert id_vid not in analyzed_ids

        # Remaining real photo is tagged on next sweep, leaving only the video -> graceful skip summary
        msg_next = ai_studio.run_background_local_vision_sweep(core_conn, limit=5)
        assert msg_next == "Tagged 1/1 photos locally"
        assert ai_studio.run_background_local_vision_sweep(core_conn, limit=5) == (
            "All photos already analyzed (videos skipped — install ffmpeg for video frames)"
        )

        # 3. Cleanup helper clears bogus VIDEO REEL captions + FTS while keeping genuine video captions
        (root / "genuine_clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x01mp42isom")
        client.post("/api/photos/scan")
        gen_row = pconn.execute("SELECT id FROM photos WHERE filename = 'genuine_clip.mp4'").fetchone()
        assert gen_row is not None
        id_gen = int(gen_row["id"])

        now_iso = "2026-12-11T12:00:00+00:00"
        pconn.execute(
            """
            UPDATE photos
            SET ai_caption = 'A dark screen displaying video file metadata and a Video Reel label.',
                ai_tags_json = '["video", "reel"]',
                ocr_text = 'VIDEO REEL\nno_ffmpeg_clip.mp4',
                ai_scene = 'Document',
                ai_model = 'local:gemma4:e4b',
                ai_analyzed_at = ?
            WHERE id = ?
            """,
            (now_iso, id_vid),
        )
        pconn.execute(
            """
            UPDATE photos
            SET ai_caption = 'Golden retriever running through surf at sunset.',
                ai_tags_json = '["dog", "beach"]',
                ocr_text = 'MARIN BEACH',
                ai_scene = 'Pets',
                ai_model = 'local:gemma4:e4b',
                ai_analyzed_at = ?
            WHERE id = ?
            """,
            (now_iso, id_gen),
        )
        photos_db.sync_photo_fts(pconn, id_vid)
        photos_db.sync_photo_fts(pconn, id_gen)
        pconn.commit()

        assert len(client.get("/api/photos/items", params={"q": "Video Reel"}).json()["items"]) == 1

        cleared = ai_studio.clear_placeholder_video_vision_tags(pconn)
        assert cleared["cleared_count"] == 1
        assert cleared["cleared_ids"] == [id_vid]

        bogus_after = pconn.execute("SELECT ai_caption, ocr_text, ai_scene, ai_analyzed_at FROM photos WHERE id = ?", (id_vid,)).fetchone()
        assert bogus_after["ai_caption"] == ""
        assert bogus_after["ocr_text"] == ""
        assert bogus_after["ai_scene"] == ""
        assert bogus_after["ai_analyzed_at"] == ""

        gen_after = pconn.execute("SELECT ai_caption, ai_analyzed_at FROM photos WHERE id = ?", (id_gen,)).fetchone()
        assert "Golden retriever" in gen_after["ai_caption"]
        assert gen_after["ai_analyzed_at"] == now_iso

        assert len(client.get("/api/photos/items", params={"q": "Video Reel"}).json()["items"]) == 0
        assert len(client.get("/api/photos/items", params={"q": "retriever"}).json()["items"]) == 1
    finally:
        pconn.close()
        core_conn.close()


def test_timeline_anchor_year_month_bidirectional_window(photos_env):
    client: TestClient = photos_env["client"]
    uploads = [
        ("m_apr_1.jpg", "2026:04:10 12:00:00"),
        ("m_mar_2.jpg", "2026:03:20 12:00:00"),
        ("m_mar_1.jpg", "2026:03:05 12:00:00"),
        ("m_feb_1.jpg", "2026:02:15 12:00:00"),
        ("m_jan_1.jpg", "2026:01:08 12:00:00"),
    ]
    r_up = client.post(
        "/api/photos/upload",
        files=[
            ("files", (name, _make_jpeg_bytes(color=(40 + i * 25, 110, 170), dt_str=dt), "image/jpeg"))
            for i, (name, dt) in enumerate(uploads)
        ],
    )
    assert r_up.status_code == 200

    # Jump to March (DESC): offset=1 (April precedes March), total stays 5 across all dates
    r_jump = client.get("/api/photos/items", params={"anchor_year_month": "2026-03", "limit": 2})
    assert r_jump.status_code == 200
    d_jump = r_jump.json()
    assert d_jump["total"] == 5
    assert d_jump["offset"] == 1
    assert d_jump["has_more"] is True
    assert [it["filename"] for it in d_jump["items"]] == ["m_mar_2.jpg", "m_mar_1.jpg"]

    # Scroll down into older months (February, January)
    r_next = client.get("/api/photos/items", params={"offset": 3, "limit": 2})
    assert [it["filename"] for it in r_next.json()["items"]] == ["m_feb_1.jpg", "m_jan_1.jpg"]
    assert r_next.json()["has_more"] is False

    # Scroll up into newer months (April)
    r_prev = client.get("/api/photos/items", params={"offset": 0, "limit": 1})
    assert [it["filename"] for it in r_prev.json()["items"]] == ["m_apr_1.jpg"]

    # Also verify ASC order anchor offset (Jan -> Feb -> Mar -> Apr)
    r_asc = client.get(
        "/api/photos/items",
        params={"anchor_year_month": "2026-03", "sort_dir": "asc", "limit": 2},
    )
    assert r_asc.status_code == 200
    d_asc = r_asc.json()
    assert d_asc["offset"] == 2
    assert [it["filename"] for it in d_asc["items"]] == ["m_mar_1.jpg", "m_mar_2.jpg"]


def test_tv_render_discovery_and_unified_casting_sessions(photos_env, monkeypatch):
    client: TestClient = photos_env["client"]

    # Upload 2 sample photos
    r_up = client.post(
        "/api/photos/upload",
        files=[
            ("files", ("cast_1.jpg", _make_jpeg_bytes(color=(35, 140, 210), dt_str="2026:05:10 10:00:00"), "image/jpeg")),
            ("files", ("cast_2.jpg", _make_jpeg_bytes(color=(210, 120, 45), dt_str="2026:05:11 11:00:00"), "image/jpeg")),
        ],
    )
    assert r_up.status_code == 200
    ids = [it["id"] for it in r_up.json()["items"]]

    # 1. Verify 4K TV JPEG render endpoint works & returns valid JPEG
    r_jpg = client.get(f"/api/photos/items/{ids[0]}/tv-image.jpg")
    assert r_jpg.status_code == 200
    assert r_jpg.headers["content-type"].startswith("image/jpeg")
    assert r_jpg.content[:2] == b"\xff\xd8"

    # 2. Save Apple TV, Google TV Streamer & Fire TV devices
    r_atv = client.post(
        "/api/photos/tv/devices",
        json={"name": "Living Room Apple TV", "host": "192.168.1.60", "device_type": "appletv"},
    )
    assert r_atv.status_code == 200
    assert r_atv.json()["port"] == 7000
    atv_id = r_atv.json()["id"]

    r_gtv = client.post(
        "/api/photos/tv/devices",
        json={"name": "Den Google TV Streamer", "host": "192.168.1.61", "device_type": "googletv"},
    )
    assert r_gtv.status_code == 200
    assert r_gtv.json()["port"] == 6466
    gtv_id = r_gtv.json()["id"]

    r_ftv = client.post(
        "/api/photos/tv/devices",
        json={"name": "Bedroom Fire TV", "host": "192.168.1.62", "device_type": "firetv"},
    )
    assert r_ftv.status_code == 200
    assert r_ftv.json()["port"] == 5555
    ftv_id = r_ftv.json()["id"]

    # 3. LAN Discovery reports saved status accurately
    from app.apps.photos import tv_cast

    monkeypatch.setattr(
        tv_cast,
        "_discover_chromecasts_sync",
        lambda _timeout=3.5: [
            {"name": "Den Google TV Streamer", "host": "192.168.1.61", "port": 8009, "device_type": "googletv", "model": "Google TV Streamer", "identifier": "gtv-1"}
        ],
    )

    async def _fake_airplay_scan(_timeout=3.5):
        return [
            {"name": "Playroom Apple TV", "host": "192.168.1.75", "port": 7000, "device_type": "appletv", "model": "AppleTV14,1", "identifier": "atv-new"}
        ]

    monkeypatch.setattr(tv_cast, "_discover_airplay_async", _fake_airplay_scan)
    r_disc = client.post("/api/photos/tv/discover")
    assert r_disc.status_code == 200
    disc_list = r_disc.json()["devices"]
    assert len(disc_list) == 2
    by_host = {d["host"]: d for d in disc_list}
    assert by_host["192.168.1.61"]["already_saved"] is True
    assert by_host["192.168.1.75"]["already_saved"] is False

    # 4. Mocked Google Cast push + next/prev/pause/resume/stop controls
    cast_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        tv_cast,
        "_push_chromecast_sync",
        lambda host, port, media_url, ctype, title: cast_calls.append(
            {"host": host, "media_url": media_url, "ctype": ctype, "title": title}
        ),
    )

    r_cast_gtv = client.post(
        "/api/photos/tv/cast",
        json={"device_id": gtv_id, "source": "recent", "photo_ids": ids, "interval_sec": 0},
    )
    assert r_cast_gtv.status_code == 200
    sess = r_cast_gtv.json()
    assert sess["active"] is True
    assert sess["device_type"] == "googletv"
    assert sess["total_items"] == 2
    assert sess["current_index"] == 0
    assert len(cast_calls) == 1
    assert f"/api/photos/items/{ids[0]}/tv-image.jpg" in cast_calls[0]["media_url"]

    # Step Next -> pushes slide 1
    r_next = client.post("/api/photos/tv/session/control", json={"action": "next"})
    assert r_next.status_code == 200
    assert r_next.json()["current_index"] == 1
    assert len(cast_calls) == 2
    assert f"/api/photos/items/{ids[1]}/tv-image.jpg" in cast_calls[1]["media_url"]

    # Pause & Resume
    assert client.post("/api/photos/tv/session/control", json={"action": "pause"}).json()["playing"] is False
    assert client.post("/api/photos/tv/session/control", json={"action": "resume"}).json()["playing"] is True

    # 5. Mocked Apple TV AirPlay cast
    atv_urls: list[str] = []

    async def _fake_atv_push(host: str, media_url: str):
        atv_urls.append(f"{host}|{media_url}")

    monkeypatch.setattr(tv_cast, "_push_appletv_item", _fake_atv_push)
    r_cast_atv = client.post(
        "/api/photos/tv/cast",
        json={"device_id": atv_id, "source": "recent", "photo_ids": [ids[0]], "interval_sec": 0},
    )
    assert r_cast_atv.status_code == 200
    assert r_cast_atv.json()["device_type"] == "appletv"
    assert len(atv_urls) == 1 and atv_urls[0].startswith("192.168.1.60|")

    # 6. Mocked Fire TV ADB cast uses ?view=tv&session=...
    adb_cmds: list[str] = []
    monkeypatch.setattr(
        tv_cast,
        "_run_adb_shell",
        lambda _conn, _dev_id, cmds: adb_cmds.extend(cmds) or ["Starting: Intent"],
    )
    r_cast_ftv = client.post(
        "/api/photos/tv/cast",
        json={"device_id": ftv_id, "source": "recent", "interval_sec": 10},
    )
    assert r_cast_ftv.status_code == 200
    assert "?view=tv&session=" in r_cast_ftv.json()["tv_url"]
    assert any("?view=tv&session=" in c for c in adb_cmds)

    # Stop session cleans up
    r_stop = client.post("/api/photos/tv/session/control", json={"action": "stop"})
    assert r_stop.status_code == 200
    assert r_stop.json()["active"] is False


def test_face_scan_clustering_rename_merge_and_filter(photos_env):
    import numpy as np
    from PIL import Image
    from app.apps.photos import faces

    root = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    uploads = [
        ("face_a1.jpg", "2026:06:01 10:00:00", (40, 120, 200)),
        ("face_a2.jpg", "2026:06:02 10:00:00", (50, 130, 210)),
        ("face_b1.jpg", "2026:06:03 10:00:00", (200, 90, 50)),
        ("face_c1.jpg", "2026:06:04 10:00:00", (60, 190, 80)),
    ]
    r_up = client.post(
        "/api/photos/upload",
        files=[
            ("files", (name, _make_jpeg_bytes(color=clr, dt_str=dt), "image/jpeg"))
            for name, dt, clr in uploads
        ],
    )
    assert r_up.status_code == 200
    by_name = {it["filename"]: it["id"] for it in r_up.json()["items"]}

    # Construct orthogonal deterministic 512-d unit vectors per identity
    v_a = np.zeros(512, dtype=np.float32)
    v_a[0] = 1.0
    v_a_close = np.zeros(512, dtype=np.float32)
    v_a_close[0] = 0.99
    v_a_close[1] = 0.14
    v_b = np.zeros(512, dtype=np.float32)
    v_b[100] = 1.0
    v_c = np.zeros(512, dtype=np.float32)
    v_c[200] = 1.0

    # Resolve lg thumb path -> photo_id mapping
    id_by_stem = {str(pid): pid for pid in by_name.values()}

    def _fake_detector(img_path):
        pid = id_by_stem.get(img_path.stem)
        if pid == by_name["face_a1.jpg"]:
            vec = v_a
        elif pid == by_name["face_a2.jpg"]:
            vec = v_a_close
        elif pid == by_name["face_b1.jpg"]:
            vec = v_b
        else:
            vec = v_c
        return [
            {
                "bbox": [0.2, 0.2, 0.5, 0.5],
                "confidence": 0.99,
                "embedding": vec,
                "avatar": Image.new("RGB", (64, 64), (160, 140, 120)),
            }
        ]

    scan_res = faces.scan_faces_batch(root, limit=20, detector=_fake_detector)
    assert scan_res["scanned"] == 4
    assert scan_res["faces_found"] == 4
    assert scan_res["new_people"] == 3
    assert scan_res["remaining"] == 0

    r_ppl = client.get("/api/photos/people")
    assert r_ppl.status_code == 200
    ppl_data = r_ppl.json()
    assert ppl_data["scanned_photos"] == 4
    assert ppl_data["total_faces"] == 4
    assert len(ppl_data["people"]) == 3

    # Cluster with 2 photos corresponds to face_a1 + face_a2
    cluster_a = next(p for p in ppl_data["people"] if p["photo_count"] == 2)
    others = [p for p in ppl_data["people"] if p["id"] != cluster_a["id"]]
    assert all(p["photo_count"] == 1 for p in others)

    # Avatar WebP endpoint returns valid WebP
    r_av = client.get(f"/api/photos/faces/{cluster_a['cover_face_id']}/thumb")
    assert r_av.status_code == 200
    assert r_av.headers["content-type"].startswith("image/webp")

    # Rename Cluster A -> "Alex", verify person_id filter + FTS search + per-photo faces endpoint
    r_ren = client.patch(f"/api/photos/people/{cluster_a['id']}", json={"name": "Alex"})
    assert r_ren.status_code == 200
    assert r_ren.json()["name"] == "Alex"

    r_by_pid = client.get("/api/photos/items", params={"person_id": cluster_a["id"]}).json()
    assert {it["filename"] for it in r_by_pid["items"]} == {"face_a1.jpg", "face_a2.jpg"}

    r_fts = client.get("/api/photos/items", params={"q": "Alex"}).json()
    assert {it["filename"] for it in r_fts["items"]} == {"face_a1.jpg", "face_a2.jpg"}

    r_pfaces = client.get(f"/api/photos/items/{by_name['face_a1.jpg']}/faces")
    assert r_pfaces.status_code == 200
    f_list = r_pfaces.json()["faces"]
    assert len(f_list) == 1
    assert f_list[0]["person_name"] == "Alex"

    # Merge first remaining cluster into Alex -> Alex now spans 3 photos
    merge_src = others[0]["id"]
    r_merge = client.post(
        "/api/photos/people/merge",
        json={"source_ids": [merge_src], "target_id": cluster_a["id"]},
    )
    assert r_merge.status_code == 200
    assert r_merge.json()["photo_count"] == 3

    # Hide remaining unnamed cluster
    hide_id = others[1]["id"]
    assert client.patch(f"/api/photos/people/{hide_id}", json={"hidden": True}).json()["hidden"] is True
    visible_ids = {p["id"] for p in client.get("/api/photos/people").json()["people"]}
    assert hide_id not in visible_ids
    all_ids = {p["id"] for p in client.get("/api/photos/people?include_hidden=true").json()["people"]}
    assert hide_id in all_ids


def test_explore_subjects_places_trips_and_cast_filter_mix(photos_env):
    from app.apps.photos import db as photos_db, tv_cast

    root = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # Upload 4 photos in a Yosemite trip + 1 separate recent Denver photo
    trip_files = [
        ("yosemite_1.jpg", "2025:07:10 09:00:00", (30, 140, 80)),
        ("yosemite_2.jpg", "2025:07:11 11:00:00", (40, 150, 90)),
        ("yosemite_3.jpg", "2025:07:12 15:00:00", (50, 160, 100)),
        ("yosemite_4.jpg", "2025:07:13 17:00:00", (60, 170, 110)),
        ("denver_dog.jpg", "2026:01:05 14:00:00", (180, 110, 40)),
    ]
    r_up = client.post(
        "/api/photos/upload",
        files=[
            ("files", (name, _make_jpeg_bytes(color=clr, dt_str=dt), "image/jpeg"))
            for name, dt, clr in trip_files
        ],
    )
    assert r_up.status_code == 200
    by_name = {it["filename"]: it["id"] for it in r_up.json()["items"]}

    pconn = photos_db.get_photos_connection(root)
    try:
        for fn in ("yosemite_1.jpg", "yosemite_2.jpg", "yosemite_3.jpg", "yosemite_4.jpg"):
            pconn.execute(
                """
                UPDATE photos
                SET location_label = 'Yosemite Valley, CA, US',
                    gps_lat = 37.7456, gps_lon = -119.5936,
                    ai_scene = 'Landscape',
                    ai_tags_json = '["mountains", "waterfall"]',
                    ai_analyzed_at = '2026-02-01T00:00:00+00:00',
                    favorite = CASE WHEN id = ? THEN 1 ELSE 0 END
                WHERE id = ?
                """,
                (by_name["yosemite_1.jpg"], by_name[fn]),
            )

        pconn.execute(
            """
            UPDATE photos
            SET location_label = 'Denver, CO, US',
                gps_lat = 39.7392, gps_lon = -104.9903,
                ai_scene = 'Pets',
                ai_tags_json = '["dog", "golden"]',
                user_tags_json = '["puppy"]',
                ai_analyzed_at = '2026-02-01T00:00:00+00:00',
                favorite = 1
            WHERE id = ?
            """,
            (by_name["denver_dog.jpg"],),
        )
        # Create a named person "Alex" on yosemite_1 + denver_dog
        now_iso = "2026-02-01T00:00:00+00:00"
        cur_p = pconn.execute(
            "INSERT INTO photo_people (name, hidden, created_at, updated_at) VALUES ('Alex', 0, ?, ?)",
            (now_iso, now_iso),
        )
        alex_id = int(cur_p.lastrowid)
        for pid in (by_name["yosemite_1.jpg"], by_name["denver_dog.jpg"]):
            pconn.execute(
                "INSERT INTO photo_faces (photo_id, person_id, bbox_json, confidence, created_at) VALUES (?, ?, '[0.1,0.1,0.3,0.3]', 0.99, ?)",
                (pid, alex_id, now_iso),
            )
            photos_db.sync_photo_fts(pconn, pid)
        pconn.commit()
    finally:
        pconn.close()

    # 1. Explore Subjects returns scenes + merged AI/user tags
    r_sub = client.get("/api/photos/explore/subjects")
    assert r_sub.status_code == 200
    sub = r_sub.json()
    scene_map = {s["scene"]: s for s in sub["scenes"]}
    assert scene_map["landscape"]["count"] == 4
    assert scene_map["pets"]["count"] == 1
    tag_map = {t["tag"]: t for t in sub["tags"]}
    assert tag_map["mountains"]["count"] == 4
    assert tag_map["puppy"]["count"] == 1

    # 2. Smart Topic create -> live count -> delete
    r_top = client.post(
        "/api/photos/explore/topics",
        json={"name": "Alex Pets", "query": {"person_id": alex_id, "scene": "Pets"}},
    )
    assert r_top.status_code == 200
    topic = r_top.json()
    assert topic["count"] == 1
    assert client.delete(f"/api/photos/explore/topics/{topic['id']}").status_code == 200

    # 3. Explore Places & Auto-Detected Trips
    r_plc = client.get("/api/photos/explore/places")
    assert r_plc.status_code == 200
    plc = r_plc.json()
    assert len(plc["places"]) == 2
    assert len(plc["trips"]) == 1
    trip = plc["trips"][0]
    assert trip["start_date"] == "2025-07-10"
    assert trip["end_date"] == "2025-07-13"
    assert trip["count"] == 4

    # 4. Combined Timeline filtering (person + place + scene + tag + date range)
    r_mix = client.get(
        "/api/photos/items",
        params={
            "person_id": alex_id,
            "location_label": "Yosemite Valley, CA, US",
            "scene": "Landscape",
            "tag": "waterfall",
            "date_from": "2025-07-01",
            "date_to": "2025-07-31",
        },
    )
    assert r_mix.status_code == 200
    mix_items = r_mix.json()["items"]
    assert [it["filename"] for it in mix_items] == ["yosemite_1.jpg"]

    # 5. Cast to TV Smart Mix filter resolution & endpoint
    r_cast = client.post(
        "/api/photos/tv/cast",
        json={
            "source": "filter",
            "person_id": alex_id,
            "location_label": "Denver, CO, US",
            "scene": "Pets",
            "favorites_only": True,
            "interval_sec": 0,
        },
    )
    assert r_cast.status_code == 200
    cast_sess = r_cast.json()
    assert cast_sess["total_items"] == 1
    assert cast_sess["current_item"]["filename"] == "denver_dog.jpg"
    assert client.post("/api/photos/tv/session/control", json={"action": "stop"}).status_code == 200



def test_cull_auto_trash_blurry_blank_and_restore_exemption(photos_env):
    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # Create sample files: blank black frame, blurry shot, AI blurry shot, false-positive safe captions, sharp keeper, protected favorite
    (vault / "blank_black.jpg").write_bytes(_make_jpeg_bytes(color=(0, 0, 0), stripe=False))
    (vault / "severe_blur.jpg").write_bytes(_make_jpeg_bytes(color=(70, 95, 130), stripe=True))
    (vault / "ai_blur.jpg").write_bytes(_make_jpeg_bytes(color=(80, 110, 140), stripe=True))
    (vault / "blanket_safe.jpg").write_bytes(_make_jpeg_bytes(color=(90, 120, 150), stripe=True))
    (vault / "bokeh_safe.jpg").write_bytes(_make_jpeg_bytes(color=(95, 125, 155), stripe=True))
    (vault / "sharp_keeper.jpg").write_bytes(_make_jpeg_bytes(color=(40, 140, 220), stripe=True))
    (vault / "fav_blur.jpg").write_bytes(_make_jpeg_bytes(color=(50, 70, 90), stripe=True))
    (vault / "manual_trash.jpg").write_bytes(_make_jpeg_bytes(color=(60, 160, 120), stripe=True))

    assert client.post("/api/photos/scan").status_code == 200
    items = client.get("/api/photos/items", params={"limit": 100}).json()["items"]
    by_name = {it["filename"]: it for it in items}

    # Tune synthetic sharpness & AI captions deterministically
    pconn = photos_db.get_photos_connection(vault)
    try:
        pconn.execute("UPDATE photos SET sharpness = 12.0 WHERE id = ?", (by_name["severe_blur.jpg"]["id"],))
        pconn.execute(
            "UPDATE photos SET sharpness = 90.0, ai_caption = ? WHERE id = ?",
            ("A heavily blurred out-of-focus hallway shot.", by_name["ai_blur.jpg"]["id"]),
        )
        pconn.execute(
            "UPDATE photos SET sharpness = 110.0, ai_caption = ? WHERE id = ?",
            ("A rolled blanket resting on a wooden bench.", by_name["blanket_safe.jpg"]["id"]),
        )
        pconn.execute(
            "UPDATE photos SET sharpness = 130.0, ai_caption = ? WHERE id = ?",
            ("Portrait of a dog in front of a blurry background.", by_name["bokeh_safe.jpg"]["id"]),
        )
        pconn.execute("UPDATE photos SET sharpness = 420.0 WHERE id = ?", (by_name["sharp_keeper.jpg"]["id"],))
        pconn.execute("UPDATE photos SET sharpness = 8.0, favorite = 1 WHERE id = ?", (by_name["fav_blur.jpg"]["id"],))
        pconn.commit()
    finally:
        pconn.close()

    # Manually trash one sharp item (should NOT show up in trash_reason_only=true)
    assert (
        client.post(
            "/api/photos/items/batch",
            json={"photo_ids": [by_name["manual_trash.jpg"]["id"]], "action": "trash"},
        ).status_code
        == 200
    )

    # 1. Dry-run finds exact 3 candidates without mutating active items
    r_dry = client.post("/api/photos/cull/auto-trash", json={"dry_run": True, "include_ai_blur": True})
    assert r_dry.status_code == 200
    dry = r_dry.json()
    assert dry["dry_run"] is True
    assert dry["matched_count"] == 3
    assert dry["trashed_count"] == 0
    assert dry["counts_by_reason"] == {"blank_dark": 1, "severe_blur": 1, "ai_blur": 1}

    # 2. Execute auto-trash
    r_exec = client.post("/api/photos/cull/auto-trash", json={"dry_run": False, "include_ai_blur": True})
    assert r_exec.status_code == 200
    ex = r_exec.json()
    assert ex["trashed_count"] == 3
    assert ex["counts_by_reason"] == {"blank_dark": 1, "severe_blur": 1, "ai_blur": 1}

    # 3. Verify safe & favorite keepers stay active
    active_names = {
        it["filename"]
        for it in client.get("/api/photos/items", params={"limit": 100}).json()["items"]
    }
    assert active_names == {"blanket_safe.jpg", "bokeh_safe.jpg", "sharp_keeper.jpg", "fav_blur.jpg"}

    # 4. Verify trash_reason_only=true returns only the 3 auto-flagged photos
    r_flagged = client.get(
        "/api/photos/items",
        params={"trashed": True, "trash_reason_only": True, "limit": 100},
    )
    assert r_flagged.status_code == 200
    flagged_items = r_flagged.json()["items"]
    assert {it["filename"]: it["trash_reason"] for it in flagged_items} == {
        "blank_black.jpg": "blank_dark",
        "severe_blur.jpg": "severe_blur",
        "ai_blur.jpg": "ai_blur",
    }

    # 5. Restoring an auto-trashed photo clears trash_reason & exempts from future sweeps
    sb_id = by_name["severe_blur.jpg"]["id"]
    assert (
        client.post(
            "/api/photos/items/batch",
            json={"photo_ids": [sb_id], "action": "restore"},
        ).status_code
        == 200
    )
    restored = client.get(f"/api/photos/items/{sb_id}").json()
    assert restored["trashed"] is False
    assert restored["trash_reason"] == ""
    assert restored["auto_cull_exempt"] is True

    r_dry_after = client.post("/api/photos/cull/auto-trash", json={"dry_run": True, "include_ai_blur": True})
    assert r_dry_after.status_code == 200
    assert r_dry_after.json()["matched_count"] == 0


def test_auto_trash_on_scan_toggle_only_affects_new_adds(photos_env):
    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # Pre-existing blank frame indexed while toggle is OFF remains active across scans
    (vault / "existing_blank.jpg").write_bytes(_make_jpeg_bytes(color=(0, 0, 0), stripe=False))
    assert client.post("/api/photos/scan").status_code == 200
    st0 = client.get("/api/photos/status").json()
    assert st0["auto_trash_on_scan"] is False
    assert st0["total_items"] == 1

    # Enable opt-in scan auto-trash
    r_cfg = client.put("/api/photos/settings", json={"auto_trash_on_scan": True})
    assert r_cfg.status_code == 200
    assert r_cfg.json()["auto_trash_on_scan"] is True

    # Drop one new blank frame + one new sharp frame and scan
    (vault / "new_blank.jpg").write_bytes(_make_jpeg_bytes(color=(0, 0, 0), stripe=False))
    (vault / "new_sharp.jpg").write_bytes(_make_jpeg_bytes(color=(40, 140, 220), stripe=True))
    r_scan = client.post("/api/photos/scan")
    assert r_scan.status_code == 200
    assert r_scan.json()["added"] == 2
    assert r_scan.json()["auto_trashed"] == 1

    active_names = {
        it["filename"]
        for it in client.get("/api/photos/items", params={"limit": 100}).json()["items"]
    }
    assert active_names == {"existing_blank.jpg", "new_sharp.jpg"}

    flagged = client.get(
        "/api/photos/items",
        params={"trashed": True, "trash_reason_only": True, "limit": 100},
    ).json()["items"]
    assert [it["filename"] for it in flagged] == ["new_blank.jpg"]
    assert flagged[0]["trash_reason"] == "blank_dark"

    # Disable toggle and verify it persists in status
    assert client.put("/api/photos/settings", json={"auto_trash_on_scan": False}).json()["auto_trash_on_scan"] is False


def test_face_auto_tag_undo_reassign_and_scan_clustering(photos_env):
    import numpy as np
    from app.apps.photos import faces as faces_mod

    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # Create 4 simple photos & index them
    for idx in range(1, 5):
        (vault / f"face_{idx}.jpg").write_bytes(_make_jpeg_bytes(color=(30 * idx, 100, 180)))
    assert client.post("/api/photos/scan").status_code == 200
    items = client.get("/api/photos/items", params={"limit": 50}).json()["items"]
    ids = [it["id"] for it in items]

    def _unit(seed_idx: int) -> np.ndarray:
        v = np.zeros(512, dtype=np.float32)
        v[seed_idx] = 1.0
        return v

    v_alice = _unit(10)
    v_alice_near = (0.92 * _unit(10) + 0.39 * _unit(11)).astype(np.float32)
    v_alice_near /= float(np.linalg.norm(v_alice_near))
    v_bob = _unit(50)
    v_ambig = (0.707 * _unit(10) + 0.707 * _unit(50)).astype(np.float32)
    v_ambig /= float(np.linalg.norm(v_ambig))

    now_iso = datetime.now(timezone.utc).isoformat()
    pconn = photos_db.get_photos_connection(vault)
    try:
        # Named clusters: Alice (pid 1) & Bob (pid 2)
        alice_pid = int(
            pconn.execute(
                "INSERT INTO photo_people (name, cover_face_id, hidden, created_at, updated_at) VALUES ('Alice', NULL, 0, ?, ?)",
                (now_iso, now_iso),
            ).lastrowid
        )
        bob_pid = int(
            pconn.execute(
                "INSERT INTO photo_people (name, cover_face_id, hidden, created_at, updated_at) VALUES ('Bob', NULL, 0, ?, ?)",
                (now_iso, now_iso),
            ).lastrowid
        )
        # Unnamed cluster 3 (two Alice-like faces) & cluster 4 (ambiguous)
        un1_pid = int(
            pconn.execute(
                "INSERT INTO photo_people (name, cover_face_id, hidden, created_at, updated_at) VALUES ('', NULL, 0, ?, ?)",
                (now_iso, now_iso),
            ).lastrowid
        )
        un2_pid = int(
            pconn.execute(
                "INSERT INTO photo_people (name, cover_face_id, hidden, created_at, updated_at) VALUES ('', NULL, 0, ?, ?)",
                (now_iso, now_iso),
            ).lastrowid
        )

        f_alice = int(
            pconn.execute(
                "INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[10,10,50,50]', ?, 0.99, ?)",
                (ids[0], alice_pid, v_alice.tobytes(), now_iso),
            ).lastrowid
        )
        f_bob = int(
            pconn.execute(
                "INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[10,10,50,50]', ?, 0.99, ?)",
                (ids[0], bob_pid, v_bob.tobytes(), now_iso),
            ).lastrowid
        )
        f_u1 = int(
            pconn.execute(
                "INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[10,10,50,50]', ?, 0.95, ?)",
                (ids[1], un1_pid, v_alice_near.tobytes(), now_iso),
            ).lastrowid
        )
        f_u2 = int(
            pconn.execute(
                "INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[10,10,50,50]', ?, 0.93, ?)",
                (ids[2], un1_pid, v_alice.tobytes(), now_iso),
            ).lastrowid
        )
        f_ambig = int(
            pconn.execute(
                "INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[10,10,50,50]', ?, 0.90, ?)",
                (ids[3], un2_pid, v_ambig.tobytes(), now_iso),
            ).lastrowid
        )
        pconn.execute("UPDATE photo_people SET cover_face_id = ? WHERE id = ?", (f_alice, alice_pid))
        pconn.execute("UPDATE photo_people SET cover_face_id = ? WHERE id = ?", (f_bob, bob_pid))
        pconn.execute("UPDATE photo_people SET cover_face_id = ? WHERE id = ?", (f_u1, un1_pid))
        pconn.execute("UPDATE photo_people SET cover_face_id = ? WHERE id = ?", (f_ambig, un2_pid))
        pconn.commit()
    finally:
        pconn.close()

    # 1. Dry-run preview matches Alice faces (2) and skips ambiguous face (margin = 0 < 0.04)
    dry = client.post("/api/photos/people/auto-tag", json={"threshold": 0.62, "dry_run": True})
    assert dry.status_code == 200
    assert dry.json()["dry_run"] is True
    assert dry.json()["matched_faces"] == 2
    assert dry.json()["matches_by_person"][0]["name"] == "Alice"

    # 2. Execute auto-tag + check /last + verify Alice now has 3 faces total
    run_res = client.post("/api/photos/people/auto-tag", json={"threshold": 0.62, "dry_run": False})
    assert run_res.status_code == 200
    batch_id = run_res.json()["batch_id"]
    assert batch_id is not None
    assert run_res.json()["matched_faces"] == 2

    last_res = client.get("/api/photos/people/auto-tag/last").json()
    assert last_res["last_batch"]["batch_id"] == batch_id
    assert last_res["last_batch"]["matched_faces"] == 2

    ppl_after = client.get("/api/photos/people").json()["people"]
    alice_after = next(p for p in ppl_after if p["id"] == alice_pid)
    assert alice_after["face_count"] == 3

    # 3. Undo batch restores unnamed cluster & original face count
    undo_res = client.post("/api/photos/people/auto-tag/undo", json={"batch_id": batch_id})
    assert undo_res.status_code == 200
    assert undo_res.json()["restored_faces"] == 2
    ppl_undone = client.get("/api/photos/people").json()["people"]
    assert next(p for p in ppl_undone if p["id"] == alice_pid)["face_count"] == 1
    assert any(p["name"] == "" and p["face_count"] == 2 for p in ppl_undone)

    # 4. Single-face reassign & unassign via PATCH /api/photos/faces/{face_id}
    re_res = client.patch(f"/api/photos/faces/{f_u1}", json={"person_id": alice_pid})
    assert re_res.status_code == 200
    un_res = client.patch(f"/api/photos/faces/{f_u1}", json={"unassign": True})
    assert un_res.status_code == 200
    assert un_res.json()["person_id"] != alice_pid

    # 5. New unassigned face automatically matches named person during cluster_unassigned_faces
    pconn2 = photos_db.get_photos_connection(vault)
    try:
        pconn2.execute(
            "INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, NULL, '[5,5,40,40]', ?, 0.98, ?)",
            (ids[3], v_alice.tobytes(), now_iso),
        )
        pconn2.commit()
        cl_res = faces_mod.cluster_unassigned_faces(pconn2, threshold=0.62)
        assert cl_res["assigned"] >= 1
        row_chk = pconn2.execute(
            "SELECT person_id FROM photo_faces WHERE photo_id = ? AND confidence = 0.98",
            (ids[3],),
        ).fetchone()
        assert int(row_chk["person_id"]) == alice_pid
    finally:
        pconn2.close()


def test_find_similar_photos_hybrid_visual_and_people(photos_env):
    import numpy as np

    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    (vault / "beach_1.jpg").write_bytes(_make_jpeg_bytes(color=(30, 140, 220), stripe=True, dt_str="2025:07:10 12:00:00"))
    (vault / "beach_2.jpg").write_bytes(_make_jpeg_bytes(color=(32, 142, 222), stripe=True, dt_str="2025:07:10 12:05:00"))
    (vault / "mountain_diff_color.jpg").write_bytes(_make_jpeg_bytes(color=(200, 40, 40), stripe=False, dt_str="2025:01:02 09:00:00"))
    assert client.post("/api/photos/scan").status_code == 200

    items = client.get("/api/photos/items", params={"limit": 50}).json()["items"]
    by_name = {it["filename"]: it for it in items}
    anchor_id = by_name["beach_1.jpg"]["id"]
    beach2_id = by_name["beach_2.jpg"]["id"]
    mount_id = by_name["mountain_diff_color.jpg"]["id"]

    # Attach AI scene/tags + visual embeddings + shared person
    now_iso = datetime.now(timezone.utc).isoformat()
    v1 = np.zeros(32, dtype=np.float32)
    v1[0] = 1.0
    v2 = np.zeros(32, dtype=np.float32)
    v2[0] = 0.95
    v2[1] = 0.31
    v2 /= float(np.linalg.norm(v2))
    v3 = np.zeros(32, dtype=np.float32)
    v3[15] = 1.0

    pconn = photos_db.get_photos_connection(vault)
    try:
        for pid, vec in ((anchor_id, v1), (beach2_id, v2), (mount_id, v3)):
            pconn.execute(
                "INSERT INTO photo_visual_embeddings (photo_id, model, dim, embedding_blob, updated_at) VALUES (?, 'resnet50_imagenet', 32, ?, ?)",
                (pid, vec.astype(np.float16).tobytes(), now_iso),
            )
        pconn.execute("UPDATE photos SET ai_scene = 'Beach', ai_tags_json = '[\"ocean\", \"sunset\"]' WHERE id IN (?, ?)", (anchor_id, beach2_id))
        pp_id = int(
            pconn.execute(
                "INSERT INTO photo_people (name, cover_face_id, hidden, created_at, updated_at) VALUES ('Sam', NULL, 0, ?, ?)",
                (now_iso, now_iso),
            ).lastrowid
        )
        for pid in (anchor_id, mount_id):
            pconn.execute(
                "INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[1,1,10,10]', NULL, 0.9, ?)",
                (pid, pp_id, now_iso),
            )
        pconn.commit()
    finally:
        pconn.close()

    # Hybrid mode ranks beach_2 first with strong visual + scene reasons
    r_hyb = client.get(f"/api/photos/items/{anchor_id}/similar", params={"mode": "hybrid"})
    assert r_hyb.status_code == 200
    hyb = r_hyb.json()
    assert hyb["anchor"]["id"] == anchor_id
    assert hyb["results"][0]["item"]["id"] == beach2_id
    assert hyb["results"][0]["match_pct"] >= 70
    assert any("Visual" in rs or "Scene" in rs or "Near-Duplicate" in rs for rs in hyb["results"][0]["reasons"])

    # Visual mode returns beach_2 strongly ahead of unrelated color
    r_vis = client.get(f"/api/photos/items/{anchor_id}/similar", params={"mode": "visual"})
    assert r_vis.status_code == 200
    assert r_vis.json()["results"][0]["item"]["id"] == beach2_id

    # People mode filters strictly to photos sharing Sam (mountain_diff_color)
    r_ppl = client.get(f"/api/photos/items/{anchor_id}/similar", params={"mode": "people"})
    assert r_ppl.status_code == 200
    ppl_ids = [h["item"]["id"] for h in r_ppl.json()["results"]]
    assert mount_id in ppl_ids
    assert beach2_id not in ppl_ids

    st_res = client.get("/api/photos/similarity/status")
    assert st_res.status_code == 200
    assert st_res.json()["indexed"] == 3


def _make_white_paper_receipt_bytes() -> bytes:
    im = Image.new("RGB", (240, 320), (242, 242, 240))
    draw = ImageDraw.Draw(im)
    for y in range(24, 296, 12):
        w = 180 if (y % 24 == 0) else 135
        draw.rectangle([28, y, 28 + w, y + 4], fill=(22, 22, 25))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_receipt_statement_and_paper_doc_cleaner(photos_env, monkeypatch):
    from app.apps.photos import ai_studio

    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # 1. White paper text document image (unanalyzed — caught by local visual detector)
    (vault / "paper_scan_01.jpg").write_bytes(_make_white_paper_receipt_bytes())
    # 2. Colorful scenic photo (should NEVER be flagged)
    (vault / "scenic_beach.jpg").write_bytes(_make_jpeg_bytes(color=(25, 130, 210), stripe=True))
    # 3. Receipt photo + Bank Statement photo + Favorite Receipt (protected!)
    (vault / "grocery_trip.jpg").write_bytes(_make_jpeg_bytes(color=(90, 90, 90), stripe=True))
    (vault / "chase_oct.jpg").write_bytes(_make_jpeg_bytes(color=(95, 95, 95), stripe=True))
    (vault / "fav_tax_keep.jpg").write_bytes(_make_jpeg_bytes(color=(92, 92, 92), stripe=True))

    assert client.post("/api/photos/scan").status_code == 200
    items = client.get("/api/photos/items", params={"limit": 50}).json()["items"]
    by_name = {it["filename"]: it for it in items}

    now_iso = datetime.now(timezone.utc).isoformat()
    pconn = photos_db.get_photos_connection(vault)
    try:
        pconn.execute(
            "UPDATE photos SET ai_scene = 'Document', ai_caption = 'Itemized grocery receipt with subtotal and sales tax', ai_tags_json = '[\"receipt\"]', ai_analyzed_at = ? WHERE id = ?",
            (now_iso, by_name["grocery_trip.jpg"]["id"]),
        )
        pconn.execute(
            "UPDATE photos SET ai_scene = 'Document', ai_caption = 'Monthly bank statement showing beginning balance and routing number', ocr_text = 'Checking Account Statement Ending Balance', ai_analyzed_at = ? WHERE id = ?",
            (now_iso, by_name["chase_oct.jpg"]["id"]),
        )
        pconn.execute(
            "UPDATE photos SET ai_scene = 'Document', ai_caption = 'Tax return Form W-2', favorite = 1, ai_analyzed_at = ? WHERE id = ?",
            (now_iso, by_name["fav_tax_keep.jpg"]["id"]),
        )
        pconn.execute(
            "UPDATE photos SET ai_scene = 'Landscape', ai_caption = 'Ocean coast sunset', ai_analyzed_at = ? WHERE id = ?",
            (now_iso, by_name["scenic_beach.jpg"]["id"]),
        )
        pconn.commit()
    finally:
        pconn.close()

    # Scan returns bank statement, receipt, and unanalyzed paper scan — never scenic or favorite
    scan_res = client.post(
        "/api/photos/cull/documents/scan",
        json={"include_visual_heuristic": True},
    )
    assert scan_res.status_code == 200
    data = scan_res.json()
    found_map = {c["item"]["filename"]: c for c in data["candidates"]}
    assert found_map["chase_oct.jpg"]["category"] == "financial_statement"
    assert found_map["grocery_trip.jpg"]["category"] == "receipt"
    assert found_map["paper_scan_01.jpg"]["category"] == "paper_doc_screenshot"
    assert found_map["paper_scan_01.jpg"]["needs_local_verify"] is True
    assert "scenic_beach.jpg" not in found_map
    assert "fav_tax_keep.jpg" not in found_map

    # Keep & Exempt removes paper_scan_01 from future scans
    paper_id = by_name["paper_scan_01.jpg"]["id"]
    ex_res = client.post(
        "/api/photos/items/batch",
        json={"photo_ids": [paper_id], "action": "exempt_cull"},
    )
    assert ex_res.status_code == 200
    scan_after = client.post("/api/photos/cull/documents/scan", json={}).json()
    assert "paper_scan_01.jpg" not in {c["item"]["filename"] for c in scan_after["candidates"]}

    # Move bank statement to reversible .trash with trash_reason
    stmt_id = by_name["chase_oct.jpg"]["id"]
    tr_res = client.post(
        "/api/photos/items/batch",
        json={"photo_ids": [stmt_id], "action": "trash", "trash_reason": "financial_statement"},
    )
    assert tr_res.status_code == 200
    flagged_trash = client.get("/api/photos/items", params={"trashed": True, "trash_reason_only": True}).json()["items"]
    assert any(it["id"] == stmt_id and it["trash_reason"] == "financial_statement" for it in flagged_trash)

    # Local Vision verification uses ONLY local model (never cloud Gemini)
    monkeypatch.setattr(ai_studio, "get_loaded_local_model", lambda conn: "gemma-local-vision")
    monkeypatch.setattr(
        ai_studio,
        "_call_local_vision_json",
        lambda conn, imgs, **kw: (
            {
                "category": "receipt",
                "reason": "Coffee shop itemized receipt",
                "caption": "Coffee shop receipt",
                "tags": ["receipt", "coffee"],
                "ocr_summary": "Total $6.50",
            },
            "gemma-local-vision",
        ),
    )
    ver_res = client.post(
        "/api/photos/cull/documents/verify-local",
        json={"photo_ids": [by_name["grocery_trip.jpg"]["id"]]},
    )
    assert ver_res.status_code == 200
    assert ver_res.json()["verified"] == 1
    assert ver_res.json()["results"][0]["category"] == "receipt"


def test_people_auto_merge_identical_names_and_consolidate(photos_env):
    import numpy as np

    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    for i in range(1, 5):
        (vault / f"pmerge_{i}.jpg").write_bytes(_make_jpeg_bytes(color=(30 * i, 120, 200)))
    assert client.post("/api/photos/scan").status_code == 200
    ids = [it["id"] for it in client.get("/api/photos/items", params={"limit": 20}).json()["items"]]

    v_jack = np.zeros(512, dtype=np.float32)
    v_jack[7] = 1.0
    v_other = np.zeros(512, dtype=np.float32)
    v_other[8] = 1.0

    now_iso = datetime.now(timezone.utc).isoformat()
    pconn = photos_db.get_photos_connection(vault)
    try:
        # Simulate two pre-existing "Jack" rows + one "Sam" + two unnamed clusters
        jack1 = int(pconn.execute("INSERT INTO photo_people (name, hidden, created_at, updated_at) VALUES ('Jack', 0, ?, ?)", (now_iso, now_iso)).lastrowid)
        jack2 = int(pconn.execute("INSERT INTO photo_people (name, hidden, created_at, updated_at) VALUES ('jack', 0, ?, ?)", (now_iso, now_iso)).lastrowid)
        un_jack = int(pconn.execute("INSERT INTO photo_people (name, hidden, created_at, updated_at) VALUES ('', 0, ?, ?)", (now_iso, now_iso)).lastrowid)
        un_auto = int(pconn.execute("INSERT INTO photo_people (name, hidden, created_at, updated_at) VALUES ('', 0, ?, ?)", (now_iso, now_iso)).lastrowid)

        pconn.execute("INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[1,1,10,10]', ?, 0.99, ?)", (ids[0], jack1, v_jack.tobytes(), now_iso))
        pconn.execute("INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[1,1,10,10]', ?, 0.98, ?)", (ids[1], jack2, v_jack.tobytes(), now_iso))
        pconn.execute("INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[1,1,10,10]', ?, 0.95, ?)", (ids[2], un_jack, v_other.tobytes(), now_iso))
        pconn.execute("INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[1,1,10,10]', ?, 0.94, ?)", (ids[3], un_auto, v_jack.tobytes(), now_iso))
        pconn.commit()
    finally:
        pconn.close()

    # 1. Duplicate same-name clusters don't cancel each other out during Auto-Tag dry-run
    dry = client.post("/api/photos/people/auto-tag", json={"threshold": 0.62, "dry_run": True})
    assert dry.status_code == 200
    assert dry.json()["matched_faces"] == 1

    # 2. Consolidate existing duplicate "Jack" / "jack" rows into 1
    con = client.post("/api/photos/people/consolidate-names")
    assert con.status_code == 200
    assert con.json()["merged_groups"] == 1
    assert con.json()["merged_clusters"] == 1

    ppl_mid = client.get("/api/photos/people").json()["people"]
    jacks_mid = [p for p in ppl_mid if p["name"].lower() == "jack"]
    assert len(jacks_mid) == 1
    assert jacks_mid[0]["face_count"] == 2

    # 3. Naming an unnamed cluster "Jack" auto-merges into existing Jack instead of creating a duplicate
    ren = client.patch(f"/api/photos/people/{un_jack}", json={"name": "Jack"})
    assert ren.status_code == 200
    assert ren.json()["id"] == jacks_mid[0]["id"]
    assert ren.json()["face_count"] == 3


def test_curated_memories_empty_and_seeded(photos_env):
    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # 1. Empty vault returns empty memories cleanly
    empty_res = client.get("/api/photos/memories")
    assert empty_res.status_code == 200
    assert empty_res.json() == {"memories": []}

    # 2. Seed 9 photos in 2024 with distinct colors + favorites + location + named person
    for idx in range(1, 10):
        (vault / f"mem_{idx}.jpg").write_bytes(
            _make_jpeg_bytes(
                color=(20 * idx, 80 + idx * 10, 210 - idx * 12),
                dt_str=f"2024:07:{10 + idx:02d} 14:30:00",
            )
        )
    assert client.post("/api/photos/scan").status_code == 200
    items = client.get("/api/photos/items", params={"limit": 20}).json()["items"]
    assert len(items) == 9

    for it in items[:3]:
        client.patch(
            f"/api/photos/items/{it['id']}",
            json={"favorite": True, "rating": 5, "location_label": "Madison, Wisconsin"},
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    pconn = photos_db.get_photos_connection(vault)
    try:
        import numpy as np

        vec = np.zeros(512, dtype=np.float32)
        vec[12] = 1.0
        pid_person = int(
            pconn.execute(
                "INSERT INTO photo_people (name, hidden, created_at, updated_at) VALUES ('Ella', 0, ?, ?)",
                (now_iso, now_iso),
            ).lastrowid
        )
        for it in items[:6]:
            pconn.execute(
                "INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at) VALUES (?, ?, '[0.1,0.1,0.4,0.4]', ?, 0.98, ?)",
                (it["id"], pid_person, vec.tobytes(), now_iso),
            )
        pconn.commit()
    finally:
        pconn.close()

    res = client.get("/api/photos/memories", params={"limit": 6})
    assert res.status_code == 200
    memories = res.json()["memories"]
    assert len(memories) >= 2
    kinds = {m["kind"] for m in memories}
    assert "year_best" in kinds
    assert "person" in kinds
    for mem in memories:
        assert mem["id"]
        assert mem["title"]
        assert mem["cover_photo_id"] is not None
        assert len(mem["items"]) >= 1
        assert "filename" in mem["items"][0]


def test_incremental_scan_newly_added_ids_and_scoped_face_scan(photos_env):
    import numpy as np
    from PIL import Image
    from app.apps.photos import faces, indexer

    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    # First batch of 2 new photos
    (vault / "inc_a.jpg").write_bytes(_make_jpeg_bytes(color=(30, 140, 220), dt_str="2025:05:01 09:00:00"))
    (vault / "inc_b.jpg").write_bytes(_make_jpeg_bytes(color=(210, 70, 50), dt_str="2025:05:02 09:00:00"))
    res1 = indexer.scan_photos_library(vault)
    assert res1["added"] == 2
    assert len(res1["newly_added_photo_ids"]) == 2

    # Second scan with 1 additional photo reports ONLY that new photo ID
    (vault / "inc_c.jpg").write_bytes(_make_jpeg_bytes(color=(80, 190, 90), dt_str="2025:05:03 09:00:00"))
    res2 = indexer.scan_photos_library(vault)
    assert res2["added"] == 1
    assert len(res2["newly_added_photo_ids"]) == 1
    id_c = res2["newly_added_photo_ids"][0]

    # Scoped scan_faces_batch runs detector ONLY on id_c
    seen_stems: list[str] = []
    v_unit = np.zeros(512, dtype=np.float32)
    v_unit[3] = 1.0

    def _scoped_detector(img_path: Path):
        seen_stems.append(img_path.stem)
        return [
            {
                "bbox": [0.2, 0.2, 0.5, 0.5],
                "confidence": 0.99,
                "embedding": v_unit,
                "avatar": Image.new("RGB", (64, 64), (120, 140, 160)),
            }
        ]

    f_res = faces.scan_faces_batch(
        vault,
        photo_ids=[id_c],
        limit=10,
        detector=_scoped_detector,
    )
    assert f_res["scanned"] == 1
    assert f_res["faces_found"] == 1
    assert seen_stems == [str(id_c)]

    # Verify face is attached only to id_c via API
    r_faces = client.get(f"/api/photos/items/{id_c}/faces")
    assert r_faces.status_code == 200
    face_list = r_faces.json()["faces"]
    assert len(face_list) == 1

    # Naming the person surfaces people_names on both /items/{id} and /items
    person_id = face_list[0]["person_id"]
    r_name = client.patch(f"/api/photos/people/{person_id}", json={"name": "Ella"})
    assert r_name.status_code == 200

    r_single = client.get(f"/api/photos/items/{id_c}")
    assert r_single.status_code == 200
    assert r_single.json()["people_names"] == ["Ella"]

    r_list = client.get("/api/photos/items?limit=20")
    assert r_list.status_code == 200
    item_c = next(x for x in r_list.json()["items"] if x["id"] == id_c)
    assert item_c["people_names"] == ["Ella"]


def test_list_person_faces_ordering_and_cover_update(photos_env):
    vault: Path = photos_env["vault_root"]
    client: TestClient = photos_env["client"]

    (vault / "old_cam.jpg").write_bytes(_make_jpeg_bytes(color=(120, 80, 60), dt_str="2021:04:01 10:00:00"))
    (vault / "new_cam.jpg").write_bytes(_make_jpeg_bytes(color=(60, 120, 180), dt_str="2026:05:22 14:00:00"))
    (vault / "no_cam_migrated.jpg").write_bytes(_make_jpeg_bytes(color=(90, 90, 90), dt_str="2026:12:23 20:00:00"))
    assert client.post("/api/photos/scan").status_code == 200

    items = client.get("/api/photos/items", params={"limit": 20}).json()["items"]
    by_name = {it["filename"]: it["id"] for it in items}

    pconn = photos_db.get_photos_connection(vault)
    try:
        pconn.execute("UPDATE photos SET camera_model = 'Pixel' WHERE id IN (?, ?)", (by_name["old_cam.jpg"], by_name["new_cam.jpg"]))
        pconn.execute("UPDATE photos SET camera_model = '' WHERE id = ?", (by_name["no_cam_migrated.jpg"],))
        now_iso = "2026-12-26T20:00:00+00:00"
        cur_p = pconn.execute("INSERT INTO photo_people (name, hidden, created_at, updated_at) VALUES ('Jack', 0, ?, ?)", (now_iso, now_iso))
        jack_id = int(cur_p.lastrowid)
        other_p = pconn.execute("INSERT INTO photo_people (name, hidden, created_at, updated_at) VALUES ('Other', 0, ?, ?)", (now_iso, now_iso))
        other_id = int(other_p.lastrowid)

        fid_old = int(pconn.execute("INSERT INTO photo_faces (photo_id, person_id, bbox_json, confidence, created_at) VALUES (?, ?, '[0.1,0.1,0.4,0.4]', 0.99, ?)", (by_name["old_cam.jpg"], jack_id, now_iso)).lastrowid)
        fid_new = int(pconn.execute("INSERT INTO photo_faces (photo_id, person_id, bbox_json, confidence, created_at) VALUES (?, ?, '[0.1,0.1,0.4,0.4]', 0.99, ?)", (by_name["new_cam.jpg"], jack_id, now_iso)).lastrowid)
        fid_nocam = int(pconn.execute("INSERT INTO photo_faces (photo_id, person_id, bbox_json, confidence, created_at) VALUES (?, ?, '[0.1,0.1,0.4,0.4]', 0.99, ?)", (by_name["no_cam_migrated.jpg"], jack_id, now_iso)).lastrowid)
        fid_other = int(pconn.execute("INSERT INTO photo_faces (photo_id, person_id, bbox_json, confidence, created_at) VALUES (?, ?, '[0.1,0.1,0.4,0.4]', 0.99, ?)", (by_name["old_cam.jpg"], other_id, now_iso)).lastrowid)
        pconn.execute("UPDATE photo_people SET cover_face_id = ? WHERE id = ?", (fid_old, jack_id))
        pconn.commit()
    finally:
        pconn.close()

    # Camera-dated newer photo ranks first, ahead of undated/no-camera migrated file
    res = client.get(f"/api/photos/people/{jack_id}/faces?limit=10&offset=0")
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 3
    assert [f["face_id"] for f in body["faces"]] == [fid_new, fid_old, fid_nocam]

    # Setting a valid cover face updates it
    p_ok = client.patch(f"/api/photos/people/{jack_id}", json={"cover_face_id": fid_new})
    assert p_ok.status_code == 200
    assert p_ok.json()["cover_face_id"] == fid_new

    # Setting a face belonging to a different person returns 404
    p_bad = client.patch(f"/api/photos/people/{jack_id}", json={"cover_face_id": fid_other})
    assert p_bad.status_code == 404

    # Non-existent person returns 404
    assert client.get("/api/photos/people/999999/faces").status_code == 404




