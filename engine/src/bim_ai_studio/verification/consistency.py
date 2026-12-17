from __future__ import annotations

import math
from typing import Any

from bim_ai_studio.config import StudioConfig
from bim_ai_studio.schema.models import (
    ConsistencyIssue,
    ConsistencyReport,
    ModelingError,
    StructuralProjectModel,
)


def verify_cad_bim_consistency(
    expected_model: StructuralProjectModel,
    inspected_payload: dict[str, Any],
    *,
    modeling_errors: list[ModelingError] | None = None,
    config: StudioConfig | None = None,
) -> ConsistencyReport:
    """Compare confirmed CAD structural model against read-back Revit model geometry and dimensions."""
    cfg = config or StudioConfig()
    coord_tol = cfg.coord_tolerance_mm
    dim_tol = cfg.dimension_tolerance_mm

    safe = expected_model.confirmed_only_copy()
    actual_elements = inspected_payload.get("elements", [])
    actual_by_bid = {e["business_id"]: e for e in actual_elements if e.get("business_id")}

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
    actual_counts = {"levels": 0, "grids": 0, "columns": 0, "beams": 0, "walls": 0, "slabs": 0, "foundations": 0, "stairs": 0, "railings": 0, "equipments": 0}
    for e in actual_elements:
        k = str(e.get("element_kind", "")) + "s"
        if k in actual_counts:
            actual_counts[k] += 1

    matched_counts = {"levels": 0, "grids": 0, "columns": 0, "beams": 0, "walls": 0, "slabs": 0, "foundations": 0, "stairs": 0, "railings": 0, "equipments": 0}
    issues: list[ConsistencyIssue] = []
    max_coord_delta = 0.0
    max_dim_delta = 0.0

    # Check levels
    for lvl in safe.levels:
        act = actual_by_bid.get(lvl.business_id)
        if act is None:
            issues.append(
                ConsistencyIssue(
                    severity="error",
                    business_id=lvl.business_id,
                    element_kind="level",
                    code=lvl.name,
                    metric="presence",
                    expected=lvl.elevation_mm,
                    actual=None,
                    message=f"Level '{lvl.name}' missing in Revit model.",
                )
            )
            continue
        matched_counts["levels"] += 1
        delta = abs(float(act.get("elevation_mm", 0.0)) - lvl.elevation_mm)
        max_coord_delta = max(max_coord_delta, delta)
        if delta > coord_tol:
            issues.append(
                ConsistencyIssue(
                    severity="error",
                    business_id=lvl.business_id,
                    element_kind="level",
                    code=lvl.name,
                    metric="elevation_mm",
                    expected=lvl.elevation_mm,
                    actual=act.get("elevation_mm"),
                    delta_mm=round(delta, 3),
                    message=f"Level '{lvl.name}' elevation delta {delta:.2f} mm exceeds {coord_tol} mm.",
                )
            )

    # Check grids
    for grd in safe.grids:
        act = actual_by_bid.get(grd.business_id)
        if act is None:
            issues.append(
                ConsistencyIssue(
                    severity="error",
                    business_id=grd.business_id,
                    element_kind="grid",
                    code=grd.name,
                    metric="presence",
                    message=f"Grid '{grd.name}' missing in Revit model.",
                )
            )
            continue
        matched_counts["grids"] += 1
        as_pt = act.get("start_mm") or {}
        ae_pt = act.get("end_mm") or {}
        d1 = math.hypot(float(as_pt.get("x_mm", 0.0)) - grd.start_mm.x_mm, float(as_pt.get("y_mm", 0.0)) - grd.start_mm.y_mm)
        d2 = math.hypot(float(ae_pt.get("x_mm", 0.0)) - grd.end_mm.x_mm, float(ae_pt.get("y_mm", 0.0)) - grd.end_mm.y_mm)
        delta = max(d1, d2)
        max_coord_delta = max(max_coord_delta, delta)
        if delta > coord_tol:
            issues.append(
                ConsistencyIssue(
                    severity="error",
                    business_id=grd.business_id,
                    element_kind="grid",
                    code=grd.name,
                    metric="endpoints_mm",
                    delta_mm=round(delta, 3),
                    message=f"Grid '{grd.name}' endpoint delta {delta:.2f} mm exceeds {coord_tol} mm.",
                )
            )

    # Check columns
    for col in safe.columns:
        act = actual_by_bid.get(col.business_id)
        if act is None:
            issues.append(
                ConsistencyIssue(
                    severity="error",
                    business_id=col.business_id,
                    element_kind="column",
                    code=col.code,
                    metric="presence",
                    message=f"Column '{col.code}' missing in Revit model.",
                )
            )
            continue
        matched_counts["columns"] += 1
        ac_pt = act.get("center_mm") or {}
        c_delta = math.hypot(float(ac_pt.get("x_mm", 0.0)) - col.center_mm.x_mm, float(ac_pt.get("y_mm", 0.0)) - col.center_mm.y_mm)
        max_coord_delta = max(max_coord_delta, c_delta)
        if c_delta > coord_tol:
            issues.append(
                ConsistencyIssue(
                    severity="error",
                    business_id=col.business_id,
                    element_kind="column",
                    code=col.code,
                    metric="center_mm",
                    delta_mm=round(c_delta, 3),
                    message=f"Column '{col.code}' center delta {c_delta:.2f} mm exceeds {coord_tol} mm.",
                )
            )
        if col.section.width_mm and act.get("width_mm") is not None:
            dw = abs(float(act["width_mm"]) - col.section.width_mm)
            max_dim_delta = max(max_dim_delta, dw)
            if dw > dim_tol:
                issues.append(
                    ConsistencyIssue(
                        severity="error",
                        business_id=col.business_id,
                        element_kind="column",
                        code=col.code,
                        metric="width_mm",
                        expected=col.section.width_mm,
                        actual=act.get("width_mm"),
                        delta_mm=round(dw, 3),
                        message=f"Column '{col.code}' width delta {dw:.2f} mm exceeds {dim_tol} mm.",
                    )
                )
        if col.section.depth_mm and act.get("depth_mm") is not None:
            dd = abs(float(act["depth_mm"]) - col.section.depth_mm)
            max_dim_delta = max(max_dim_delta, dd)
            if dd > dim_tol:
                issues.append(
                    ConsistencyIssue(
                        severity="error",
                        business_id=col.business_id,
                        element_kind="column",
                        code=col.code,
                        metric="depth_mm",
                        expected=col.section.depth_mm,
                        actual=act.get("depth_mm"),
                        delta_mm=round(dd, 3),
                        message=f"Column '{col.code}' depth delta {dd:.2f} mm exceeds {dim_tol} mm.",
                    )
                )

    # Check beams
    for bm in safe.beams:
        act = actual_by_bid.get(bm.business_id)
        if act is None:
            issues.append(
                ConsistencyIssue(
                    severity="error",
                    business_id=bm.business_id,
                    element_kind="beam",
                    code=bm.code,
                    metric="presence",
                    message=f"Beam '{bm.code}' missing in Revit model.",
                )
            )
            continue
        matched_counts["beams"] += 1
        as_pt = act.get("start_mm") or {}
        ae_pt = act.get("end_mm") or {}
        d1 = math.hypot(float(as_pt.get("x_mm", 0.0)) - bm.start_mm.x_mm, float(as_pt.get("y_mm", 0.0)) - bm.start_mm.y_mm)
        d2 = math.hypot(float(ae_pt.get("x_mm", 0.0)) - bm.end_mm.x_mm, float(ae_pt.get("y_mm", 0.0)) - bm.end_mm.y_mm)
        delta = max(d1, d2)
        max_coord_delta = max(max_coord_delta, delta)
        if delta > coord_tol:
            issues.append(
                ConsistencyIssue(
                    severity="error",
                    business_id=bm.business_id,
                    element_kind="beam",
                    code=bm.code,
                    metric="endpoints_mm",
                    delta_mm=round(delta, 3),
                    message=f"Beam '{bm.code}' endpoint delta {delta:.2f} mm exceeds {coord_tol} mm.",
                )
            )
        if bm.section.width_mm and act.get("width_mm") is not None:
            dw = abs(float(act["width_mm"]) - bm.section.width_mm)
            max_dim_delta = max(max_dim_delta, dw)
            if dw > dim_tol:
                issues.append(
                    ConsistencyIssue(
                        severity="error",
                        business_id=bm.business_id,
                        element_kind="beam",
                        code=bm.code,
                        metric="width_mm",
                        expected=bm.section.width_mm,
                        actual=act.get("width_mm"),
                        delta_mm=round(dw, 3),
                        message=f"Beam '{bm.code}' width delta {dw:.2f} mm exceeds {dim_tol} mm.",
                    )
                )
        if bm.section.depth_mm and act.get("depth_mm") is not None:
            dd = abs(float(act["depth_mm"]) - bm.section.depth_mm)
            max_dim_delta = max(max_dim_delta, dd)
            if dd > dim_tol:
                issues.append(
                    ConsistencyIssue(
                        severity="error",
                        business_id=bm.business_id,
                        element_kind="beam",
                        code=bm.code,
                        metric="depth_mm",
                        expected=bm.section.depth_mm,
                        actual=act.get("depth_mm"),
                        delta_mm=round(dd, 3),
                        message=f"Beam '{bm.code}' depth delta {dd:.2f} mm exceeds {dim_tol} mm.",
                    )
                )

    # Check walls
    for wal in safe.walls:
        act = actual_by_bid.get(wal.business_id)
        if act is None:
            issues.append(ConsistencyIssue(severity="error", business_id=wal.business_id, element_kind="wall", code=wal.code, metric="presence", message=f"Wall '{wal.code}' missing in Revit model."))
            continue
        matched_counts["walls"] += 1
        as_pt = act.get("start_mm") or {}
        ae_pt = act.get("end_mm") or {}
        d1 = math.hypot(float(as_pt.get("x_mm", 0.0)) - wal.start_mm.x_mm, float(as_pt.get("y_mm", 0.0)) - wal.start_mm.y_mm)
        d2 = math.hypot(float(ae_pt.get("x_mm", 0.0)) - wal.end_mm.x_mm, float(ae_pt.get("y_mm", 0.0)) - wal.end_mm.y_mm)
        delta = max(d1, d2)
        max_coord_delta = max(max_coord_delta, delta)
        if delta > coord_tol:
            issues.append(ConsistencyIssue(severity="error", business_id=wal.business_id, element_kind="wall", code=wal.code, metric="endpoints_mm", delta_mm=round(delta, 3), message=f"Wall '{wal.code}' endpoint delta {delta:.2f} mm exceeds {coord_tol} mm."))
        if act.get("thickness_mm") is not None:
            dt = abs(float(act["thickness_mm"]) - wal.thickness_mm)
            max_dim_delta = max(max_dim_delta, dt)
            if dt > dim_tol:
                issues.append(ConsistencyIssue(severity="error", business_id=wal.business_id, element_kind="wall", code=wal.code, metric="thickness_mm", expected=wal.thickness_mm, actual=act.get("thickness_mm"), delta_mm=round(dt, 3), message=f"Wall '{wal.code}' thickness delta {dt:.2f} mm exceeds {dim_tol} mm."))

    # Check slabs
    for slb in safe.slabs:
        act = actual_by_bid.get(slb.business_id)
        if act is None:
            issues.append(ConsistencyIssue(severity="error", business_id=slb.business_id, element_kind="slab", code=slb.code, metric="presence", message=f"Slab '{slb.code}' missing in Revit model."))
            continue
        matched_counts["slabs"] += 1
        if act.get("thickness_mm") is not None:
            dt = abs(float(act["thickness_mm"]) - slb.thickness_mm)
            max_dim_delta = max(max_dim_delta, dt)
            if dt > dim_tol:
                issues.append(ConsistencyIssue(severity="error", business_id=slb.business_id, element_kind="slab", code=slb.code, metric="thickness_mm", expected=slb.thickness_mm, actual=act.get("thickness_mm"), delta_mm=round(dt, 3), message=f"Slab '{slb.code}' thickness delta {dt:.2f} mm exceeds {dim_tol} mm."))

    # Check foundations
    for fnd in safe.foundations:
        act = actual_by_bid.get(fnd.business_id)
        if act is None:
            issues.append(ConsistencyIssue(severity="error", business_id=fnd.business_id, element_kind="foundation", code=fnd.code, metric="presence", message=f"Foundation '{fnd.code}' missing in Revit model."))
            continue
        matched_counts["foundations"] += 1
        ac_pt = act.get("center_mm") or {}
        c_delta = math.hypot(float(ac_pt.get("x_mm", 0.0)) - fnd.center_mm.x_mm, float(ac_pt.get("y_mm", 0.0)) - fnd.center_mm.y_mm)
        max_coord_delta = max(max_coord_delta, c_delta)
        if c_delta > coord_tol:
            issues.append(ConsistencyIssue(severity="error", business_id=fnd.business_id, element_kind="foundation", code=fnd.code, metric="center_mm", delta_mm=round(c_delta, 3), message=f"Foundation '{fnd.code}' center delta {c_delta:.2f} mm exceeds {coord_tol} mm."))
        if act.get("width_mm") is not None:
            dw = abs(float(act["width_mm"]) - fnd.width_mm)
            max_dim_delta = max(max_dim_delta, dw)
            if dw > dim_tol:
                issues.append(ConsistencyIssue(severity="error", business_id=fnd.business_id, element_kind="foundation", code=fnd.code, metric="width_mm", delta_mm=round(dw, 3), message=f"Foundation '{fnd.code}' width delta {dw:.2f} mm."))
        if act.get("length_mm") is not None:
            dl = abs(float(act["length_mm"]) - fnd.length_mm)
            max_dim_delta = max(max_dim_delta, dl)
            if dl > dim_tol:
                issues.append(ConsistencyIssue(severity="error", business_id=fnd.business_id, element_kind="foundation", code=fnd.code, metric="length_mm", delta_mm=round(dl, 3), message=f"Foundation '{fnd.code}' length delta {dl:.2f} mm."))
        if act.get("thickness_mm") is not None:
            dt = abs(float(act["thickness_mm"]) - fnd.thickness_mm)
            max_dim_delta = max(max_dim_delta, dt)
            if dt > dim_tol:
                issues.append(ConsistencyIssue(severity="error", business_id=fnd.business_id, element_kind="foundation", code=fnd.code, metric="thickness_mm", delta_mm=round(dt, 3), message=f"Foundation '{fnd.code}' thickness delta {dt:.2f} mm."))

    for st in safe.stairs:
        act = actual_by_bid.get(st.business_id)
        if act is None:
            issues.append(ConsistencyIssue(severity="error", business_id=st.business_id, element_kind="stair", code=st.code, metric="presence", message=f"Stair '{st.code}' missing in Revit model."))
            continue
        matched_counts["stairs"] += 1

    for rl in safe.railings:
        act = actual_by_bid.get(rl.business_id)
        if act is None:
            issues.append(ConsistencyIssue(severity="error", business_id=rl.business_id, element_kind="railing", code=rl.code, metric="presence", message=f"Railing '{rl.code}' missing in Revit model."))
            continue
        matched_counts["railings"] += 1

    for eq in safe.equipments:
        act = actual_by_bid.get(eq.business_id)
        if act is None:
            issues.append(ConsistencyIssue(severity="error", business_id=eq.business_id, element_kind="equipment", code=eq.code, metric="presence", message=f"Equipment '{eq.code}' missing in Revit model."))
            continue
        matched_counts["equipments"] += 1

    passed = not any(i.severity == "error" for i in issues)
    return ConsistencyReport(
        passed=passed,
        expected_counts=expected_counts,
        actual_counts=actual_counts,
        matched_counts=matched_counts,
        max_coord_delta_mm=round(max_coord_delta, 3),
        max_dim_delta_mm=round(max_dim_delta, 3),
        issues=issues,
        recognition_failures=list(expected_model.recognition_failures),
        modeling_errors=list(modeling_errors or expected_model.modeling_errors),
    )


def render_consistency_markdown(
    model: StructuralProjectModel,
    report: ConsistencyReport,
) -> str:
    lines = [
        f"# CAD-BIM Consistency & Modeling Report ({model.project_id})",
        "",
        f"- **Consistency Passed**: `{report.passed}`",
        f"- **Selected Sheet**: `{model.selected_sheet.sheet_id if model.selected_sheet else ''}` {model.selected_sheet.title if model.selected_sheet else ''}",
        f"- **Max Coordinate Delta**: `{report.max_coord_delta_mm} mm`",
        f"- **Max Dimension Delta**: `{report.max_dim_delta_mm} mm`",
        "",
        "## Element Counts",
        "| Kind | Confirmed Expected | Actual in Revit | Matched |",
        "| --- | ---: | ---: | ---: |",
    ]
    for kind in ("levels", "grids", "columns", "beams", "walls", "slabs", "foundations", "stairs", "railings", "equipments"):
        exp_c = report.expected_counts.get(kind, 0)
        act_c = report.actual_counts.get(kind, 0)
        mat_c = report.matched_counts.get(kind, 0)
        if exp_c or act_c or kind in ("levels", "grids", "columns", "beams"):
            lines.append(f"| {kind} | {exp_c} | {act_c} | {mat_c} |")

    lines.extend(["", f"## Unconfirmed Items ({len(model.unconfirmed_items)})"])
    for item in model.unconfirmed_items[:30]:
        lines.append(f"- `{item.element_kind}` **{item.code}** (`{item.business_id}`): missing `{', '.join(item.missing_fields)}` — {item.reason}")

    lines.extend(["", f"## Recognition Failures ({len(report.recognition_failures)})"])
    for fail in report.recognition_failures[:30]:
        lines.append(f"- [{fail.stage}] `{fail.element_kind}`: {fail.message}")

    lines.extend(["", f"## Modeling Errors ({len(report.modeling_errors)})"])
    for err in report.modeling_errors[:30]:
        lines.append(f"- `{err.element_kind}` (`{err.business_id}`) [{err.error_code}]: {err.message}")

    lines.extend(["", f"## Consistency Issues ({len(report.issues)})"])
    for iss in report.issues[:30]:
        lines.append(f"- [{iss.severity}] `{iss.element_kind}` **{iss.code}** ({iss.metric}): {iss.message}")

    return "\n".join(lines) + "\n"
