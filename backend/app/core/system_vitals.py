"""Lightweight host hardware & Ollama AI node telemetry for the Companion Dock."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import shutil
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import psutil
import requests

from .database import get_connection, get_core_settings
from .url_safety import validate_local_llm_url

logger = logging.getLogger(__name__)

_VITALS_LOCK = threading.Lock()
_PREV_SAMPLE_MONO: float = 0.0
_PREV_NET_COUNTERS: Dict[str, Tuple[int, int]] = {}
_PREV_DISK_IO: Optional[Tuple[int, int]] = None
_CPU_PRIMED: bool = False

_GPU_CACHE_TTL_SEC = 1.5
_GPU_CACHE: Tuple[float, Optional[Dict[str, Any]]] = (0.0, None)

_OLLAMA_CACHE_TTL_SEC = 10.0
_OLLAMA_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}

_VIRTUAL_NIC_TOKENS = (
    "vethernet",
    "loopback",
    "wsl",
    "docker",
    "tailscale",
    "veth",
    "br-",
    "isatap",
    "teredo",
)


def reset_system_vitals_state() -> None:
    """Reset delta & TTL caches (for tests)."""
    global _PREV_SAMPLE_MONO, _PREV_NET_COUNTERS, _PREV_DISK_IO, _CPU_PRIMED, _GPU_CACHE
    with _VITALS_LOCK:
        _PREV_SAMPLE_MONO = 0.0
        _PREV_NET_COUNTERS = {}
        _PREV_DISK_IO = None
        _CPU_PRIMED = False
        _GPU_CACHE = (0.0, None)
        _OLLAMA_CACHE.clear()


def _safe_float(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s.upper() in ("[N/A]", "N/A", "[NOT SUPPORTED]", "UNKNOWN"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _short_gpu_name(name: str) -> str:
    cleaned = (name or "").strip()
    for prefix in ("NVIDIA GeForce ", "NVIDIA "):
        if cleaned.startswith(prefix):
            return cleaned[len(prefix) :].strip()
    return cleaned or "GPU"


def _sample_nvidia_gpu(now_mono: float) -> Optional[Dict[str, Any]]:
    global _GPU_CACHE
    with _VITALS_LOCK:
        cached_at, cached_val = _GPU_CACHE
        if cached_at > 0.0 and (now_mono - cached_at) < _GPU_CACHE_TTL_SEC:
            return dict(cached_val) if cached_val is not None else None

    result: Optional[Dict[str, Any]] = None
    smi_bin = shutil.which("nvidia-smi")
    if smi_bin:
        try:
            proc = subprocess.run(
                [
                    smi_bin,
                    "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw,power.limit",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                first_line = proc.stdout.strip().splitlines()[0]
                parts = [p.strip() for p in first_line.split(",")]
                if len(parts) >= 5:
                    full_name = parts[0] or "NVIDIA GPU"
                    util_pct = _safe_float(parts[1]) or 0.0
                    temp_c = _safe_float(parts[2])
                    mem_used_mib = _safe_float(parts[3]) or 0.0
                    mem_total_mib = _safe_float(parts[4]) or 0.0
                    power_w = _safe_float(parts[5]) if len(parts) > 5 else None
                    power_limit_w = _safe_float(parts[6]) if len(parts) > 6 else None
                    vram_used_gb = round(mem_used_mib / 1024.0, 1)
                    vram_total_gb = round(mem_total_mib / 1024.0, 1)
                    vram_pct = round((mem_used_mib / mem_total_mib) * 100.0, 1) if mem_total_mib > 0 else 0.0
                    result = {
                        "name": full_name,
                        "short_name": _short_gpu_name(full_name),
                        "util_pct": round(util_pct, 1),
                        "temp_c": round(temp_c, 1) if temp_c is not None else None,
                        "vram_used_gb": vram_used_gb,
                        "vram_total_gb": vram_total_gb,
                        "vram_pct": vram_pct,
                        "power_w": round(power_w, 1) if power_w is not None else None,
                        "power_limit_w": round(power_limit_w, 1) if power_limit_w is not None else None,
                    }
        except Exception as exc:
            logger.debug("nvidia-smi vitals probe skipped: %s", exc)

    with _VITALS_LOCK:
        _GPU_CACHE = (now_mono, result)
    return dict(result) if result is not None else None


def _is_virtual_nic(nic_name: str) -> bool:
    low = (nic_name or "").strip().lower()
    if low == "lo":
        return True
    return any(tok in low for tok in _VIRTUAL_NIC_TOKENS)


def _sample_network(now_mono: float, prev_mono: float, prev_map: Dict[str, Tuple[int, int]]) -> Tuple[Optional[Dict[str, Any]], Dict[str, Tuple[int, int]]]:
    try:
        raw_nics = psutil.net_io_counters(pernic=True) or {}
    except Exception:
        return None, prev_map

    new_map: Dict[str, Tuple[int, int]] = {}
    candidates: List[Tuple[str, float, float, int]] = []
    dt = (now_mono - prev_mono) if prev_mono > 0.0 else 0.0

    for name, c in raw_nics.items():
        sent = int(getattr(c, "bytes_sent", 0) or 0)
        recv = int(getattr(c, "bytes_recv", 0) or 0)
        new_map[name] = (sent, recv)
        total = sent + recv
        if total <= 0:
            continue
        send_kbps = 0.0
        recv_kbps = 0.0
        if dt > 0.05 and name in prev_map:
            psent, precv = prev_map[name]
            dsent = max(0, sent - psent)
            drecv = max(0, recv - precv)
            send_kbps = (dsent * 8.0) / dt / 1000.0
            recv_kbps = (drecv * 8.0) / dt / 1000.0
        candidates.append((name, send_kbps, recv_kbps, total))

    if not candidates:
        return None, new_map

    physical = [c for c in candidates if not _is_virtual_nic(c[0])]
    pool = physical if physical else candidates
    # Prefer highest live throughput, tie-breaking on cumulative traffic so idle primary NIC stays selected.
    pool.sort(key=lambda item: (item[1] + item[2], item[3]), reverse=True)
    best_name, best_send, best_recv, _ = pool[0]
    return (
        {
            "name": best_name,
            "send_kbps": round(best_send, 1),
            "recv_kbps": round(best_recv, 1),
        },
        new_map,
    )


def _sample_disks(now_mono: float, prev_mono: float, prev_io: Optional[Tuple[int, int]]) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Optional[float]]], Optional[Tuple[int, int]]]:
    disks: List[Dict[str, Any]] = []
    seen_mounts = set()
    try:
        parts = psutil.disk_partitions(all=False)
    except Exception:
        parts = []

    for part in parts:
        opts = str(getattr(part, "opts", "") or "").lower()
        fstype = str(getattr(part, "fstype", "") or "").strip()
        mount = str(getattr(part, "mountpoint", "") or "").strip()
        if not mount or not fstype or "cdrom" in opts or mount in seen_mounts:
            continue
        seen_mounts.add(mount)
        try:
            usage = psutil.disk_usage(mount)
        except Exception:
            continue
        label = mount.rstrip("\\") if (len(mount) <= 3 and mount.endswith(":\\")) else mount
        disks.append(
            {
                "label": label,
                "mountpoint": mount,
                "used_gb": round(usage.used / (1024 ** 3), 1),
                "total_gb": round(usage.total / (1024 ** 3), 1),
                "free_gb": round(usage.free / (1024 ** 3), 1),
                "percent": round(float(usage.percent), 1),
            }
        )

    disk_io: Optional[Dict[str, Optional[float]]] = None
    new_io: Optional[Tuple[int, int]] = prev_io
    try:
        counters = psutil.disk_io_counters(perdisk=False)
        if counters is not None:
            rbytes = int(getattr(counters, "read_bytes", 0) or 0)
            wbytes = int(getattr(counters, "write_bytes", 0) or 0)
            new_io = (rbytes, wbytes)
            dt = (now_mono - prev_mono) if prev_mono > 0.0 else 0.0
            if dt > 0.05 and prev_io is not None:
                rmb = max(0, rbytes - prev_io[0]) / dt / (1024 ** 2)
                wmb = max(0, wbytes - prev_io[1]) / dt / (1024 ** 2)
                disk_io = {
                    "read_mb_s": round(rmb, 2),
                    "write_mb_s": round(wmb, 2),
                }
            else:
                disk_io = {"read_mb_s": 0.0, "write_mb_s": 0.0}
    except Exception:
        disk_io = None

    return disks, disk_io, new_io


def _sample_ollama_node(now_mono: float) -> Dict[str, Any]:
    conn = get_connection()
    try:
        cfg = get_core_settings(conn)
    finally:
        conn.close()

    enabled = bool(cfg.get("local_llm_enabled"))
    raw_url = str(cfg.get("local_llm_url") or "").strip()
    configured_model = str(cfg.get("local_llm_model") or "").strip()

    if not enabled or not raw_url:
        return {
            "enabled": False,
            "url": "",
            "host_label": "",
            "reachable": False,
            "configured_model": configured_model,
            "loaded_models": [],
        }

    try:
        clean_url = validate_local_llm_url(raw_url)
    except ValueError:
        return {
            "enabled": True,
            "url": raw_url,
            "host_label": raw_url,
            "reachable": False,
            "configured_model": configured_model,
            "loaded_models": [],
        }

    parsed = urlparse(clean_url)
    host_label = parsed.hostname or clean_url

    with _VITALS_LOCK:
        cached = _OLLAMA_CACHE.get(clean_url)
        if cached and (now_mono - cached[0]) < _OLLAMA_CACHE_TTL_SEC:
            out = dict(cached[1])
            out["configured_model"] = configured_model
            return out

    reachable = False
    loaded_models: List[Dict[str, Any]] = []
    try:
        resp = requests.get(f"{clean_url}/api/ps", timeout=1.5)
        if resp.status_code == 200:
            reachable = True
            body = resp.json()
            raw_models = body.get("models") if isinstance(body, dict) else None
            if isinstance(raw_models, list):
                for pm in raw_models:
                    if not isinstance(pm, dict):
                        continue
                    name = str(pm.get("name") or pm.get("model") or "").strip()
                    if not name:
                        continue
                    size_b = _safe_float(pm.get("size")) or 0.0
                    vram_b = _safe_float(pm.get("size_vram")) or 0.0
                    vram_gb = round(vram_b / 1e9, 2) if vram_b > 0 else (round(size_b / 1e9, 2) if size_b > 0 else None)
                    gpu_pct = round((vram_b / size_b) * 100.0, 0) if (size_b > 0 and vram_b > 0) else None
                    ctx_raw = pm.get("context_length")
                    ctx_len: Optional[int] = None
                    if ctx_raw is not None:
                        try:
                            val = int(ctx_raw)
                            if val > 0:
                                ctx_len = val
                        except (TypeError, ValueError):
                            pass
                    loaded_models.append(
                        {
                            "name": name,
                            "vram_gb": vram_gb,
                            "gpu_pct": gpu_pct,
                            "context_length": ctx_len,
                            "expires_at": str(pm.get("expires_at") or "").strip() or None,
                        }
                    )
    except Exception:
        reachable = False
        loaded_models = []

    snapshot = {
        "enabled": True,
        "url": clean_url,
        "host_label": host_label,
        "reachable": reachable,
        "configured_model": configured_model,
        "loaded_models": loaded_models,
    }
    with _VITALS_LOCK:
        _OLLAMA_CACHE[clean_url] = (now_mono, snapshot)
    return dict(snapshot)


def collect_system_vitals(include_ollama: bool = True) -> Dict[str, Any]:
    """Collect a lightweight snapshot of host CPU/RAM/GPU/Disk/Network + Ollama AI node."""
    global _PREV_SAMPLE_MONO, _PREV_NET_COUNTERS, _PREV_DISK_IO, _CPU_PRIMED
    now_mono = time.monotonic()

    with _VITALS_LOCK:
        need_prime = not _CPU_PRIMED
        prev_mono = _PREV_SAMPLE_MONO
        prev_net = dict(_PREV_NET_COUNTERS)
        prev_disk_io = _PREV_DISK_IO

    if need_prime:
        cpu_pct = float(psutil.cpu_percent(interval=0.05))
        with _VITALS_LOCK:
            _CPU_PRIMED = True
    else:
        cpu_pct = float(psutil.cpu_percent(interval=None))

    freq_ghz: Optional[float] = None
    try:
        freq = psutil.cpu_freq()
        if freq and freq.current and freq.current > 0:
            freq_ghz = round(float(freq.current) / 1000.0, 2)
    except Exception:
        freq_ghz = None

    vm = psutil.virtual_memory()
    disks, disk_io, new_disk_io = _sample_disks(now_mono, prev_mono, prev_disk_io)
    network, new_net = _sample_network(now_mono, prev_mono, prev_net)

    with _VITALS_LOCK:
        _PREV_SAMPLE_MONO = now_mono
        _PREV_NET_COUNTERS = new_net
        _PREV_DISK_IO = new_disk_io

    gpu = _sample_nvidia_gpu(now_mono)
    ollama = _sample_ollama_node(now_mono) if include_ollama else None

    return {
        "sampled_at": datetime.now(timezone.utc).isoformat(),
        "cpu": {
            "percent": round(cpu_pct, 1),
            "freq_ghz": freq_ghz,
            "cores_logical": psutil.cpu_count(logical=True) or None,
        },
        "memory": {
            "used_gb": round(vm.used / (1024 ** 3), 1),
            "total_gb": round(vm.total / (1024 ** 3), 1),
            "percent": round(float(vm.percent), 1),
        },
        "gpu": gpu,
        "disks": disks,
        "disk_io": disk_io,
        "network": network,
        "ollama": ollama,
    }
