#!/usr/bin/env python3
"""Zero-friction launcher for any text-to-cad / build123d script.

Execution strategy (zero CadQuery / zero .venv-cq needed):
1. If a cached text-to-cad build123d kernel Python exists under `%USERPROFILE%/.cache/cad/base/*/Scripts/python.exe`
   (or `BIM_AI_B123D_PYTHON`), run the script directly with it (fast, works offline, no server needed).
2. Otherwise, auto-start `cad server start` and execute `cad run <script> [args...]` so `text-to-cad`
   initializes its cached kernel automatically on first run.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_b123d_python() -> Path | None:
    env_py = os.environ.get("BIM_AI_B123D_PYTHON", "")
    if env_py and Path(env_py).is_file():
        return Path(env_py)
    cache_base = Path.home() / ".cache" / "cad" / "base"
    if cache_base.is_dir():
        for py in sorted(cache_base.glob("*/Scripts/python.exe"), key=lambda p: p.stat().st_mtime, reverse=True):
            # Confirm build123d package resides in this cached kernel env
            if (py.parent.parent / "Lib" / "site-packages" / "build123d").is_dir():
                return py
    return None


def find_cad_cli() -> Path | None:
    cands = [
        os.environ.get("BIM_AI_CAD_CLI", ""),
        shutil.which("cad") or "",
        str(Path.home() / ".local" / "bin" / "cad.exe"),
    ]
    for c in cands:
        if c and Path(c).is_file():
            return Path(c)
    return None


def run_b123d_script(script_path: Path, script_args: list[str]) -> int:
    py = find_b123d_python()
    if py:
        proc = subprocess.run([str(py), str(script_path), *script_args])
        return proc.returncode

    cad = find_cad_cli()
    if not cad:
        print(
            "ERROR: Neither cached build123d kernel nor `cad` CLI found. "
            "Install text-to-cad via `uv tool install cad` or run `bootstrap.ps1`.",
            file=sys.stderr,
        )
        return 2

    env = os.environ.copy()
    env.setdefault("NO_PROXY", "127.0.0.1,localhost")
    env.setdefault("DO_NOT_TRACK", "1")
    subprocess.run([str(cad), "server", "start"], env=env, check=False)
    proc = subprocess.run([str(cad), "run", str(script_path), *script_args], env=env)
    return proc.returncode


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python run_b123d.py <script.py> [args...]", file=sys.stderr)
        sys.exit(2)
    script = Path(sys.argv[1]).resolve()
    sys.exit(run_b123d_script(script, sys.argv[2:]))


if __name__ == "__main__":
    main()
