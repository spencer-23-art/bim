from __future__ import annotations

from pathlib import Path
from typing import Literal

import ifcopenshell
from pydantic import BaseModel, Field

from bim_ai_studio.schema.models import StructuralProjectModel, utc_now_iso


class IfcVerificationIssue(BaseModel):
    severity: Literal["error", "warning"]
    element_kind: str
    message: str


class IfcVerificationReport(BaseModel):
    passed: bool
    checked_at: str = Field(default_factory=utc_now_iso)
    ifc_path: str
    schema_version: str
    file_size_bytes: int
    expected_counts: dict[str, int]
    actual_counts: dict[str, int]
    elements_with_3d_representation: int
    issues: list[IfcVerificationIssue] = Field(default_factory=list)


def verify_ifc_against_model(
    ifc_path: str | Path,
    expected_model: StructuralProjectModel,
) -> IfcVerificationReport:
    """Verify an exported IFC file (from Revit or IfcOpenShell) against confirmed CAD structural counts."""
    path = Path(ifc_path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"IFC file not found: {path}")

    ifc = ifcopenshell.open(str(path))
    safe = expected_model.confirmed_only_copy()

    expected_counts = {
        "levels": len(safe.levels),
        "grids": len(safe.grids),
        "columns": len(safe.columns),
        "beams": len(safe.beams),
        "walls": len(safe.walls),
        "slabs": len(safe.slabs),
        "foundations": len(safe.foundations),
        "stairs": len(safe.stairs),
        "railings": len(safe.railings),
        "equipments": len(safe.equipments),
    }

    storeys = list(ifc.by_type("IfcBuildingStorey"))
    grid_axes = list(ifc.by_type("IfcGridAxis"))
    cols = list(ifc.by_type("IfcColumn"))
    beams = list(ifc.by_type("IfcBeam")) + list(ifc.by_type("IfcMember"))
    walls = list(ifc.by_type("IfcWall"))
    raw_slabs = list(ifc.by_type("IfcSlab"))
    baseslab_ids = {
        id(s)
        for s in raw_slabs
        if str(getattr(s, "PredefinedType", "") or "").upper() == "BASESLAB"
        or any(k in f"{s.Name or ''} {s.ObjectType or ''}" for k in ("Footing", "独立基础"))
    }
    slabs = [s for s in raw_slabs if id(s) not in baseslab_ids]
    footings = list(ifc.by_type("IfcFooting")) + [s for s in raw_slabs if id(s) in baseslab_ids]
    proxies = list(ifc.by_type("IfcBuildingElementProxy"))
    stairs_ifc = list(ifc.by_type("IfcStair")) + list(ifc.by_type("IfcStairFlight")) + [
        p for p in proxies if any(k in f"{p.Name or ''} {p.ObjectType or ''}" for k in ("ST_R", "STAIR", "楼梯"))
    ]
    railings_ifc = list(ifc.by_type("IfcRailing")) + [
        p for p in proxies if any(k in f"{p.Name or ''} {p.ObjectType or ''}" for k in ("RL_", "RAIL", "栏杆"))
    ]
    equipments_ifc = (
        list(ifc.by_type("IfcPump"))
        + list(ifc.by_type("IfcFan"))
        + list(ifc.by_type("IfcHeatExchanger"))
        + list(ifc.by_type("IfcTank"))
        + list(ifc.by_type("IfcUnitaryEquipment"))
    )

    actual_counts = {
        "levels": len(storeys),
        "grids": len(grid_axes),
        "columns": len(cols),
        "beams": len(beams),
        "walls": len(walls),
        "slabs": len(slabs),
        "foundations": len(footings),
        "stairs": len(stairs_ifc),
        "railings": len(railings_ifc),
        "equipments": len(equipments_ifc),
    }

    all_products = cols + beams + walls + slabs + footings + stairs_ifc + railings_ifc + equipments_ifc
    with_rep = sum(1 for p in all_products if getattr(p, "Representation", None) is not None)

    issues: list[IfcVerificationIssue] = []
    for kind in ("levels", "columns", "beams", "walls", "slabs", "foundations", "stairs", "railings", "equipments"):
        exp_c = expected_counts[kind]
        act_c = actual_counts[kind]
        if exp_c > 0 and act_c < exp_c:
            issues.append(
                IfcVerificationIssue(
                    severity="error",
                    element_kind=kind,
                    message=f"IFC '{kind}' count {act_c} is fewer than confirmed CAD count {exp_c}.",
                )
            )
    if expected_counts["grids"] > 0 and actual_counts["grids"] == 0:
        issues.append(
            IfcVerificationIssue(
                severity="warning",
                element_kind="grids",
                message=f"IFC has 0 IfcGridAxis elements while CAD has {expected_counts['grids']} grids.",
            )
        )
    if all_products and with_rep == 0:
        issues.append(
            IfcVerificationIssue(
                severity="error",
                element_kind="geometry",
                message="Structural IFC products lack 3D Representation geometry.",
            )
        )

    passed = not any(i.severity == "error" for i in issues)
    return IfcVerificationReport(
        passed=passed,
        ifc_path=str(path),
        schema_version=str(ifc.schema),
        file_size_bytes=path.stat().st_size,
        expected_counts=expected_counts,
        actual_counts=actual_counts,
        elements_with_3d_representation=with_rep,
        issues=issues,
    )


def render_ifc_verification_markdown(report: IfcVerificationReport) -> str:
    lines = [
        "# IFC4 Export & Verification Report",
        "",
        f"- **Passed**: `{report.passed}`",
        f"- **IFC Schema**: `{report.schema_version}`",
        f"- **File Size**: `{report.file_size_bytes} bytes`",
        f"- **3D Geometry Products**: `{report.elements_with_3d_representation}`",
        "",
        "## Element Counts",
        "| Kind | Confirmed CAD | Exported IFC |",
        "| --- | ---: | ---: |",
    ]
    for kind in ("levels", "grids", "columns", "beams", "walls", "slabs", "foundations"):
        lines.append(f"| {kind} | {report.expected_counts.get(kind, 0)} | {report.actual_counts.get(kind, 0)} |")

    lines.extend(["", f"## Issues ({len(report.issues)})"])
    for iss in report.issues:
        lines.append(f"- [{iss.severity}] `{iss.element_kind}`: {iss.message}")
    return "\n".join(lines) + "\n"
