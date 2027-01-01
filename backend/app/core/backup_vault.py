from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import gzip
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from typing import Any, Dict, List, Optional

from . import database as core_db
from .plugins import discover_app_plugins
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

logger = logging.getLogger(__name__)

BACKUP_CONFIG_KEY = "backup_vault_config"
_BACKUP_LOCK = threading.Lock()
_SNAPSHOT_ID_RE = re.compile(r"^snap-[A-Za-z0-9_-]+$")
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def default_backup_config() -> Dict[str, Any]:
    if is_briefcase_standalone():
        default_dir = Path.home() / ".briefcase-backups"
    elif is_alpha_standalone():
        default_dir = Path.home() / ".alpha-backups"
    else:
        default_dir = Path.home() / ".credenza-backups"
    return {
        "enabled": True,
        "backup_dir": str(default_dir),
        "daily_keep": 7,
        "weekly_keep": 4,
        "include_catalogs": False,
        "rsync_target": "",
        "interval_hours": 24,
        "last_run_at": "",
        "last_status": "idle",
        "last_error": "",
        "last_snapshot_id": "",
        "last_rsync_status": "",
    }


def _normalize_config(raw: Any) -> Dict[str, Any]:
    cfg = default_backup_config()
    if not isinstance(raw, dict):
        return cfg
    if raw.get("enabled") is not None:
        cfg["enabled"] = bool(raw["enabled"])
    if raw.get("backup_dir") is not None:
        val = str(raw["backup_dir"]).strip()
        if val:
            cfg["backup_dir"] = val
    if raw.get("daily_keep") is not None:
        try:
            cfg["daily_keep"] = max(1, min(30, int(raw["daily_keep"])))
        except (TypeError, ValueError):
            pass
    if raw.get("weekly_keep") is not None:
        try:
            cfg["weekly_keep"] = max(0, min(16, int(raw["weekly_keep"])))
        except (TypeError, ValueError):
            pass
    if raw.get("include_catalogs") is not None:
        cfg["include_catalogs"] = bool(raw["include_catalogs"])
    if raw.get("rsync_target") is not None:
        cfg["rsync_target"] = str(raw["rsync_target"]).strip()[:300]
    if raw.get("interval_hours") is not None:
        try:
            cfg["interval_hours"] = max(1, min(168, int(raw["interval_hours"])))
        except (TypeError, ValueError):
            pass
    for str_key in ("last_run_at", "last_status", "last_error", "last_snapshot_id", "last_rsync_status"):
        if raw.get(str_key) is not None:
            cfg[str_key] = str(raw[str_key])
    return cfg


def get_backup_config(core_conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    own = core_conn is None
    conn = core_conn if core_conn is not None else core_db.get_connection()
    try:
        row = conn.execute(
            "SELECT value FROM core_settings WHERE key = ?",
            (BACKUP_CONFIG_KEY,),
        ).fetchone()
        if row is None:
            return default_backup_config()
        try:
            return _normalize_config(json.loads(row["value"]))
        except Exception:
            return default_backup_config()
    finally:
        if own:
            conn.close()


def save_backup_config(
    core_conn: sqlite3.Connection,
    updates: Dict[str, Any],
) -> Dict[str, Any]:
    current = get_backup_config(core_conn)
    for key in (
        "enabled",
        "backup_dir",
        "daily_keep",
        "weekly_keep",
        "include_catalogs",
        "rsync_target",
        "interval_hours",
        "last_run_at",
        "last_status",
        "last_error",
        "last_snapshot_id",
        "last_rsync_status",
    ):
        if key in updates and updates[key] is not None:
            current[key] = updates[key]
    normalized = _normalize_config(current)
    core_conn.execute(
        """
        INSERT INTO core_settings (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (BACKUP_CONFIG_KEY, json.dumps(normalized)),
    )
    core_conn.commit()
    return normalized


def _is_catalog_db_name(db_path: Path) -> bool:
    return db_path.stem.lower().endswith("_catalog")


def discover_backup_databases() -> List[Dict[str, Any]]:
    seen_resolved: set[str] = set()
    entries: List[Dict[str, Any]] = []

    def _register(name: str, path: Path, is_catalog: Optional[bool] = None) -> None:
        try:
            if not path.is_file():
                return
            resolved = str(path.resolve())
        except OSError:
            return
        if resolved in seen_resolved:
            return
        seen_resolved.add(resolved)
        try:
            size_bytes = int(path.stat().st_size)
        except OSError:
            size_bytes = 0
        cat = _is_catalog_db_name(path) if is_catalog is None else bool(is_catalog)
        entries.append(
            {
                "name": name or path.name,
                "path": str(path),
                "size_bytes": size_bytes,
                "tier": "catalog" if cat else "active",
            }
        )

    backend_dir = core_db.DB_PATH.parent
    _register(core_db.DB_PATH.name, core_db.DB_PATH)
    if is_briefcase_standalone():
        return entries
    for fname in ("metis.db", "alpha.db", "alpha_core.db", "chef.db", "trips.db", "games.db", "sidequest.db", "reel.db"):
        _register(fname, backend_dir / fname)

    try:
        from ..apps.photos import db as photos_db

        p_root, _ = photos_db.resolve_photos_root()
        p_file = photos_db.photos_db_path(p_root)
        _register("photos.db", p_file, is_catalog=False)
    except Exception:
        pass

    for plugin in discover_app_plugins():
        if plugin.backup_db_paths is not None:
            try:
                for p_name, p_path, p_is_cat in plugin.backup_db_paths():
                    _register(str(p_name), Path(p_path), is_catalog=bool(p_is_cat))
            except Exception as exc:
                logger.warning("Plugin %s backup_db_paths failed: %s", plugin.app_id, exc)

    if backend_dir.is_dir():
        for db_file in sorted(backend_dir.glob("*.db")):
            _register(db_file.name, db_file)

    entries.sort(key=lambda item: (0 if item["tier"] == "active" else 1, item["name"].lower()))
    return entries


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _check_sqlite_integrity(db_path: Path) -> str:
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        return str(row[0] if row else "error")
    finally:
        conn.close()


def _prune_old_snapshots(backup_dir: Path, *, daily_keep: int, weekly_keep: int) -> List[str]:
    if not backup_dir.is_dir():
        return []
    snaps: List[Tuple[str, Path]] = []
    for child in backup_dir.iterdir():
        if not child.is_dir() or not _SNAPSHOT_ID_RE.match(child.name):
            continue
        manifest = child / "manifest.json"
        ts_key = child.name
        if manifest.is_file():
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                ts_key = str(data.get("created_at") or child.name)
            except Exception:
                pass
        snaps.append((ts_key, child))
    snaps.sort(key=lambda item: item[0], reverse=True)

    keep_names: set[str] = set()
    for _, snap_path in snaps[: max(1, int(daily_keep))]:
        keep_names.add(snap_path.name)

    weeks_kept: set[Tuple[int, int]] = set()
    for ts_key, snap_path in snaps[max(1, int(daily_keep)):]:
        if len(weeks_kept) >= max(0, int(weekly_keep)):
            break
        try:
            dt = datetime.fromisoformat(ts_key.replace("Z", "+00:00"))
            iso = dt.isocalendar()
            wk = (int(iso[0]), int(iso[1]))
        except Exception:
            continue
        if wk not in weeks_kept:
            weeks_kept.add(wk)
            keep_names.add(snap_path.name)

    removed: List[str] = []
    for _, snap_path in snaps:
        if snap_path.name not in keep_names:
            shutil.rmtree(snap_path, ignore_errors=True)
            removed.append(snap_path.name)
    return removed


def _run_rsync_offbox(backup_dir: Path, target: str) -> str:
    clean_target = (target or "").strip()
    if not clean_target:
        return ""
    rsync_bin = shutil.which("rsync")
    if not rsync_bin:
        return "skipped (rsync not installed)"
    cmd = [rsync_bin, "-az", "--delete", f"{backup_dir}/", clean_target]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=300,
        creationflags=_CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:240]
        return f"error: {err or f'exit {proc.returncode}'}"
    return "ok"


def run_backup_snapshot(
    core_conn: Optional[sqlite3.Connection] = None,
    *,
    include_catalogs: Optional[bool] = None,
    run_rsync: bool = True,
    backup_dir_override: Optional[Path] = None,
) -> Dict[str, Any]:
    own = core_conn is None
    conn = core_conn if core_conn is not None else core_db.get_connection()
    try:
        cfg = get_backup_config(conn)
        eff_include_catalogs = bool(
            cfg["include_catalogs"] if include_catalogs is None else include_catalogs
        )
        backup_dir = (
            Path(backup_dir_override).expanduser()
            if backup_dir_override is not None
            else Path(cfg["backup_dir"]).expanduser()
        )
        if not _BACKUP_LOCK.acquire(blocking=False):
            raise RuntimeError("A backup snapshot is already running.")
        try:
            backup_dir.mkdir(parents=True, exist_ok=True)
            now_dt = datetime.now(timezone.utc)
            base_id = f"snap-{now_dt.strftime('%Y%m%d-%H%M%S')}"
            snap_id = base_id
            suffix = 1
            while (backup_dir / snap_id).exists():
                suffix += 1
                snap_id = f"{base_id}-{suffix}"
            snap_dir = backup_dir / snap_id
            snap_dir.mkdir(parents=True, exist_ok=True)

            dbs = discover_backup_databases()
            selected = [
                d for d in dbs if eff_include_catalogs or d["tier"] == "active"
            ]
            manifest_files: List[Dict[str, Any]] = []
            total_raw = 0
            total_gz = 0
            all_ok = True

            for entry in selected:
                src_path = Path(entry["path"])
                tmp_db = snap_dir / f".{entry['name']}.tmp"
                gz_path = snap_dir / f"{entry['name']}.gz"
                src_conn = sqlite3.connect(str(src_path), timeout=30.0)
                dst_conn = sqlite3.connect(str(tmp_db), timeout=30.0)
                try:
                    src_conn.backup(dst_conn)
                finally:
                    dst_conn.close()
                    src_conn.close()
                try:
                    integrity = _check_sqlite_integrity(tmp_db)
                    if integrity.lower() != "ok":
                        all_ok = False
                        raise RuntimeError(f"Integrity check failed for {entry['name']}: {integrity}")
                    raw_size = int(tmp_db.stat().st_size)
                    with tmp_db.open("rb") as f_in, gzip.open(gz_path, "wb", compresslevel=5) as f_out:
                        shutil.copyfileobj(f_in, f_out, length=1024 * 1024)
                    gz_size = int(gz_path.stat().st_size)
                    digest = _sha256_file(gz_path)
                    total_raw += raw_size
                    total_gz += gz_size
                    manifest_files.append(
                        {
                            "name": entry["name"],
                            "tier": entry["tier"],
                            "raw_bytes": raw_size,
                            "gz_bytes": gz_size,
                            "sha256": digest,
                            "integrity": integrity,
                        }
                    )
                finally:
                    tmp_db.unlink(missing_ok=True)

            manifest: Dict[str, Any] = {
                "snapshot_id": snap_id,
                "created_at": now_dt.isoformat(),
                "include_catalogs": eff_include_catalogs,
                "total_raw_bytes": total_raw,
                "total_gz_bytes": total_gz,
                "integrity_ok": all_ok,
                "files": manifest_files,
            }
            (snap_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            pruned = _prune_old_snapshots(
                backup_dir,
                daily_keep=int(cfg["daily_keep"]),
                weekly_keep=int(cfg["weekly_keep"]),
            )
            rsync_status = ""
            if run_rsync and cfg.get("rsync_target"):
                try:
                    rsync_status = _run_rsync_offbox(backup_dir, str(cfg["rsync_target"]))
                except Exception as exc:
                    rsync_status = f"error: {exc}"

            save_backup_config(
                conn,
                {
                    "last_run_at": now_dt.isoformat(),
                    "last_status": "ok" if all_ok else "error",
                    "last_error": "",
                    "last_snapshot_id": snap_id,
                    "last_rsync_status": rsync_status,
                },
            )
            return {**manifest, "pruned": pruned, "rsync_status": rsync_status}
        except Exception as exc:
            save_backup_config(
                conn,
                {
                    "last_run_at": datetime.now(timezone.utc).isoformat(),
                    "last_status": "error",
                    "last_error": str(exc)[:300],
                },
            )
            raise
        finally:
            _BACKUP_LOCK.release()
    finally:
        if own:
            conn.close()


def list_backup_snapshots(backup_dir: Path) -> List[Dict[str, Any]]:
    if not backup_dir.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    for child in backup_dir.iterdir():
        if not child.is_dir() or not _SNAPSHOT_ID_RE.match(child.name):
            continue
        manifest = child / "manifest.json"
        if not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("snapshot_id", child.name)
                out.append(data)
        except Exception:
            continue
    out.sort(key=lambda item: str(item.get("created_at") or item.get("snapshot_id") or ""), reverse=True)
    return out


def verify_backup_snapshot(backup_dir: Path, snapshot_id: str) -> Dict[str, Any]:
    if not _SNAPSHOT_ID_RE.match(snapshot_id or ""):
        raise ValueError("Invalid snapshot ID.")
    snap_dir = backup_dir / snapshot_id
    manifest_path = snap_dir / "manifest.json"
    if not snap_dir.is_dir() or not manifest_path.is_file():
        raise FileNotFoundError(f"Snapshot '{snapshot_id}' not found.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    results: List[Dict[str, Any]] = []
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="credenza-verify-") as tmpdir:
        tmp_root = Path(tmpdir)
        for item in manifest.get("files") or []:
            fname = str(item.get("name") or "")
            expected_sha = str(item.get("sha256") or "")
            gz_path = snap_dir / f"{fname}.gz"
            if not gz_path.is_file():
                all_ok = False
                results.append({"name": fname, "ok": False, "error": "missing archive"})
                continue
            actual_sha = _sha256_file(gz_path)
            if expected_sha and actual_sha != expected_sha:
                all_ok = False
                results.append({"name": fname, "ok": False, "error": "sha256 mismatch"})
                continue
            out_db = tmp_root / fname
            with gzip.open(gz_path, "rb") as f_in, out_db.open("wb") as f_out:
                shutil.copyfileobj(f_in, f_out, length=1024 * 1024)
            integrity = _check_sqlite_integrity(out_db)
            file_ok = integrity.lower() == "ok"
            if not file_ok:
                all_ok = False
            results.append({"name": fname, "ok": file_ok, "integrity": integrity, "sha256_ok": True})
    return {
        "snapshot_id": snapshot_id,
        "ok": all_ok,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "files": results,
    }


def delete_backup_snapshot(backup_dir: Path, snapshot_id: str) -> bool:
    if not _SNAPSHOT_ID_RE.match(snapshot_id or ""):
        raise ValueError("Invalid snapshot ID.")
    snap_dir = backup_dir / snapshot_id
    if not snap_dir.is_dir():
        return False
    resolved_parent = backup_dir.resolve()
    resolved_target = snap_dir.resolve()
    if resolved_parent not in resolved_target.parents:
        raise ValueError("Invalid snapshot path.")
    shutil.rmtree(snap_dir)
    return True


def detect_external_atlas_backup_timer() -> bool:
    """Return True if Atlas Console's host systemd backup timer is active on this machine."""
    if sys.platform == "win32" or os.environ.get("CREDENZA_TESTING") == "1":
        return False
    sc = shutil.which("systemctl")
    if not sc:
        return False
    try:
        proc = subprocess.run(
            [sc, "is-active", "atlas-backup.timer"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
        return proc.returncode == 0 and proc.stdout.strip() == "active"
    except Exception:
        return False


def get_backup_status_payload(core_conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    cfg = get_backup_config(core_conn)
    bdir = Path(cfg["backup_dir"]).expanduser()
    dbs = discover_backup_databases()
    snapshots = list_backup_snapshots(bdir)
    active_bytes = sum(int(d["size_bytes"]) for d in dbs if d["tier"] == "active")
    catalog_bytes = sum(int(d["size_bytes"]) for d in dbs if d["tier"] == "catalog")
    return {
        "config": cfg,
        "databases": dbs,
        "active_db_bytes": active_bytes,
        "catalog_db_bytes": catalog_bytes,
        "snapshots": snapshots,
        "external_atlas_timer_active": detect_external_atlas_backup_timer(),
    }


def _backup_is_due(cfg: Dict[str, Any], now_utc: datetime) -> bool:
    if not cfg.get("enabled", True):
        return False
    last_iso = str(cfg.get("last_run_at") or "").strip()
    if not last_iso:
        return True
    try:
        last_dt = datetime.fromisoformat(last_iso.replace("Z", "+00:00"))
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        elapsed_sec = (now_utc - last_dt).total_seconds()
        return elapsed_sec >= float(cfg.get("interval_hours") or 24) * 3600.0
    except Exception:
        return True


async def _backup_scheduler_loop() -> None:
    try:
        await asyncio.sleep(300.0)
        while True:
            try:
                cfg = await asyncio.to_thread(get_backup_config)
                atlas_active = await asyncio.to_thread(detect_external_atlas_backup_timer)
                if not atlas_active and _backup_is_due(cfg, datetime.now(timezone.utc)):
                    await asyncio.to_thread(run_backup_snapshot)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Scheduled SQLite backup warning: %s", exc)
            await asyncio.sleep(3600.0)
    except asyncio.CancelledError:
        return


def start_backup_scheduler() -> asyncio.Task:
    return asyncio.create_task(_backup_scheduler_loop())


async def stop_backup_scheduler(task: Optional[asyncio.Task]) -> None:
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
