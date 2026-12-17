from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import time

from bim_ai_studio.config import StudioConfig


@dataclass(slots=True)
class ConversionResult:
    success: bool
    source_dwg: str
    output_dxf: str
    cached: bool
    elapsed_sec: float
    message: str


def _file_fingerprint(path: Path) -> str:
    st = path.stat()
    raw = f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def convert_dwg_to_dxf(
    dwg_path: str | Path,
    output_dxf_path: str | Path | None = None,
    *,
    accoreconsole_path: str | Path | None = None,
    dxf_version: str = "2018",
    timeout_sec: int = 180,
    use_cache: bool = True,
    config: StudioConfig | None = None,
) -> ConversionResult:
    """Convert a DWG file to DXF 2018 ASCII headlessly using AutoCAD Core Console."""
    cfg = config or StudioConfig()
    src = Path(dwg_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Source DWG does not exist: {src}")

    if output_dxf_path is None:
        fp = _file_fingerprint(src)
        cache_dir = cfg.cache_dir / "dxf"
        cache_dir.mkdir(parents=True, exist_ok=True)
        out = cache_dir / f"{src.stem}_{fp}.dxf"
    else:
        out = Path(output_dxf_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)

    if use_cache and out.exists() and out.stat().st_size > 1024:
        return ConversionResult(
            success=True,
            source_dwg=str(src),
            output_dxf=str(out),
            cached=True,
            elapsed_sec=0.0,
            message="Reused cached DXF output.",
        )

    acad_exe = Path(accoreconsole_path) if accoreconsole_path else cfg.accoreconsole_path
    oda_exe = cfg.oda_converter_path
    if (acad_exe is None or not acad_exe.exists()) and (oda_exe is not None and oda_exe.exists()):
        import shutil
        import tempfile

        t0 = time.perf_counter()
        with tempfile.TemporaryDirectory() as tmp_in, tempfile.TemporaryDirectory() as tmp_out:
            shutil.copy2(src, Path(tmp_in) / src.name)
            proc = subprocess.run(
                [str(oda_exe), tmp_in, tmp_out, f"ACAD{dxf_version}", "DXF", "0", "1", src.name],
                capture_output=True,
                timeout=timeout_sec,
                check=False,
            )
            gen = Path(tmp_out) / f"{src.stem}.dxf"
            elapsed = time.perf_counter() - t0
            if gen.exists() and gen.stat().st_size > 0:
                shutil.move(str(gen), str(out))
                return ConversionResult(
                    success=True,
                    source_dwg=str(src),
                    output_dxf=str(out),
                    cached=False,
                    elapsed_sec=round(elapsed, 2),
                    message=f"Converted via ODAFileConverter (exit={proc.returncode}).",
                )
            return ConversionResult(
                success=False,
                source_dwg=str(src),
                output_dxf=str(out),
                cached=False,
                elapsed_sec=round(elapsed, 2),
                message=f"ODAFileConverter failed (exit={proc.returncode}).",
            )

    if acad_exe is None or not acad_exe.exists():
        return ConversionResult(
            success=False,
            source_dwg=str(src),
            output_dxf=str(out),
            cached=False,
            elapsed_sec=0.0,
            message="Neither accoreconsole.exe nor ODAFileConverter.exe found; set BIM_AI_ACCORECONSOLE or BIM_AI_ODA_CONVERTER.",
        )

    if out.exists():
        out.unlink()

    scr_path = out.with_suffix(".scr")
    # Write ASCII script for AutoCAD Core Console: DXFOUT -> Version 2018 -> Precision 16 -> QUIT Y
    scr_content = f'_.DXFOUT\r\n"{out}"\r\n_Version\r\n{dxf_version}\r\n16\r\n_.QUIT\r\n_Y\r\n'
    scr_path.write_bytes(scr_content.encode("mbcs", errors="replace"))

    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [str(acad_exe), "/i", str(src), "/s", str(scr_path)],
            capture_output=True,
            timeout=timeout_sec,
            check=False,
        )
        elapsed = time.perf_counter() - t0
    except subprocess.TimeoutExpired:
        elapsed = time.perf_counter() - t0
        return ConversionResult(
            success=False,
            source_dwg=str(src),
            output_dxf=str(out),
            cached=False,
            elapsed_sec=round(elapsed, 2),
            message=f"accoreconsole timed out after {timeout_sec}s.",
        )

    if out.exists() and out.stat().st_size > 0:
        return ConversionResult(
            success=True,
            source_dwg=str(src),
            output_dxf=str(out),
            cached=False,
            elapsed_sec=round(elapsed, 2),
            message=f"Converted via accoreconsole (exit={proc.returncode}).",
        )

    stderr_tail = proc.stderr.decode("gbk", errors="replace")[-400:]
    stdout_tail = proc.stdout.decode("gbk", errors="replace")[-400:]
    return ConversionResult(
        success=False,
        source_dwg=str(src),
        output_dxf=str(out),
        cached=False,
        elapsed_sec=round(elapsed, 2),
        message=f"accoreconsole failed (exit={proc.returncode}): {stderr_tail or stdout_tail}",
    )
