"""Thread-safe bounded LRU (+ optional TTL) cache helpers."""

from __future__ import annotations

from collections import OrderedDict
import threading
import time
from typing import Any, Callable, Generic, Iterator, Optional, TypeVar

K = TypeVar("K")
V = TypeVar("V")


class BoundedTTLCache(Generic[K, V]):
    """Drop-in dict-like bounded LRU cache with optional per-entry TTL."""

    def __init__(self, maxsize: int = 256, ttl_seconds: Optional[float] = None) -> None:
        if maxsize <= 0:
            raise ValueError("maxsize must be positive")
        self.maxsize = int(maxsize)
        self.ttl_seconds = float(ttl_seconds) if ttl_seconds is not None else None
        self._lock = threading.RLock()
        self._data: OrderedDict[K, tuple[Optional[float], V]] = OrderedDict()

    def _is_expired(self, expires_at: Optional[float], now: float) -> bool:
        return expires_at is not None and now >= expires_at

    def _evict_expired_locked(self, now: float) -> None:
        expired = [k for k, (exp, _) in self._data.items() if self._is_expired(exp, now)]
        for k in expired:
            self._data.pop(k, None)

    def get(self, key: K, default: Any = None) -> Any:
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return default
            exp, val = entry
            if self._is_expired(exp, now):
                self._data.pop(key, None)
                return default
            self._data.move_to_end(key)
            return val

    def set(self, key: K, value: V, ttl_seconds: Optional[float] = None) -> None:
        ttl = self.ttl_seconds if ttl_seconds is None else float(ttl_seconds)
        now = time.monotonic()
        expires_at = (now + ttl) if (ttl is not None and ttl > 0) else None
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
            self._data[key] = (expires_at, value)
            if len(self._data) > self.maxsize:
                self._evict_expired_locked(now)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)

    def __getitem__(self, key: K) -> V:
        sentinel = object()
        val = self.get(key, sentinel)
        if val is sentinel:
            raise KeyError(key)
        return val

    def __setitem__(self, key: K, value: V) -> None:
        self.set(key, value)

    def __delitem__(self, key: K) -> None:
        with self._lock:
            del self._data[key]

    def __contains__(self, key: object) -> bool:
        sentinel = object()
        return self.get(key, sentinel) is not sentinel  # type: ignore[arg-type]

    def pop(self, key: K, default: Any = None) -> Any:
        now = time.monotonic()
        with self._lock:
            entry = self._data.pop(key, None)
            if entry is None:
                return default
            exp, val = entry
            if self._is_expired(exp, now):
                return default
            return val

    def setdefault(self, key: K, default: V) -> V:
        sentinel = object()
        with self._lock:
            existing = self.get(key, sentinel)
            if existing is not sentinel:
                return existing
            self.set(key, default)
            return default

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        now = time.monotonic()
        with self._lock:
            self._evict_expired_locked(now)
            return len(self._data)

    def __iter__(self) -> Iterator[K]:
        now = time.monotonic()
        with self._lock:
            self._evict_expired_locked(now)
            return iter(list(self._data.keys()))

    def get_or_compute(self, key: K, factory: Callable[[], V], ttl_seconds: Optional[float] = None) -> V:
        sentinel = object()
        cached = self.get(key, sentinel)
        if cached is not sentinel:
            return cached
        val = factory()
        self.set(key, val, ttl_seconds=ttl_seconds)
        return val
