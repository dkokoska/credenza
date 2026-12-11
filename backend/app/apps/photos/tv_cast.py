from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import random
import sqlite3
import uuid
from typing import Any, Dict, List, Optional

from ...apps.watchroom.firetv import (
    BACKEND_ROOT,
    _run_adb_shell,
    get_device_or_raise,
    list_tv_devices,
    mark_device_connected,
)
from ...apps.watchroom.googletv import _run_connected_remote
from .db import row_to_photo_item
from .explore import _escape_like_json_tag
from .integrations import detect_lan_ip, make_qr_svg

APPLETV_CREDS_PATH = BACKEND_ROOT / ".watchroom_appletv_creds.json"

_ATV_PAIRING_SESSIONS: Dict[int, Dict[str, Any]] = {}
_ACTIVE_SESSION: Optional[Dict[str, Any]] = None
_SLIDESHOW_TASK: Optional[asyncio.Task] = None
_ACTIVE_CAST_CLIENT: Any = None
_ACTIVE_ATV_CLIENT: Any = None


def is_chromecast_available() -> bool:
    return importlib.util.find_spec("pychromecast") is not None


def is_airplay_available() -> bool:
    return importlib.util.find_spec("pyatv") is not None


def _load_appletv_creds() -> Dict[str, str]:
    if not APPLETV_CREDS_PATH.exists():
        return {}
    try:
        raw = json.loads(APPLETV_CREDS_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): str(v) for k, v in raw.items() if isinstance(v, str) and v}
    except Exception:
        pass
    return {}


def _save_appletv_cred(key: str, credentials: str) -> None:
    creds = _load_appletv_creds()
    creds[str(key)] = str(credentials)
    APPLETV_CREDS_PATH.write_text(json.dumps(creds, indent=2), encoding="utf-8")


def _appletv_cred_for_host(host: str) -> Optional[str]:
    creds = _load_appletv_creds()
    return creds.get(f"host:{host}") or creds.get(host)


def list_darkroom_tv_devices(core_conn: sqlite3.Connection) -> Dict[str, Any]:
    raw_devices = list_tv_devices(core_conn)
    creds = _load_appletv_creds()
    devices: List[Dict[str, Any]] = []
    for d in raw_devices:
        item = dict(d)
        if item.get("device_type") == "appletv":
            item["paired"] = bool(creds.get(f"host:{item['host']}") or creds.get(item["host"]))
        else:
            item["paired"] = None
        devices.append(item)
    return {
        "devices": devices,
        "chromecast_available": is_chromecast_available(),
        "airplay_available": is_airplay_available(),
    }


def _discover_chromecasts_sync(timeout_s: float = 3.5) -> List[Dict[str, Any]]:
    if not is_chromecast_available():
        return []
    import pychromecast

    found: List[Dict[str, Any]] = []
    browser = None
    try:
        casts, browser = pychromecast.get_chromecasts(timeout=timeout_s)
        for cc in casts:
            info = getattr(cc, "cast_info", None)
            host = getattr(info, "host", None)
            port = int(getattr(info, "port", None) or 8009)
            name = getattr(info, "friendly_name", None) or getattr(cc, "name", None) or "Google TV"
            model = getattr(info, "model_name", None) or ""
            uuid_val = str(getattr(info, "uuid", "") or "")
            if not host:
                continue
            found.append(
                {
                    "name": str(name),
                    "host": str(host),
                    "port": port,
                    "device_type": "googletv",
                    "model": str(model),
                    "identifier": uuid_val,
                }
            )
    except Exception:
        pass
    finally:
        if browser is not None:
            try:
                browser.stop_discovery()
            except Exception:
                pass
    return found


async def _discover_airplay_async(timeout_s: float = 3.5) -> List[Dict[str, Any]]:
    if not is_airplay_available():
        return []
    import pyatv

    loop = asyncio.get_running_loop()
    found: List[Dict[str, Any]] = []
    try:
        atvs = await pyatv.scan(loop, timeout=max(1, int(round(timeout_s))))
        for conf in atvs:
            host = str(getattr(conf, "address", "") or "")
            if not host:
                continue
            dev_info = getattr(conf, "device_info", None)
            model = str(getattr(dev_info, "model_str", None) or getattr(dev_info, "model", "") or "Apple TV")
            svc = conf.get_service(pyatv.const.Protocol.AirPlay)
            port = int(getattr(svc, "port", None) or 7000) if svc else 7000
            found.append(
                {
                    "name": str(getattr(conf, "name", None) or "Apple TV"),
                    "host": host,
                    "port": port,
                    "device_type": "appletv",
                    "model": model,
                    "identifier": str(getattr(conf, "identifier", "") or ""),
                }
            )
    except Exception:
        pass
    return found


async def discover_lan_tv_devices(
    core_conn: sqlite3.Connection,
    *,
    timeout_s: float = 3.5,
) -> List[Dict[str, Any]]:
    saved = list_tv_devices(core_conn)
    saved_by_host_type = {(d["host"], d["device_type"]): d for d in saved}
    saved_by_host = {d["host"]: d for d in saved}

    cast_task = asyncio.to_thread(_discover_chromecasts_sync, timeout_s)
    atv_task = _discover_airplay_async(timeout_s)
    cast_res, atv_res = await asyncio.gather(cast_task, atv_task, return_exceptions=True)

    combined: List[Dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for group in (cast_res, atv_res):
        if not isinstance(group, list):
            continue
        for item in group:
            key = (str(item["host"]), str(item["device_type"]))
            if key in seen:
                continue
            seen.add(key)
            existing = saved_by_host_type.get(key) or saved_by_host.get(str(item["host"]))
            combined.append(
                {
                    **item,
                    "already_saved": existing is not None,
                    "saved_device_id": int(existing["id"]) if existing else None,
                }
            )
    return combined


async def start_appletv_pairing(core_conn: sqlite3.Connection, device_id: int) -> Dict[str, Any]:
    if not is_airplay_available():
        raise ValueError("pyatv package is not installed on the server.")
    import pyatv

    dev = get_device_or_raise(core_conn, int(device_id))
    if dev["device_type"] != "appletv":
        raise ValueError("PIN pairing here is only for Apple TV devices.")

    loop = asyncio.get_running_loop()
    prev = _ATV_PAIRING_SESSIONS.pop(int(device_id), None)
    if prev and prev.get("pairing") is not None:
        try:
            await prev["pairing"].close()
        except Exception:
            pass

    configs = await pyatv.scan(loop, hosts=[dev["host"]], timeout=5)
    if not configs:
        raise ConnectionError(
            f"Apple TV at {dev['host']} did not respond on the local network. Check power and Wi-Fi."
        )
    conf = configs[0]
    pairing = await pyatv.pair(conf, pyatv.const.Protocol.AirPlay, loop)
    try:
        await pairing.begin()
    except Exception:
        try:
            await pairing.close()
        except Exception:
            pass
        raise

    if not pairing.device_provides_pin:
        try:
            await pairing.close()
        except Exception:
            pass
        raise ValueError("This Apple TV did not request a screen PIN.")

    _ATV_PAIRING_SESSIONS[int(device_id)] = {
        "pairing": pairing,
        "host": dev["host"],
        "identifier": str(getattr(conf, "identifier", "") or ""),
    }
    return {
        "ok": True,
        "message": f"Enter the 4-digit AirPlay PIN displayed on {dev['name']}.",
    }


async def finish_appletv_pairing(
    core_conn: sqlite3.Connection,
    device_id: int,
    pin: str,
) -> Dict[str, Any]:
    entry = _ATV_PAIRING_SESSIONS.pop(int(device_id), None)
    if not entry or not entry.get("pairing"):
        raise ValueError("No active Apple TV pairing session. Click Pair PIN first.")
    clean_pin = (pin or "").strip()
    if not clean_pin.isdigit():
        _ATV_PAIRING_SESSIONS[int(device_id)] = entry
        raise ValueError("Enter the numeric PIN shown on the Apple TV.")

    pairing = entry["pairing"]
    try:
        pairing.pin(clean_pin)
        await pairing.finish()
        svc = getattr(pairing, "service", None)
        creds = str(getattr(svc, "credentials", "") or "")
        if creds:
            _save_appletv_cred(f"host:{entry['host']}", creds)
            if entry.get("identifier"):
                _save_appletv_cred(entry["identifier"], creds)
        mark_device_connected(core_conn, int(device_id))
        return {"ok": True, "message": "Apple TV paired cleanly for AirPlay casting."}
    finally:
        try:
            await pairing.close()
        except Exception:
            pass


def resolve_cast_playlist(
    pconn: sqlite3.Connection,
    *,
    source: str = "favorites",
    photo_ids: Optional[List[int]] = None,
    person_id: Optional[int] = None,
    location_label: Optional[str] = None,
    scene: Optional[str] = None,
    tag: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    favorites_only: bool = False,
    shuffle: bool = False,
    limit: int = 250,
) -> List[Dict[str, Any]]:
    clean_ids = [int(pid) for pid in (photo_ids or []) if int(pid) > 0]
    rows: List[sqlite3.Row] = []

    has_filters = any(
        [
            person_id is not None,
            bool((location_label or "").strip()),
            bool((scene or "").strip()),
            bool((tag or "").strip()),
            bool((date_from or "").strip()),
            bool((date_to or "").strip()),
            bool(favorites_only),
        ]
    )

    if clean_ids:
        ph = ",".join("?" for _ in clean_ids)
        raw_rows = pconn.execute(
            f"SELECT * FROM photos WHERE trashed = 0 AND id IN ({ph})",
            clean_ids,
        ).fetchall()
        by_id = {int(r["id"]): r for r in raw_rows}
        rows = [by_id[pid] for pid in clean_ids if pid in by_id]
    elif has_filters or (source or "").strip() == "filter":
        src = (source or "filter").strip()
        joins: List[str] = []
        where: List[str] = ["p.trashed = 0"]
        params: List[Any] = []

        if src.startswith("album:"):
            alb_id = int(src.split(":", 1)[1])
            joins.append("JOIN photo_album_items ai ON ai.photo_id = p.id")
            where.append("ai.album_id = ?")
            params.append(alb_id)
        elif src == "on_this_day":
            where.append("p.month_day = ?")
            params.append(datetime.now(timezone.utc).strftime("%m-%d"))
        elif src == "favorites":
            where.append("p.favorite = 1")

        if favorites_only and src != "favorites":
            where.append("p.favorite = 1")

        if person_id is not None:
            joins.append("JOIN photo_faces pf_c ON pf_c.photo_id = p.id")
            where.append("pf_c.person_id = ?")
            params.append(int(person_id))

        if location_label and location_label.strip():
            where.append("p.location_label = ?")
            params.append(location_label.strip())

        if scene and scene.strip():
            where.append("LOWER(TRIM(p.ai_scene)) = LOWER(?)")
            params.append(scene.strip())

        if tag and tag.strip():
            pat = _escape_like_json_tag(tag.strip())
            where.append(
                "(LOWER(p.ai_tags_json) LIKE ? ESCAPE '\\' OR LOWER(p.user_tags_json) LIKE ? ESCAPE '\\')"
            )
            params.extend([pat, pat])

        if date_from and date_from.strip():
            where.append("p.captured_date >= ?")
            params.append(date_from.strip())

        if date_to and date_to.strip():
            where.append("p.captured_date <= ?")
            params.append(date_to.strip())

        join_sql = " ".join(joins)
        where_sql = " AND ".join(where)
        rows = pconn.execute(
            f"""
            SELECT DISTINCT p.* FROM photos p {join_sql}
            WHERE {where_sql}
            ORDER BY p.captured_at DESC, p.id DESC
            LIMIT ?
            """,
            [*params, int(limit)],
        ).fetchall()
    else:
        src = (source or "favorites").strip()
        if src.startswith("photo:"):
            pid = int(src.split(":", 1)[1])
            rows = pconn.execute(
                "SELECT * FROM photos WHERE trashed = 0 AND id = ?", (pid,)
            ).fetchall()
        elif src.startswith("album:"):
            alb_id = int(src.split(":", 1)[1])
            rows = pconn.execute(
                """
                SELECT p.* FROM photos p
                JOIN photo_album_items ai ON ai.photo_id = p.id
                WHERE p.trashed = 0 AND ai.album_id = ?
                ORDER BY ai.sort_order ASC, p.captured_at DESC
                LIMIT ?
                """,
                (alb_id, int(limit)),
            ).fetchall()
        elif src == "on_this_day":
            today_md = datetime.now(timezone.utc).strftime("%m-%d")
            rows = pconn.execute(
                "SELECT * FROM photos WHERE trashed = 0 AND month_day = ? ORDER BY captured_at DESC LIMIT ?",
                (today_md, int(limit)),
            ).fetchall()
        elif src in ("recent", "all"):
            rows = pconn.execute(
                "SELECT * FROM photos WHERE trashed = 0 ORDER BY captured_at DESC, id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        else:
            # Default: favorites (fall back to recent photos if user has zero favorites yet)
            rows = pconn.execute(
                "SELECT * FROM photos WHERE trashed = 0 AND favorite = 1 ORDER BY captured_at DESC, id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            if not rows:
                rows = pconn.execute(
                    "SELECT * FROM photos WHERE trashed = 0 ORDER BY captured_at DESC, id DESC LIMIT ?",
                    (min(80, int(limit)),),
                ).fetchall()

    items: List[Dict[str, Any]] = []
    for r in rows:
        it = row_to_photo_item(r)
        items.append(
            {
                "id": int(it["id"]),
                "filename": str(it["filename"]),
                "location_label": str(it["location_label"] or ""),
                "captured_date": str(it["captured_date"] or ""),
                "media_type": str(it["media_type"] or "photo"),
                "thumb_version": int(it["thumb_version"] or 1),
            }
        )
    if shuffle and len(items) > 1:
        random.shuffle(items)
    return items


async def _close_active_hw_clients() -> None:
    global _ACTIVE_CAST_CLIENT, _ACTIVE_ATV_CLIENT
    cc = _ACTIVE_CAST_CLIENT
    _ACTIVE_CAST_CLIENT = None
    if cc is not None:
        def _stop_cc():
            try:
                cc.media_controller.stop()
            except Exception:
                pass
            try:
                cc.disconnect(timeout=2.0)
            except Exception:
                pass

        await asyncio.to_thread(_stop_cc)

    atv = _ACTIVE_ATV_CLIENT
    _ACTIVE_ATV_CLIENT = None
    if atv is not None:
        try:
            atv.close()
        except Exception:
            pass


def _push_chromecast_sync(
    host: str,
    port: int,
    media_url: str,
    content_type: str,
    title: str,
) -> None:
    global _ACTIVE_CAST_CLIENT
    import pychromecast

    cc = _ACTIVE_CAST_CLIENT
    cur_info = getattr(cc, "cast_info", None) if cc is not None else None
    if cc is None or getattr(cur_info, "host", None) != host:
        if cc is not None:
            try:
                cc.disconnect(timeout=2.0)
            except Exception:
                pass
        cc = pychromecast.get_chromecast_from_host((host, port or 8009, None, None, None), timeout=5.0)
        cc.wait(timeout=6.0)
        _ACTIVE_CAST_CLIENT = cc

    mc = cc.media_controller
    mc.play_media(media_url, content_type, title=title)
    mc.block_until_active(timeout=6.0)


async def _push_appletv_item(host: str, media_url: str) -> None:
    global _ACTIVE_ATV_CLIENT
    if not is_airplay_available():
        raise ValueError("pyatv package is not installed on the server.")
    import pyatv

    loop = asyncio.get_running_loop()
    atv = _ACTIVE_ATV_CLIENT
    if atv is None or str(getattr(getattr(atv, "config", None), "address", "")) != host:
        if atv is not None:
            try:
                atv.close()
            except Exception:
                pass
            _ACTIVE_ATV_CLIENT = None

        configs = await pyatv.scan(loop, hosts=[host], timeout=4)
        if not configs:
            raise ConnectionError(f"Apple TV at {host} did not respond on LAN.")
        conf = configs[0]
        cred = _appletv_cred_for_host(host)
        if cred:
            try:
                conf.set_credentials(pyatv.const.Protocol.AirPlay, cred)
            except Exception:
                pass
        try:
            atv = await pyatv.connect(conf, loop)
        except pyatv.exceptions.AuthenticationError as exc:
            raise PermissionError(
                "Apple TV requires AirPlay pairing. Click Pair PIN next to your Apple TV."
            ) from exc
        _ACTIVE_ATV_CLIENT = atv

    try:
        await atv.stream.play_url(media_url)
    except pyatv.exceptions.AuthenticationError as exc:
        raise PermissionError(
            "Apple TV requires AirPlay pairing. Click Pair PIN next to your Apple TV."
        ) from exc
    except Exception:
        # Reset cached client once and retry cleanly
        try:
            atv.close()
        except Exception:
            pass
        _ACTIVE_ATV_CLIENT = None
        configs = await pyatv.scan(loop, hosts=[host], timeout=4)
        if not configs:
            raise ConnectionError(f"Apple TV at {host} is unreachable.")
        conf = configs[0]
        cred = _appletv_cred_for_host(host)
        if cred:
            try:
                conf.set_credentials(pyatv.const.Protocol.AirPlay, cred)
            except Exception:
                pass
        atv = await pyatv.connect(conf, loop)
        _ACTIVE_ATV_CLIENT = atv
        await atv.stream.play_url(media_url)


async def _push_current_slide(session: Dict[str, Any], core_conn: Optional[sqlite3.Connection] = None) -> None:
    items = session["items"]
    if not items:
        return
    idx = max(0, min(int(session["current_index"]), len(items) - 1))
    session["current_index"] = idx
    item = items[idx]
    lan_ip = session["lan_ip"]
    port = int(session["port"])
    ver = int(item.get("thumb_version") or 1)
    if item["media_type"] == "video":
        media_url = f"http://{lan_ip}:{port}/api/photos/items/{item['id']}/media"
        ctype = "video/mp4"
    else:
        media_url = f"http://{lan_ip}:{port}/api/photos/items/{item['id']}/tv-image.jpg?v={ver}"
        ctype = "image/jpeg"

    title = item["location_label"] or item["filename"]
    if item["captured_date"]:
        title = f"{title} · {item['captured_date']}"

    dev_type = session.get("device_type") or "browser"
    host = session.get("host") or ""

    try:
        if dev_type in ("googletv", "androidtv", "chromecast") and host and is_chromecast_available():
            await asyncio.to_thread(
                _push_chromecast_sync,
                host,
                int(session.get("cast_port") or 8009),
                media_url,
                ctype,
                title,
            )
            session["last_error"] = ""
        elif dev_type == "appletv" and host:
            await _push_appletv_item(host, media_url)
            session["last_error"] = ""
    except Exception as exc:
        session["last_error"] = str(exc)
        raise


def _cancel_slideshow_task() -> None:
    global _SLIDESHOW_TASK
    task = _SLIDESHOW_TASK
    _SLIDESHOW_TASK = None
    if task is not None and not task.done():
        task.cancel()


async def _run_slideshow_loop(session_id: str) -> None:
    global _ACTIVE_SESSION
    try:
        while True:
            sess = _ACTIVE_SESSION
            if sess is None or sess.get("session_id") != session_id:
                return
            interval = int(sess.get("interval_sec") or 0)
            wait_s = interval if (sess.get("playing") and interval > 0 and len(sess.get("items", [])) > 1) else 2
            await asyncio.sleep(wait_s)
            sess = _ACTIVE_SESSION
            if sess is None or sess.get("session_id") != session_id:
                return
            if not sess.get("playing") or int(sess.get("interval_sec") or 0) <= 0 or len(sess.get("items", [])) <= 1:
                continue
            sess["current_index"] = (int(sess["current_index"]) + 1) % len(sess["items"])
            if sess.get("device_type") in ("googletv", "androidtv", "chromecast", "appletv"):
                try:
                    await _push_current_slide(sess)
                except Exception as exc:
                    sess["last_error"] = str(exc)
    except asyncio.CancelledError:
        return


def _serialize_session(sess: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if sess is None:
        return {
            "active": False,
            "session_id": "",
            "device_id": None,
            "device_name": "",
            "device_type": "",
            "source": "",
            "total_items": 0,
            "current_index": 0,
            "playing": False,
            "interval_sec": 12,
            "tv_url": "",
            "qr_svg": "",
            "last_error": "",
            "current_item": None,
            "items": [],
        }
    items = sess["items"]
    idx = max(0, min(int(sess["current_index"]), len(items) - 1)) if items else 0
    return {
        "active": True,
        "session_id": sess["session_id"],
        "device_id": sess.get("device_id"),
        "device_name": sess["device_name"],
        "device_type": sess["device_type"],
        "source": sess["source"],
        "total_items": len(items),
        "current_index": idx,
        "playing": bool(sess["playing"]),
        "interval_sec": int(sess["interval_sec"]),
        "tv_url": sess["tv_url"],
        "qr_svg": sess["qr_svg"],
        "last_error": sess.get("last_error") or "",
        "current_item": items[idx] if items else None,
        "items": items,
    }


def get_cast_session_state() -> Dict[str, Any]:
    return _serialize_session(_ACTIVE_SESSION)


async def stop_cast_session() -> Dict[str, Any]:
    global _ACTIVE_SESSION
    _cancel_slideshow_task()
    _ACTIVE_SESSION = None
    await _close_active_hw_clients()
    return _serialize_session(None)


async def start_cast_session(
    core_conn: sqlite3.Connection,
    pconn: sqlite3.Connection,
    *,
    device_id: Optional[int] = None,
    source: str = "favorites",
    photo_ids: Optional[List[int]] = None,
    person_id: Optional[int] = None,
    location_label: Optional[str] = None,
    scene: Optional[str] = None,
    tag: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    favorites_only: bool = False,
    interval_sec: int = 12,
    shuffle: bool = False,
    port: int = 8080,
) -> Dict[str, Any]:
    global _ACTIVE_SESSION, _SLIDESHOW_TASK

    items = resolve_cast_playlist(
        pconn,
        source=source,
        photo_ids=photo_ids,
        person_id=person_id,
        location_label=location_label,
        scene=scene,
        tag=tag,
        date_from=date_from,
        date_to=date_to,
        favorites_only=favorites_only,
        shuffle=shuffle,
    )
    if not items:
        raise ValueError("No photos matched that selection to cast.")

    lan_ip = detect_lan_ip()
    session_id = uuid.uuid4().hex[:10]
    tv_url = f"http://{lan_ip}:{int(port)}/?view=tv&session={session_id}"
    qr_svg = make_qr_svg(tv_url)

    dev_name = "TV Browser / AirPlay QR"
    dev_type = "browser"
    host = ""
    cast_port = 8009

    if device_id is not None:
        dev = get_device_or_raise(core_conn, int(device_id))
        dev_name = str(dev["name"])
        dev_type = str(dev["device_type"])
        host = str(dev["host"])
        cast_port = 8009 if dev_type in ("googletv", "androidtv") else int(dev.get("port") or 7000)

    _cancel_slideshow_task()
    await _close_active_hw_clients()

    sess: Dict[str, Any] = {
        "session_id": session_id,
        "device_id": int(device_id) if device_id is not None else None,
        "device_name": dev_name,
        "device_type": dev_type,
        "host": host,
        "cast_port": cast_port,
        "source": (source or "favorites").strip(),
        "items": items,
        "current_index": 0,
        "playing": len(items) > 1 and int(interval_sec) > 0,
        "interval_sec": max(0, int(interval_sec)),
        "shuffle": bool(shuffle),
        "lan_ip": lan_ip,
        "port": int(port),
        "tv_url": tv_url,
        "qr_svg": qr_svg,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "last_error": "",
    }
    _ACTIVE_SESSION = sess

    if device_id is not None:
        if dev_type == "firetv":
            cmd = f'am start -a android.intent.action.VIEW -d "{tv_url}"'
            _run_adb_shell(core_conn, int(device_id), [cmd])
        elif dev_type in ("googletv", "androidtv", "chromecast"):
            if is_chromecast_available():
                try:
                    await _push_current_slide(sess, core_conn)
                    mark_device_connected(core_conn, int(device_id))
                except Exception as cast_exc:
                    if dev_type in ("googletv", "androidtv"):
                        try:
                            await _run_connected_remote(
                                core_conn,
                                int(device_id),
                                lambda r: r.send_launch_app_command(tv_url),
                            )
                            sess["last_error"] = ""
                        except Exception:
                            raise cast_exc
                    else:
                        raise
            else:
                await _run_connected_remote(
                    core_conn,
                    int(device_id),
                    lambda r: r.send_launch_app_command(tv_url),
                )
        elif dev_type == "appletv":
            await _push_current_slide(sess, core_conn)
            mark_device_connected(core_conn, int(device_id))

    if len(items) > 1:
        _SLIDESHOW_TASK = asyncio.create_task(_run_slideshow_loop(session_id))

    return _serialize_session(sess)


async def control_cast_session(
    action: str,
    *,
    index: Optional[int] = None,
    interval_sec: Optional[int] = None,
) -> Dict[str, Any]:
    sess = _ACTIVE_SESSION
    if sess is None:
        return _serialize_session(None)

    act = (action or "").strip().lower()
    if act == "stop":
        return await stop_cast_session()

    total = len(sess["items"])
    if total == 0:
        return _serialize_session(sess)

    pushed_change = False
    if act == "next":
        sess["current_index"] = (int(sess["current_index"]) + 1) % total
        pushed_change = True
    elif act == "prev":
        sess["current_index"] = (int(sess["current_index"]) - 1 + total) % total
        pushed_change = True
    elif act == "goto" and index is not None:
        sess["current_index"] = max(0, min(int(index), total - 1))
        pushed_change = True
    elif act == "pause":
        sess["playing"] = False
    elif act == "resume":
        sess["playing"] = True
        if int(sess.get("interval_sec") or 0) <= 0:
            sess["interval_sec"] = 12
    elif act == "set_interval" and interval_sec is not None:
        sess["interval_sec"] = max(0, int(interval_sec))
        sess["playing"] = sess["interval_sec"] > 0 and total > 1

    if pushed_change and sess.get("device_type") in ("googletv", "androidtv", "chromecast", "appletv"):
        try:
            await _push_current_slide(sess)
        except Exception as exc:
            sess["last_error"] = str(exc)

    return _serialize_session(sess)
