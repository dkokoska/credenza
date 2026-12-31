"""Shared memory-reclamation and ML thread-capping helpers for Credenza."""

from __future__ import annotations

import ctypes
import gc
import os
import sys
from typing import Any, Optional


def trim_process_memory() -> bool:
    """Run Python GC and return freed glibc heap arenas back to the OS on Linux."""
    gc.collect()
    if not sys.platform.startswith("linux"):
        return False
    try:
        libc = ctypes.CDLL("libc.so.6")
        trim = getattr(libc, "malloc_trim", None)
        if trim is None:
            return False
        trim(0)
        return True
    except Exception:
        return False


def resolve_ml_thread_cap(default: int = 4) -> int:
    """Resolve a conservative native thread cap for PyTorch/ONNXRuntime/BLAS."""
    for env_key in ("CREDENZA_ML_THREADS", "OMP_NUM_THREADS"):
        raw = (os.environ.get(env_key) or "").strip()
        if not raw:
            continue
        try:
            val = int(raw)
        except ValueError:
            continue
        if val > 0:
            return max(1, min(16, val))
    return max(1, min(16, int(default)))


def cap_torch_threads(max_threads: Optional[int] = None) -> Optional[int]:
    """Limit PyTorch intra-op CPU thread pool size if torch is available."""
    cap = resolve_ml_thread_cap() if max_threads is None else max(1, min(16, int(max_threads)))
    try:
        import torch

        setter = getattr(torch, "set_num_threads", None)
        if callable(setter):
            setter(cap)
            return cap
    except Exception:
        pass
    return None


def build_ort_cpu_session(model_path: str, max_threads: Optional[int] = None) -> Any:
    """Create a thread-capped CPU-only onnxruntime.InferenceSession, or None if unavailable."""
    cap = resolve_ml_thread_cap() if max_threads is None else max(1, min(16, int(max_threads)))
    try:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = cap
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        return ort.InferenceSession(
            model_path,
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
    except Exception:
        return None
