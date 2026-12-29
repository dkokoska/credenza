"""Focused unit tests for Track A security, GPU probe, cache bounds, and alpha lock caching."""

from __future__ import annotations

import sqlite3
import subprocess

from app.core import alpha_lock, database, gpu_probe
from app.core.cache_utils import BoundedTTLCache
from app.core.metis_agent import _clean_public_web_url


def test_bounded_ttl_cache_evicts_lru_and_supports_setdefault():
    c: BoundedTTLCache[str, int] = BoundedTTLCache(maxsize=2)
    c["a"] = 1
    c["b"] = 2
    assert c.get("a") == 1  # touches "a" so "b" is LRU
    c["c"] = 3
    assert "b" not in c
    assert c["a"] == 1
    assert c["c"] == 3
    assert c.setdefault("d", 4) == 4
    assert len(c) == 2
    assert "a" not in c


def test_gpu_probe_parses_nvidia_smi_without_torch(monkeypatch):
    gpu_probe.reset_gpu_probe_cache()
    monkeypatch.setattr(gpu_probe.shutil, "which", lambda name: "/usr/bin/nvidia-smi")

    calls = 0

    def fake_run(*args, **kwargs):
        nonlocal calls
        calls += 1
        return subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout="NVIDIA GeForce RTX 4090, 24564, 4096, 20468\n",
            stderr="",
        )

    monkeypatch.setattr(gpu_probe.subprocess, "run", fake_run)
    first = gpu_probe.probe_nvidia_gpu()
    second = gpu_probe.probe_nvidia_gpu()
    assert first["available"] is True
    assert first["gpu_name"] == "NVIDIA GeForce RTX 4090"
    assert first["vram_total_gb"] == 23.99
    assert first["vram_free_gb"] == 4.0
    assert second == first
    assert calls == 1  # served from 5s TTL cache
    gpu_probe.reset_gpu_probe_cache()


def test_clean_public_web_url_blocks_private_tailscale_and_metadata():
    assert _clean_public_web_url("http://localhost:8000/api") == ""
    assert _clean_public_web_url("http://127.0.0.1:3000/") == ""
    assert _clean_public_web_url("http://192.168.1.1/admin") == ""
    assert _clean_public_web_url("http://10.0.0.5/status") == ""
    assert _clean_public_web_url("http://100.79.87.87:8440/") == ""
    assert _clean_public_web_url("http://169.254.169.254/latest/meta-data/") == ""
    assert _clean_public_web_url("file:///etc/passwd") == ""
    assert _clean_public_web_url("https://example.com/article") == "https://example.com/article"


def test_alpha_lock_record_cache_invalidates_on_save(tmp_path, monkeypatch):
    db_file = tmp_path / "alpha_cache_test.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    alpha_lock.reset_alpha_lock_runtime_state()

    conn = sqlite3.connect(str(db_file))
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.commit()
    try:
        rec0 = alpha_lock.get_alpha_lock_record(conn)
        assert rec0["enabled"] is False

        # Warm fast path reports unlocked without opening a second connection
        assert alpha_lock.is_alpha_unlocked_fast(None, client_host="100.79.87.1") is True

        # Setting PIN updates DB and refreshes cache immediately
        alpha_lock.set_alpha_pin(conn, "1234", bypass_localhost=False)
        assert alpha_lock.get_alpha_lock_record(conn)["enabled"] is True
        assert alpha_lock.is_alpha_unlocked_fast(None, client_host="100.79.87.1") is False

        # Disabling PIN refreshes cache back to unlocked
        alpha_lock.disable_alpha_pin(conn)
        assert alpha_lock.is_alpha_unlocked_fast(None, client_host="100.79.87.1") is True
    finally:
        conn.close()
        alpha_lock.reset_alpha_lock_runtime_state()
