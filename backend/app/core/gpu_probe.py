"""Zero-VRAM NVIDIA GPU telemetry probe via nvidia-smi (never imports torch)."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from typing import Any, Dict

_CACHE_TTL_SEC = 5.0
_LOCK = threading.Lock()
_CACHED_AT = 0.0
_CACHED_RESULT: Dict[str, Any] | None = None


def _empty_result() -> Dict[str, Any]:
    return {
        "available": False,
        "gpu_name": "",
        "vram_total_gb": 0.0,
        "vram_free_gb": 0.0,
        "vram_used_gb": 0.0,
    }


def probe_nvidia_gpu(force: bool = False) -> Dict[str, Any]:
    """Query GPU name & VRAM via nvidia-smi with a 5s TTL cache and zero CUDA context allocation."""
    global _CACHED_AT, _CACHED_RESULT
    now = time.monotonic()
    with _LOCK:
        if not force and _CACHED_RESULT is not None and (now - _CACHED_AT) < _CACHE_TTL_SEC:
            return dict(_CACHED_RESULT)

    smi = shutil.which("nvidia-smi")
    result = _empty_result()
    if smi:
        try:
            proc = subprocess.run(
                [
                    smi,
                    "--query-gpu=name,memory.total,memory.free,memory.used",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                first_line = proc.stdout.strip().splitlines()[0]
                parts = [p.strip() for p in first_line.split(",")]
                if len(parts) >= 4:
                    gpu_name = parts[0]
                    total_mib = float(parts[1])
                    free_mib = float(parts[2])
                    used_mib = float(parts[3])
                    result = {
                        "available": True,
                        "gpu_name": gpu_name,
                        "vram_total_gb": round(total_mib / 1024.0, 2),
                        "vram_free_gb": round(free_mib / 1024.0, 2),
                        "vram_used_gb": round(used_mib / 1024.0, 2),
                    }
        except Exception:
            result = _empty_result()

    with _LOCK:
        _CACHED_AT = time.monotonic()
        _CACHED_RESULT = dict(result)
    return dict(result)


def reset_gpu_probe_cache() -> None:
    """Clear cached GPU probe state (intended for tests)."""
    global _CACHED_AT, _CACHED_RESULT
    with _LOCK:
        _CACHED_AT = 0.0
        _CACHED_RESULT = None
