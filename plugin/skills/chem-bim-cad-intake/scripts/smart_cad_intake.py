#!/usr/bin/env python3
"""Dual-engine CAD intake wrapper for chemical-plant-bim.

Tier 1 (Primary): maiyulao-cad.exe (pure-Rust native DWG/DXF parser, zero AutoCAD needed).
  - Auto-discovers any existing local maiyulao-cad.exe first (env / config / PATH / common folders).
  - If missing locally, auto-downloads the official Windows release zip from GitHub Releases
    into <repo_root>/tools/maiyulao-cad/ and invokes it immediately.
Tier 2 (Auto-Fallback): AutoCAD/ODA DWG->DXF + streaming DXF parser (stream_dxf_inspect.py)
  triggered automatically when a drawing hits RESOURCE_LIMIT / ExpansionBudgetExceeded
  (e.g. huge process master drawings with MINSERT/nested-block bombs) or when explicit
  color-3 (green) sheet-metal chute extraction is requested.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPT_DIR.parents[2]
MAIYULAO_API_LATEST = "https://api.github.com/repos/daugf2527/maiyulao-cad/releases/latest"
MAIYULAO_FALLBACK_ZIP = (
    "https://github.com/daugf2527/maiyulao-cad/releases/download/"
    "v11.4.0/maiyulao-cad-v11.4.0-windows-x86_64.zip"
)

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))


def _load_platform_config() -> dict:
    cfg_file = PLUGIN_ROOT / "platform_root.json"
    if cfg_file.exists():
        try:
            return json.loads(cfg_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    repo_root = Path(os.environ.get("BIM_AI_PLATFORM_ROOT") or PLUGIN_ROOT.parent)
    return {
        "repo_root": str(repo_root),
        "engine_src": str(repo_root / "engine" / "src"),
        "maiyulao_cad_exe": str(repo_root / "tools" / "maiyulao-cad" / "maiyulao-cad.exe"),
    }


def _discover_local_maiyulao(cfg: dict) -> Path | None:
    home = Path.home()
    local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
    repo_root = Path(cfg.get("repo_root") or PLUGIN_ROOT.parent)

    cands: list[str] = [
        os.environ.get("BIM_AI_MAIYULAO_EXE", ""),
        cfg.get("maiyulao_cad_exe", ""),
        str(repo_root / "tools" / "maiyulao-cad" / "maiyulao-cad.exe"),
        str(PLUGIN_ROOT.parent / "tools" / "maiyulao-cad" / "maiyulao-cad.exe"),
        shutil.which("maiyulao-cad") or "",
        shutil.which("maiyulao-cad.exe") or "",
        str(local_app / "maiyulao-cad" / "maiyulao-cad.exe"),
        str(home / "Desktop" / "diaoyulao" / "maiyulao-cad.exe"),
        str(home / "Desktop" / "maiyulao-cad" / "maiyulao-cad.exe"),
    ]
    for folder in (home / "Desktop", home / "Downloads"):
        if folder.is_dir():
            for sub in folder.glob("*maiyulao*"):
                cand = sub / "maiyulao-cad.exe" if sub.is_dir() else sub
                cands.append(str(cand))

    for c in cands:
        if c and Path(c).is_file():
            return Path(c).resolve()
    return None


def _auto_download_maiyulao(cfg: dict) -> tuple[Path | None, str | None]:
    repo_root = Path(cfg.get("repo_root") or PLUGIN_ROOT.parent)
    dst_dir = repo_root / "tools" / "maiyulao-cad"
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst_exe = dst_dir / "maiyulao-cad.exe"

    download_url = MAIYULAO_FALLBACK_ZIP
    try:
        req = urllib.request.Request(
            MAIYULAO_API_LATEST,
            headers={"User-Agent": "chemical-plant-bim/1.1"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            meta = json.loads(resp.read().decode("utf-8", errors="replace"))
        for asset in meta.get("assets", []):
            name = str(asset.get("name", "")).lower()
            if name.endswith("-windows-x86_64.zip") and "win7" not in name:
                download_url = asset["browser_download_url"]
                break
    except Exception:
        pass

    try:
        req = urllib.request.Request(download_url, headers={"User-Agent": "chemical-plant-bim/1.1"})
        with urllib.request.urlopen(req, timeout=180) as resp:
            raw = resp.read()
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            exe_member = next(
                (n for n in zf.namelist() if n.lower().endswith("maiyulao-cad.exe")),
                None,
            )
            if not exe_member:
                return None, f"maiyulao-cad.exe not found inside {download_url}"
            dst_exe.write_bytes(zf.read(exe_member))
            lic_member = next((n for n in zf.namelist() if Path(n).name.upper() == "LICENSE"), None)
            if lic_member:
                (dst_dir / "LICENSE").write_bytes(zf.read(lic_member))
        return dst_exe.resolve(), None
    except Exception as exc:
        return None, f"Auto-download failed ({download_url}): {exc}"


def _resolve_maiyulao_exe(cfg: dict, auto_download: bool = True) -> tuple[Path | None, str | None]:
    found = _discover_local_maiyulao(cfg)
    if found:
        return found, None
    if not auto_download:
        return None, "maiyulao-cad.exe not found locally (--no-auto-download set)"
    return _auto_download_maiyulao(cfg)


def _run_maiyulao(exe: Path, args: list[str], timeout: int = 180) -> tuple[bool, dict | None, str, float]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, None, f"TIMEOUT after {timeout}s", round(time.perf_counter() - t0, 2)
    except Exception as exc:
        return False, None, f"EXEC_ERROR: {exc}", round(time.perf_counter() - t0, 2)

    elapsed = round(time.perf_counter() - t0, 2)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    combined = f"{err}\n{out}".strip()

    if proc.returncode != 0:
        return False, None, combined[:600] or f"exit_code={proc.returncode}", elapsed

    if not out:
        return True, {}, "", elapsed

    try:
        parsed = json.loads(out)
        return True, parsed, "", elapsed
    except json.JSONDecodeError:
        idx = out.find("{")
        if idx != -1:
            try:
                parsed = json.loads(out[idx:])
                return True, parsed, "", elapsed
            except json.JSONDecodeError:
                pass
        return True, {"raw_stdout": out[:4000]}, "", elapsed


def _ensure_dxf(target: Path, dxf_fallback: Path | None, cache_dir: Path, cfg: dict) -> Path:
    if dxf_fallback and dxf_fallback.is_file():
        return dxf_fallback.resolve()
    if target.suffix.lower() == ".dxf" and target.is_file():
        return target.resolve()

    engine_src = cfg.get("engine_src")
    if engine_src and Path(engine_src).is_dir() and engine_src not in sys.path:
        sys.path.insert(0, engine_src)

    from bim_ai_studio.cad.converter import convert_dwg_to_dxf  # type: ignore

    cache_dir.mkdir(parents=True, exist_ok=True)
    dxf_out = convert_dwg_to_dxf(target, cache_dir)
    return Path(dxf_out).resolve()


def _tier2_stream_inspect(
    target: Path,
    tags_regex: str,
    dxf_fallback: Path | None,
    cache_dir: Path,
    cfg: dict,
    reason: str,
) -> dict:
    import stream_dxf_inspect

    t0 = time.perf_counter()
    dxf_path = _ensure_dxf(target, dxf_fallback, cache_dir, cfg)
    res = stream_dxf_inspect.inspect_dxf_stream(dxf_path, tags_regex)
    elapsed = round(time.perf_counter() - t0, 2)
    return {
        "engine_used": "tier2-stream-dxf-fallback",
        "fallback_reason": reason,
        "elapsed_s": elapsed,
        "source_file": str(target),
        "dxf_path": str(dxf_path),
        "data": res,
    }


def _emit(payload: dict, out_path: Path | None, compact_summary: dict | None = None) -> None:
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    to_print = compact_summary if compact_summary is not None else payload
    if out_path:
        to_print = {**to_print, "out_json": str(out_path)}
    print(json.dumps(to_print, ensure_ascii=False, indent=2))


def _summarize_maiyulao_inspect(data: dict) -> dict:
    ins = data.get("inspect") if isinstance(data.get("inspect"), dict) else data
    layers = ins.get("layers_counts") or {}
    top_layers = dict(sorted(layers.items(), key=lambda kv: kv[1], reverse=True)[:20]) if isinstance(layers, dict) else {}
    texts = ins.get("texts") or []
    return {
        "probe": ins.get("probe"),
        "active_layout": ins.get("active_layout"),
        "visible_entities": ins.get("visible_entities"),
        "entity_types": ins.get("entity_types"),
        "top_layers": top_layers,
        "aci_counts": ins.get("aci_counts"),
        "texts_count": len(texts) if isinstance(texts, list) else None,
        "texts_sample": [t.get("text") for t in texts[:20] if isinstance(t, dict)] if isinstance(texts, list) else [],
        "frames_count": len(ins.get("frames") or []) if isinstance(ins.get("frames"), list) else None,
    }


def cmd_inspect(args: argparse.Namespace, cfg: dict, exe: Path | None, dl_err: str | None) -> int:
    target = args.file.resolve()
    if not target.is_file():
        print(json.dumps({"error": f"File not found: {target}"}, ensure_ascii=False))
        return 2

    reason = dl_err or "maiyulao-cad.exe not found"
    if exe and not args.force_tier2:
        ok, data, err, elapsed = _run_maiyulao(exe, ["inspect", str(target), "--json"], timeout=args.timeout)
        if ok and data is not None:
            payload: dict = {
                "engine_used": "maiyulao-cad",
                "maiyulao_exe": str(exe),
                "elapsed_s": elapsed,
                "source_file": str(target),
                "data": data,
            }
            summary: dict = {
                "engine_used": "maiyulao-cad",
                "maiyulao_exe": str(exe),
                "elapsed_s": elapsed,
                "source_file": str(target),
                "summary": _summarize_maiyulao_inspect(data),
            }
            if args.tags_regex:
                q_ok, q_data, q_err, q_elapsed = _run_maiyulao(
                    exe, ["query", str(target), "--regex", args.tags_regex, "--json"], timeout=args.timeout
                )
                payload["tag_query"] = {
                    "ok": q_ok,
                    "elapsed_s": q_elapsed,
                    "data": q_data if q_ok else None,
                    "error": None if q_ok else q_err,
                }
                hits = (q_data or {}).get("hits") or (q_data or {}).get("entities") or [] if isinstance(q_data, dict) else []
                summary["tag_query"] = {
                    "ok": q_ok,
                    "elapsed_s": q_elapsed,
                    "hit_count": len(hits),
                    "sample": hits[:15],
                    "error": None if q_ok else q_err,
                }
            _emit(payload, args.out, compact_summary=summary)
            return 0
        reason = err

    fallback_res = _tier2_stream_inspect(
        target=target,
        tags_regex=args.tags_regex or r"\b[A-Z]{1,3}[-_]?\d{3,5}[A-Z]?\b",
        dxf_fallback=args.dxf_fallback,
        cache_dir=args.cache_dir,
        cfg=cfg,
        reason=reason,
    )
    d = fallback_res["data"]
    summary = {
        "engine_used": fallback_res["engine_used"],
        "fallback_reason": fallback_res["fallback_reason"],
        "elapsed_s": fallback_res["elapsed_s"],
        "dxf_path": fallback_res["dxf_path"],
        "size_mb": d["size_mb"],
        "entity_counts": d["entity_counts"],
        "green_col3_entity_layers": d["green_col3_entity_layers"],
        "unique_matched_tags_count": len(d["unique_matched_tags"]),
        "unique_matched_tags_sample": d["unique_matched_tags"][:40],
    }
    _emit(fallback_res, args.out, compact_summary=summary)
    return 0


def cmd_query(args: argparse.Namespace, cfg: dict, exe: Path | None, dl_err: str | None) -> int:
    target = args.file.resolve()
    if not target.is_file():
        print(json.dumps({"error": f"File not found: {target}"}, ensure_ascii=False))
        return 2

    reason = dl_err or "maiyulao-cad.exe not found"
    if exe and not args.force_tier2:
        ok, data, err, elapsed = _run_maiyulao(
            exe, ["query", str(target), "--regex", args.regex, "--json"], timeout=args.timeout
        )
        if ok and data is not None:
            payload = {
                "engine_used": "maiyulao-cad",
                "maiyulao_exe": str(exe),
                "elapsed_s": elapsed,
                "source_file": str(target),
                "regex": args.regex,
                "data": data,
            }
            _emit(payload, args.out)
            return 0
        reason = err

    fallback_res = _tier2_stream_inspect(
        target=target,
        tags_regex=args.regex,
        dxf_fallback=args.dxf_fallback,
        cache_dir=args.cache_dir,
        cfg=cfg,
        reason=reason,
    )
    d = fallback_res["data"]
    summary = {
        "engine_used": fallback_res["engine_used"],
        "fallback_reason": fallback_res["fallback_reason"],
        "elapsed_s": fallback_res["elapsed_s"],
        "regex": args.regex,
        "unique_matched_tags_count": len(d["unique_matched_tags"]),
        "tag_locations_sample": dict(list(d["tag_locations"].items())[:30]),
    }
    _emit(fallback_res, args.out, compact_summary=summary)
    return 0


def cmd_audit_aec(args: argparse.Namespace, _cfg: dict, exe: Path | None, dl_err: str | None) -> int:
    if not exe:
        print(json.dumps({"error": dl_err or "maiyulao-cad.exe unavailable; audit-aec requires Tier 1."}, ensure_ascii=False))
        return 1
    target = args.file.resolve()
    ok, data, err, elapsed = _run_maiyulao(
        exe, ["audit", str(target), "--domain", "aec", "--with-axes", "--json"], timeout=args.timeout
    )
    payload = {
        "engine_used": "maiyulao-cad",
        "maiyulao_exe": str(exe),
        "ok": ok,
        "elapsed_s": elapsed,
        "source_file": str(target),
        "data": data if ok else None,
        "error": None if ok else err,
    }
    _emit(payload, args.out)
    return 0 if ok else 1


def cmd_split_frames(args: argparse.Namespace, _cfg: dict, exe: Path | None, dl_err: str | None) -> int:
    if not exe:
        print(json.dumps({"error": dl_err or "maiyulao-cad.exe unavailable; split-frames requires Tier 1."}, ensure_ascii=False))
        return 1
    target = args.file.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    ok, data, err, elapsed = _run_maiyulao(
        exe,
        [
            "render",
            str(target),
            "--split-frames",
            "--out-dir",
            str(out_dir),
            "--theme",
            args.theme,
            "--max-px",
            str(args.max_px),
            "--json",
        ],
        timeout=args.timeout,
    )
    payload = {
        "engine_used": "maiyulao-cad",
        "maiyulao_exe": str(exe),
        "ok": ok,
        "elapsed_s": elapsed,
        "source_file": str(target),
        "out_dir": str(out_dir),
        "data": data if ok else None,
        "error": None if ok else err,
    }
    _emit(payload, args.out)
    return 0 if ok else 1


def cmd_diff(args: argparse.Namespace, _cfg: dict, exe: Path | None, dl_err: str | None) -> int:
    if not exe:
        print(json.dumps({"error": dl_err or "maiyulao-cad.exe unavailable; diff requires Tier 1."}, ensure_ascii=False))
        return 1
    old_f = args.old_file.resolve()
    new_f = args.new_file.resolve()
    cmd = ["diff", str(old_f), str(new_f), "--json"]
    if args.out_pdf:
        args.out_pdf.parent.mkdir(parents=True, exist_ok=True)
        cmd.extend(["--out-pdf", str(args.out_pdf.resolve())])
    ok, data, err, elapsed = _run_maiyulao(exe, cmd, timeout=args.timeout)
    payload = {
        "engine_used": "maiyulao-cad",
        "maiyulao_exe": str(exe),
        "ok": ok,
        "elapsed_s": elapsed,
        "old_file": str(old_f),
        "new_file": str(new_f),
        "data": data if ok else None,
        "error": None if ok else err,
    }
    _emit(payload, args.out)
    return 0 if ok else 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Dual-engine CAD reader: maiyulao-cad (Tier 1, local-first + auto-download) + streaming DXF fallback (Tier 2)."
    )
    parser.add_argument("--no-auto-download", action="store_true", help="Do not auto-download maiyulao-cad.exe if absent locally")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="Inspect DWG/DXF metadata, frames, layers (auto-fallback to Tier 2).")
    p_ins.add_argument("file", type=Path)
    p_ins.add_argument("--tags-regex", default=None, help="Optional regex to extract equipment/section tags")
    p_ins.add_argument("--dxf-fallback", type=Path, default=None, help="Pre-converted DXF to use on Tier 2 fallback")
    p_ins.add_argument("--cache-dir", type=Path, default=Path(".cache/dxf"))
    p_ins.add_argument("--force-tier2", action="store_true", help="Skip Tier 1 and run streaming DXF directly (e.g. col=3 green chute audit)")
    p_ins.add_argument("--timeout", type=int, default=180)
    p_ins.add_argument("--out", type=Path, default=None)

    p_qry = sub.add_parser("query", help="Regex search text/annotations in DWG/DXF (auto-fallback to Tier 2).")
    p_qry.add_argument("file", type=Path)
    p_qry.add_argument("--regex", required=True)
    p_qry.add_argument("--dxf-fallback", type=Path, default=None)
    p_qry.add_argument("--cache-dir", type=Path, default=Path(".cache/dxf"))
    p_qry.add_argument("--force-tier2", action="store_true")
    p_qry.add_argument("--timeout", type=int, default=180)
    p_qry.add_argument("--out", type=Path, default=None)

    p_aec = sub.add_parser("audit-aec", help="Run AEC structural/architectural audit (axes, dims, door/window schedule).")
    p_aec.add_argument("file", type=Path)
    p_aec.add_argument("--timeout", type=int, default=240)
    p_aec.add_argument("--out", type=Path, default=None)

    p_spl = sub.add_parser("split-frames", help="Auto-detect title-block frames and render each sheet as JPG.")
    p_spl.add_argument("file", type=Path)
    p_spl.add_argument("--out-dir", type=Path, required=True)
    p_spl.add_argument("--theme", choices=["dark", "light"], default="dark")
    p_spl.add_argument("--max-px", type=int, default=1600)
    p_spl.add_argument("--timeout", type=int, default=300)
    p_spl.add_argument("--out", type=Path, default=None)

    p_dif = sub.add_parser("diff", help="Diff two DWG/DXF drawing revisions.")
    p_dif.add_argument("old_file", type=Path)
    p_dif.add_argument("new_file", type=Path)
    p_dif.add_argument("--out-pdf", type=Path, default=None)
    p_dif.add_argument("--timeout", type=int, default=240)
    p_dif.add_argument("--out", type=Path, default=None)

    args = parser.parse_args()
    cfg = _load_platform_config()
    exe, dl_err = _resolve_maiyulao_exe(cfg, auto_download=not args.no_auto_download)

    dispatch = {
        "inspect": cmd_inspect,
        "query": cmd_query,
        "audit-aec": cmd_audit_aec,
        "split-frames": cmd_split_frames,
        "diff": cmd_diff,
    }
    sys.exit(dispatch[args.cmd](args, cfg, exe, dl_err))


if __name__ == "__main__":
    main()
