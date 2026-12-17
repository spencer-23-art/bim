#!/usr/bin/env python3
"""Check and optionally repair Autodesk Navisworks 2027 ODIS Error 41 & stale .nwc cache."""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
from pathlib import Path

DEFAULT_ODIS_PATH = r"C:\Program Files\Autodesk\AdODIS\V1"


def check_odis() -> dict:
    if platform.system() != "Windows":
        return {"supported": False, "ok": False}
    import winreg

    reg_path = r"SOFTWARE\Autodesk\ODIS"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path) as k:
            val, _ = winreg.QueryValueEx(k, "ODISSDKLocation")
        dll = Path(val) / "Setup" / "ODISSDK.dll"
        return {"ok": dll.exists(), "ODISSDKLocation": val, "dll_path": str(dll), "dll_exists": dll.exists()}
    except FileNotFoundError:
        default_dll = Path(DEFAULT_ODIS_PATH) / "Setup" / "ODISSDK.dll"
        return {
            "ok": False,
            "error": "Missing HKLM\\SOFTWARE\\Autodesk\\ODIS\\ODISSDKLocation (causes Hive Error 41 ODISUnAvailable)",
            "default_dll_exists": default_dll.exists(),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def fix_odis(odis_root: str) -> dict:
    import winreg

    dll = Path(odis_root) / "Setup" / "ODISSDK.dll"
    if not dll.exists():
        return {"fixed": False, "error": f"ODISSDK.dll not found at {dll}; reinstall Autodesk AdODIS."}
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Autodesk\ODIS", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "ODISSDKLocation", 0, winreg.REG_SZ, odis_root)
    return {"fixed": True, "ODISSDKLocation": odis_root, "dll_exists": True}


def main() -> None:
    parser = argparse.ArgumentParser(description="Check/fix Navisworks 2027 ODIS registry and stale .nwc cache.")
    parser.add_argument("--rvt", type=Path, default=None, help="Optional .rvt file to check stale sibling .nwc")
    parser.add_argument("--odis-root", type=str, default=DEFAULT_ODIS_PATH)
    parser.add_argument("--fix", action="store_true", help="Repair registry, delete stale .nwc, and stop stale Roamer.exe")
    args = parser.parse_args()

    st = check_odis()
    nwc_info = {}
    if args.rvt:
        rvt = args.rvt.resolve()
        nwc = rvt.with_suffix(".nwc")
        stale = bool(rvt.exists() and nwc.exists() and nwc.stat().st_mtime < rvt.stat().st_mtime)
        nwc_info = {"rvt_exists": rvt.exists(), "nwc_path": str(nwc), "nwc_exists": nwc.exists(), "nwc_stale": stale}

    actions = []
    if args.fix:
        if not st.get("ok"):
            actions.append({"odis_fix": fix_odis(args.odis_root)})
        if args.rvt and nwc_info.get("nwc_exists") and nwc_info.get("nwc_stale"):
            Path(nwc_info["nwc_path"]).unlink(missing_ok=True)
            actions.append({"deleted_stale_nwc": nwc_info["nwc_path"]})
        if platform.system() == "Windows":
            subprocess.run(["taskkill", "/F", "/IM", "Roamer.exe"], capture_output=True, check=False)
            actions.append({"stopped_roamer": True})
        st = check_odis()

    print(json.dumps({"odis": st, "nwc": nwc_info, "actions": actions}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
