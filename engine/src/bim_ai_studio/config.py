from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import os


PROJECT_ROOT = Path(os.environ.get("BIM_AI_ENGINE_ROOT") or Path(__file__).resolve().parents[2])
PLATFORM_ROOT = Path(os.environ.get("BIM_AI_PLATFORM_ROOT") or PROJECT_ROOT.parent)
WORKSPACE_DRAWINGS_DIR = Path(os.environ.get("BIM_AI_DRAWINGS_DIR") or Path.cwd())


def _first_existing(candidates: list[Path]) -> Path | None:
    for p in candidates:
        if p.exists():
            return p
    return None


@dataclass(slots=True)
class StudioConfig:
    """Central runtime configuration for BIM AI Studio."""

    project_root: Path = PROJECT_ROOT
    platform_root: Path = PLATFORM_ROOT
    drawings_dir: Path = WORKSPACE_DRAWINGS_DIR
    output_dir: Path = field(default_factory=lambda: Path(os.environ.get("BIM_AI_OUTPUT_DIR") or (Path.cwd() / "output")))
    rfa_library_dir: Path = field(default_factory=lambda: Path(os.environ.get("BIM_AI_RFA_LIB") or (PLATFORM_ROOT / "rfa-library")))
    cache_dir: Path = field(default_factory=lambda: Path(os.environ.get("BIM_AI_CACHE_DIR") or (Path.cwd() / ".cache")))
    rules_path: Path = field(default_factory=lambda: PROJECT_ROOT / "rules" / "cn_structural_rules.json")
    revit_bridge_url: str = field(
        default_factory=lambda: os.environ.get("BIM_AI_REVIT_BRIDGE_URL", "http://127.0.0.1:48890")
    )
    accoreconsole_path: Path | None = None
    oda_converter_path: Path | None = None
    cq_python_path: Path | None = None
    revit_exe_path: Path | None = None
    revit_template_path: Path | None = None
    revit_concrete_column_rfa: Path | None = None
    revit_concrete_beam_rfa: Path | None = None
    revit_steel_column_rfa: Path | None = None
    coord_tolerance_mm: float = 2.0
    dimension_tolerance_mm: float = 1.0

    def __post_init__(self) -> None:
        if self.accoreconsole_path is None:
            env_acad = os.environ.get("BIM_AI_ACCORECONSOLE")
            cands = ([Path(env_acad)] if env_acad else []) + [
                Path(r"C:\Program Files\Autodesk\AutoCAD 2027\accoreconsole.exe"),
                Path(r"C:\Program Files\Autodesk\AutoCAD 2026\accoreconsole.exe"),
                Path(r"C:\Program Files\Autodesk\AutoCAD 2025\accoreconsole.exe"),
                Path(r"C:\Program Files\Autodesk\AutoCAD 2024\accoreconsole.exe"),
                Path(r"C:\软件\AutoCAD 2026\accoreconsole.exe"),
            ]
            self.accoreconsole_path = _first_existing(cands)

        if self.oda_converter_path is None:
            env_oda = os.environ.get("BIM_AI_ODA_CONVERTER")
            oda_cands = ([Path(env_oda)] if env_oda else []) + list(
                Path(r"C:\Program Files\ODA").glob("ODAFileConverter*/ODAFileConverter.exe")
            )
            self.oda_converter_path = _first_existing(oda_cands)

        if self.cq_python_path is None:
            env_cq = os.environ.get("BIM_AI_CQ_PYTHON")
            cq_cands = ([Path(env_cq)] if env_cq else []) + [
                self.platform_root / ".venv-cq" / "Scripts" / "python.exe",
                self.project_root / ".venv-cq" / "Scripts" / "python.exe",
            ]
            self.cq_python_path = _first_existing(cq_cands)

        if self.revit_exe_path is None:
            env_rev = os.environ.get("BIM_AI_REVIT_EXE")
            self.revit_exe_path = _first_existing(
                ([Path(env_rev)] if env_rev else [])
                + [
                    Path(r"C:\Program Files\Autodesk\Revit 2027\Revit.exe"),
                    Path(r"C:\Program Files\Autodesk\Revit 2026\Revit.exe"),
                    Path(r"C:\软件\revit\Revit 2027\Revit.exe"),
                ]
            )

        if self.revit_template_path is None:
            env_tpl = os.environ.get("BIM_AI_REVIT_TEMPLATE")
            self.revit_template_path = _first_existing(
                ([Path(env_tpl)] if env_tpl else [])
                + [
                    Path(r"C:\ProgramData\Autodesk\RVT 2027\Templates\Chinese\Structural Analysis-DefaultCHSCHS.rte"),
                    Path(r"C:\ProgramData\Autodesk\RVT 2027\Templates\English\Structural Analysis-DefaultMetric.rte"),
                    Path(r"C:\软件\revit\Templates\Chinese\Structural Analysis-DefaultCHSCHS.rte"),
                    Path(r"C:\软件\revit\Templates\English\Structural Analysis-DefaultMetric.rte"),
                ]
            )

        if self.revit_concrete_column_rfa is None:
            self.revit_concrete_column_rfa = _first_existing(
                [
                    Path(
                        r"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Structural Columns\Concrete\M_Concrete-Rectangular-Column.rfa"
                    )
                ]
            )

        if self.revit_concrete_beam_rfa is None:
            self.revit_concrete_beam_rfa = _first_existing(
                [
                    Path(
                        r"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Structural Framing\Concrete\M_Concrete-Rectangular Beam.rfa"
                    )
                ]
            )

        if self.revit_steel_column_rfa is None:
            self.revit_steel_column_rfa = _first_existing(
                [
                    Path(
                        r"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Structural Columns\Steel\M_WWF-Welded Wide Flange-Column.rfa"
                    )
                ]
            )
