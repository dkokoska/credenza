#!/usr/bin/env python3
"""Cross-platform Standalone Briefcase export & verification helper.

Usage:
    python tools/release_briefcase.py --out /home/david/briefcase --reuse-node-modules
    python tools/release_briefcase.py --out /home/david/briefcase --in-place-clone --reuse-node-modules
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parent.parent


def _venv_bin(name: str) -> Path:
    if sys.platform == "win32":
        return REPO_ROOT / "backend" / ".venv" / "Scripts" / f"{name}.exe"
    return REPO_ROOT / "backend" / ".venv" / "bin" / name


def _npm_cmd() -> str:
    return "npm.cmd" if sys.platform == "win32" else "npm"


def _run(
    args: list[str],
    *,
    cwd: Path = REPO_ROOT,
    env: dict[str, str] | None = None,
    check: bool = True,
    capture: bool = False,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd),
        env=env,
        check=check,
        text=True,
        capture_output=capture,
    )


def _remove_path(path: Path) -> None:
    if path.is_symlink():
        path.unlink()
    elif path.is_dir():
        if sys.platform == "win32" and (path.stat().st_file_attributes & 0x400):
            os.rmdir(path)
        else:
            shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def _unlink_node_modules(link_path: Path) -> None:
    if link_path.is_symlink():
        link_path.unlink()
    elif link_path.exists() and sys.platform == "win32":
        try:
            if link_path.stat().st_file_attributes & 0x400:
                os.rmdir(link_path)
        except OSError:
            pass


def _link_node_modules(target: Path, link_path: Path) -> None:
    if sys.platform == "win32":
        _run(["cmd", "/c", "mklink", "/J", str(link_path), str(target)], check=True)
    else:
        link_path.symlink_to(target, target_is_directory=True)


def main() -> int:
    default_out = str(Path(tempfile.gettempdir()) / "briefcase-standalone-release-stage")
    parser = argparse.ArgumentParser(description="Export and verify Standalone Briefcase.")
    parser.add_argument("--out", default=default_out, help=f"Target directory (default: {default_out})")
    parser.add_argument(
        "--in-place-clone",
        action="store_true",
        help="Preserve .git inside --out by removing only non-.git entries before export.",
    )
    parser.add_argument(
        "--reuse-node-modules",
        action="store_true",
        help="Symlink (POSIX) / junction (Windows) repo frontend/node_modules during build verification.",
    )
    parser.add_argument("--skip-pytest", action="store_true", help="Skip pytest in exported backend.")
    parser.add_argument("--skip-frontend-build", action="store_true", help="Skip frontend builds.")
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    venv_python = _venv_bin("python")
    venv_pytest = _venv_bin("pytest")
    if not venv_python.exists():
        raise RuntimeError(f"Expected repo Python venv at {venv_python}")

    print(f"=== Step 1: Exporting Standalone Briefcase -> {out_dir} ===")
    sync_script = REPO_ROOT / "tools" / "sync_briefcase_public.py"
    if args.in_place_clone:
        if not (out_dir / ".git").exists():
            raise RuntimeError(f"--in-place-clone requires an existing git clone at {out_dir}")
        for child in out_dir.iterdir():
            if child.name == ".git":
                continue
            _remove_path(child)
        _run([str(venv_python), str(sync_script), "--out", str(out_dir)])
    else:
        _run([str(venv_python), str(sync_script), "--out", str(out_dir), "--clean"])

    file_count = sum(1 for p in out_dir.rglob("*") if p.is_file() and ".git" not in p.parts)

    pytest_status = "SKIPPED"
    if not args.skip_pytest:
        print("=== Step 2: Running pytest inside exported backend ===")
        exp_backend = out_dir / "backend"
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            res = _run([str(venv_pytest), "-v"], cwd=exp_backend, env=env, capture=True)
            for line in res.stdout.splitlines()[-5:]:
                print(line)
            pytest_status = "PASSED"
        finally:
            pytest_cache = exp_backend / ".pytest_cache"
            if pytest_cache.exists():
                shutil.rmtree(pytest_cache, ignore_errors=True)

    build_status = "SKIPPED"
    if not args.skip_frontend_build:
        print("=== Step 3: Building frontend inside exported tree ===")
        exp_fe = out_dir / "frontend"
        exp_nm = exp_fe / "node_modules"
        created_link = False
        try:
            if args.reuse_node_modules and not (exp_nm.exists() or exp_nm.is_symlink()):
                repo_nm = REPO_ROOT / "frontend" / "node_modules"
                if not repo_nm.exists():
                    raise RuntimeError(f"Repo node_modules not found at {repo_nm}")
                _link_node_modules(repo_nm, exp_nm)
                created_link = True

            if not (exp_nm.exists() or exp_nm.is_symlink()):
                _run([_npm_cmd(), "ci"], cwd=exp_fe)

            _run([_npm_cmd(), "run", "build"], cwd=exp_fe)
            _run([_npm_cmd(), "run", "build:demo"], cwd=exp_fe)
            build_status = "PASSED"
        finally:
            if created_link:
                _unlink_node_modules(exp_nm)
            for dist_name in ("dist-briefcase", "dist-briefcase-demo", "dist", "dist-demo"):
                dist_dir = exp_fe / dist_name
                if dist_dir.exists():
                    shutil.rmtree(dist_dir, ignore_errors=True)

    print("")
    print("=== Standalone Briefcase Export Summary ===")
    print(f"  Output dir : {out_dir}")
    print(f"  Files      : {file_count}")
    print(f"  Pytest     : {pytest_status}")
    print(f"  FE Builds  : {build_status}")
    print("Approval-gated push commands (NOT executed):")
    print(f"  git -C {out_dir} push origin main")
    print(f"  git -C {out_dir} push origin vX.Y.Z")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
