from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional
import uuid

from .database import get_connection
from .metis_telegram import start_telegram_poller, stop_telegram_poller
from .scheduler import (
    get_jobs_status_snapshot,
    start_background_scheduler,
    stop_background_scheduler,
)

from .runtime_scope import (
    get_active_app_scope,
    get_suite_display_name,
    is_alpha_standalone,
    is_briefcase_standalone,
)

BOOT_ID = uuid.uuid4().hex[:12]
STARTED_AT = datetime.now(timezone.utc)
STARTED_MONO = time.monotonic()

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
RUN_DIR = REPO_ROOT / ".run"
MANAGE_PS1 = REPO_ROOT / "manage.ps1"


def _get_manage_ps1() -> Path:
    if is_briefcase_standalone():
        candidate = REPO_ROOT / "manage-briefcase.ps1"
        return candidate if candidate.exists() else (REPO_ROOT / "manage.ps1")
    return REPO_ROOT / ("manage-alpha.ps1" if is_alpha_standalone() else "manage.ps1")

VALID_SERVER_ACTIONS = ("restart", "rebuild", "stop")

_SCHEDULER_TASKS: List[asyncio.Task] = []
_TELEGRAM_TASK: Optional[asyncio.Task] = None
_SCHEDULER_RUNNING = False


def get_health_payload() -> Dict[str, Any]:
    """Return lightweight server health & boot identity for live reconnect detection."""
    return {
        "status": "ok",
        "app_name": get_suite_display_name(),
        "standalone_app": get_active_app_scope(),
        "pid": os.getpid(),
        "boot_id": BOOT_ID,
        "started_at": STARTED_AT.isoformat(),
        "uptime_sec": round(max(0.0, time.monotonic() - STARTED_MONO), 1),
    }


def register_runtime_handles(
    scheduler_tasks: List[asyncio.Task],
    telegram_task: Optional[asyncio.Task],
    *,
    running: bool = True,
) -> None:
    """Register active scheduler/poller tasks from FastAPI lifespan."""
    global _SCHEDULER_TASKS, _TELEGRAM_TASK, _SCHEDULER_RUNNING
    _SCHEDULER_TASKS = list(scheduler_tasks)
    _TELEGRAM_TASK = telegram_task
    _SCHEDULER_RUNNING = bool(running and (scheduler_tasks or telegram_task))


def clear_runtime_handles() -> None:
    global _SCHEDULER_TASKS, _TELEGRAM_TASK, _SCHEDULER_RUNNING
    _SCHEDULER_TASKS = []
    _TELEGRAM_TASK = None
    _SCHEDULER_RUNNING = False


def is_background_engine_running() -> bool:
    return bool(_SCHEDULER_RUNNING)


async def control_background_engine(action: str) -> Dict[str, Any]:
    """Start or stop the in-process background scheduler & Telegram poller without restarting uvicorn."""
    global _SCHEDULER_TASKS, _TELEGRAM_TASK, _SCHEDULER_RUNNING
    clean = (action or "").strip().lower()
    if clean not in ("start", "stop"):
        raise ValueError("Invalid scheduler action. Use 'start' or 'stop'.")

    if clean == "stop":
        tasks = list(_SCHEDULER_TASKS)
        tg = _TELEGRAM_TASK
        _SCHEDULER_TASKS = []
        _TELEGRAM_TASK = None
        _SCHEDULER_RUNNING = False
        await stop_telegram_poller(tg)
        await stop_background_scheduler(tasks)
        return {
            "ok": True,
            "action": "stop",
            "scheduler_running": False,
            "message": "Background job scheduler & Telegram poller paused.",
        }

    if _SCHEDULER_RUNNING and _SCHEDULER_TASKS:
        return {
            "ok": True,
            "action": "start",
            "scheduler_running": True,
            "message": "Background job scheduler is already running.",
        }

    tasks = start_background_scheduler()
    tg = start_telegram_poller()
    _SCHEDULER_TASKS = tasks
    _TELEGRAM_TASK = tg
    _SCHEDULER_RUNNING = True
    return {
        "ok": True,
        "action": "start",
        "scheduler_running": True,
        "message": f"Background job scheduler started ({len(tasks)} job loop(s)).",
    }


def _detect_lan_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("192.0.2.1", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return str(ip)
        finally:
            sock.close()
    except Exception:
        pass
    return "127.0.0.1"


def _read_last_control_action() -> Optional[Dict[str, Any]]:
    meta_file = RUN_DIR / "last_control_action.json"
    if not meta_file.exists():
        return None
    try:
        data = json.loads(meta_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_last_control_action(payload: Dict[str, Any]) -> None:
    try:
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        (RUN_DIR / "last_control_action.json").write_text(
            json.dumps(payload, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def get_server_status(port: int = 8080) -> Dict[str, Any]:
    """Return live process, scheduler, LAN URL, and restart capability status."""
    active_jobs: List[str] = []
    conn = None
    try:
        conn = get_connection()
        snap = get_jobs_status_snapshot(conn)
        active_jobs = [
            str(j["name"]) for j in snap.get("jobs", []) if j.get("running")
        ]
    except Exception:
        active_jobs = []
    finally:
        if conn is not None:
            conn.close()

    lan_ip = _detect_lan_ip()
    eff_port = int(port) if port else 8080
    manage_ok = _get_manage_ps1().exists()
    return {
        "status": "ok",
        "pid": os.getpid(),
        "boot_id": BOOT_ID,
        "started_at": STARTED_AT.isoformat(),
        "uptime_sec": round(max(0.0, time.monotonic() - STARTED_MONO), 1),
        "port": eff_port,
        "lan_url": f"http://{lan_ip}:{eff_port}",
        "python_version": platform.python_version(),
        "platform": platform.system(),
        "scheduler_running": bool(_SCHEDULER_RUNNING),
        "active_jobs": active_jobs,
        "manage_script_available": manage_ok,
        "supports_restart": bool(os.name == "nt" and manage_ok),
        "last_control_action": _read_last_control_action(),
    }


def _tail_lines(path: Path, limit: int) -> List[str]:
    if not path.exists():
        return []
    try:
        raw = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return raw[-limit:]
    except Exception:
        return []


def read_server_logs(tail_lines: int = 80) -> Dict[str, Any]:
    """Read tail lines of .run/server.log, .run/server.err.log, and .run/control_action.log."""
    n = min(max(10, int(tail_lines)), 300)
    out_path = RUN_DIR / "server.log"
    err_path = RUN_DIR / "server.err.log"
    ctrl_path = RUN_DIR / "control_action.log"
    return {
        "stdout": _tail_lines(out_path, n),
        "stderr": _tail_lines(err_path, n),
        "control": _tail_lines(ctrl_path, n),
        "stdout_path": str(out_path),
        "stderr_path": str(err_path),
        "control_path": str(ctrl_path),
    }


def _spawn_manage_action(action: str, port: int, force: bool = False) -> None:
    if os.name != "nt":
        raise RuntimeError("In-app manage.ps1 server control is currently supported on Windows hosts.")
    manage_ps1 = _get_manage_ps1()
    if not manage_ps1.exists():
        raise RuntimeError(f"Server manager script not found at {manage_ps1}")

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    control_log = RUN_DIR / "control_action.log"
    caller_pid = os.getpid()
    try:
        control_log.write_text(
            f"[{datetime.now(timezone.utc).isoformat()}] Launching manage.ps1 -Action {action} -Port {int(port)} -CallerPid {caller_pid}\n",
            encoding="utf-8",
        )
    except Exception:
        pass
    ps_script = (
        f"Start-Sleep -Milliseconds 600; "
        f"& '{str(manage_ps1)}' -Action {action} -Port {int(port)} -CallerPid {caller_pid}"
        + (" -Force" if force else "")
        + f" *> '{str(control_log)}'"
    )
    cmd = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-InputFormat",
        "None",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        ps_script,
    ]
    # Note: Windows PowerShell 5.1 exits immediately with no output when spawned with
    # DETACHED_PROCESS from a console-less hidden parent; CREATE_NO_WINDOW preserves
    # reliable execution and full child autonomy.
    creationflags = (
        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=creationflags,
    )


def trigger_server_action(
    action: str,
    *,
    port: int = 8080,
    force: bool = False,
) -> Dict[str, Any]:
    """Validate and schedule a detached restart, rebuild+restart, or stop via manage.ps1."""
    clean = (action or "").strip().lower()
    if clean not in VALID_SERVER_ACTIONS:
        raise ValueError("Invalid server action. Expected 'restart', 'rebuild', or 'stop'.")
    eff_port = int(port)
    if eff_port < 1024 or eff_port > 65535:
        raise ValueError("Invalid server port (must be between 1024 and 65535).")

    _write_last_control_action(
        {
            "action": clean,
            "port": eff_port,
            "force": bool(force),
            "requested_at": datetime.now(timezone.utc).isoformat(),
            "previous_pid": os.getpid(),
            "previous_boot_id": BOOT_ID,
        }
    )
    _spawn_manage_action(clean, eff_port, force=bool(force))

    labels = {
        "restart": "Server restart initiated — reconnecting automatically...",
        "rebuild": "Frontend rebuild & server restart initiated — waiting for bundle & boot...",
        "stop": "Server shutdown initiated.",
    }
    return {
        "ok": True,
        "action": clean,
        "port": eff_port,
        "previous_boot_id": BOOT_ID,
        "previous_pid": os.getpid(),
        "message": labels[clean],
    }
