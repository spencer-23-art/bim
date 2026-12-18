#!/usr/bin/env python3
"""Environment preflight checker for chemical-plant-bim across machines."""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path


def _find_plugin_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _load_platform_config() -> dict:
    plugin_root = _find_plugin_root()
    cfg_file = plugin_root / "platform_root.json"
    if cfg_file.exists():
        try:
            return json.loads(cfg_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    repo_root = Path(os.environ.get("BIM_AI_PLATFORM_ROOT") or plugin_root.parent)
    return {
        "repo_root": str(repo_root),
        "engine_src": str(repo_root / "engine" / "src"),
        "rfa_library": str(repo_root / "rfa-library"),
        "cq_python": str(repo_root / ".venv-cq" / "Scripts" / "python.exe"),
        "main_python": sys.executable,
        "maiyulao_cad_exe": str(repo_root / "tools" / "maiyulao-cad" / "maiyulao-cad.exe"),
    }


def _check_maiyulao(exe_path: Path) -> dict:
    if not exe_path.is_file():
        return {"ready": False, "path": str(exe_path), "version": None}
    try:
        proc = subprocess.run(
            [str(exe_path), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        ver = (proc.stdout or proc.stderr or "").strip()
        return {"ready": proc.returncode == 0, "path": str(exe_path), "version": ver}
    except Exception as exc:
        return {"ready": False, "path": str(exe_path), "error": str(exc)}


def _check_cad_cli(cad_path: Path | None) -> dict:
    if not cad_path or not cad_path.is_file():
        return {"ready": False, "path": str(cad_path) if cad_path else None, "version": None}
    try:
        proc = subprocess.run(
            [str(cad_path), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        ver = (proc.stdout or proc.stderr or "").strip()
        return {"ready": proc.returncode == 0, "path": str(cad_path), "version": ver}
    except Exception as exc:
        return {"ready": False, "path": str(cad_path), "error": str(exc)}


def _http_get(url: str, timeout: float = 3.0) -> tuple[bool, str]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as resp:
            return True, f"HTTP {resp.status}: {resp.read(400).decode('utf-8', errors='replace')}"
    except Exception as exc:
        return False, str(exc)


def _check_odis_registry() -> dict:
    if platform.system() != "Windows":
        return {"supported": False}
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Autodesk\ODIS") as k:
            loc, _ = winreg.QueryValueEx(k, "ODISSDKLocation")
        dll = Path(loc) / "Setup" / "ODISSDK.dll"
        return {"ok": dll.exists(), "ODISSDKLocation": loc, "dll_exists": dll.exists()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Preflight check for chemical-plant-bim platform.")
    parser.add_argument("--workspace", type=Path, default=Path.cwd(), help="Target project workspace directory")
    args = parser.parse_args()

    cfg = _load_platform_config()
    repo_root = Path(cfg["repo_root"])
    engine_src = Path(cfg.get("engine_src") or (repo_root / "engine" / "src"))
    rfa_dir = Path(cfg.get("rfa_library") or (repo_root / "rfa-library"))
    cq_py = Path(cfg.get("cq_python") or (repo_root / ".venv-cq" / "Scripts" / "python.exe"))
    maiyulao_exe = Path(
        os.environ.get("BIM_AI_MAIYULAO_EXE")
        or cfg.get("maiyulao_cad_exe")
        or (repo_root / "tools" / "maiyulao-cad" / "maiyulao-cad.exe")
    )
    maiyulao_info = _check_maiyulao(maiyulao_exe)
    mcp_cfg_exists = (_find_plugin_root() / "mcp_config.json").is_file()

    cad_cands = [
        os.environ.get("BIM_AI_CAD_CLI", ""),
        cfg.get("cad_cli", ""),
        shutil.which("cad") or "",
        str(Path.home() / ".local" / "bin" / "cad.exe"),
    ]
    cad_found = next((Path(c) for c in cad_cands if c and Path(c).is_file()), None)
    text_to_cad_info = _check_cad_cli(cad_found)

    rfa_files = [p for p in rfa_dir.rglob("*.rfa") if not p.name.lower().endswith(".0001.rfa")] if rfa_dir.exists() else []

    acad_cands = [
        os.environ.get("BIM_AI_ACCORECONSOLE", ""),
        r"C:\Program Files\Autodesk\AutoCAD 2027\accoreconsole.exe",
        r"C:\Program Files\Autodesk\AutoCAD 2026\accoreconsole.exe",
        r"C:\Program Files\Autodesk\AutoCAD 2025\accoreconsole.exe",
        r"C:\软件\AutoCAD 2026\accoreconsole.exe",
    ]
    acad_found = next((p for p in acad_cands if p and Path(p).exists()), None)
    oda_found = next((str(p) for p in Path(r"C:\Program Files\ODA").glob("ODAFileConverter*/ODAFileConverter.exe")), None)

    revit_ok, revit_msg = _http_get("http://127.0.0.1:48890/health")
    web_ok, web_msg = _http_get("http://127.0.0.1:8088/")

    ws = args.workspace.resolve()
    ws_counts = {}
    if ws.exists():
        for ext in ("*.dwg", "*.dxf", "*.nwd", "*.rvt"):
            ws_counts[ext] = len(list(ws.rglob(ext)))

    addin_dir = Path(os.environ.get("APPDATA", "")) / "Autodesk" / "Revit" / "Addins" / "2027" / "BimAiStudio.RevitEngine"
    addin_file = Path(os.environ.get("APPDATA", "")) / "Autodesk" / "Revit" / "Addins" / "2027" / "BimAiStudio.RevitEngine.addin"

    report = {
        "platform": {
            "repo_root": str(repo_root),
            "engine_src_exists": engine_src.exists(),
            "main_python": sys.executable,
            "cq_python": str(cq_py),
            "cq_python_exists": cq_py.exists(),
            "rfa_library_dir": str(rfa_dir),
            "rfa_count": len(rfa_files),
            "git_available": shutil.which("git") is not None,
        },
        "cad_readers": {
            "tier1_maiyulao_cad": {**maiyulao_info, "mcp_config_registered": mcp_cfg_exists},
            "tier2_fallback_converters": {
                "accoreconsole": acad_found,
                "oda_converter": oda_found,
                "ready": bool(acad_found or oda_found),
            },
            "dual_engine_ready": bool(maiyulao_info.get("ready") and (acad_found or oda_found)),
        },
        "text_to_cad": text_to_cad_info,
        "revit_2027": {
            "addin_manifest_exists": addin_file.exists(),
            "addin_dll_exists": (addin_dir / "BimAiStudio.RevitEngine.Addin.dll").exists(),
            "bridge_online": revit_ok,
            "bridge_detail": revit_msg[:300],
        },
        "web_8088": {
            "online": web_ok,
            "detail": web_msg[:120],
        },
        "navisworks_odis": _check_odis_registry(),
        "workspace_scan": {
            "path": str(ws),
            "counts": ws_counts,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
