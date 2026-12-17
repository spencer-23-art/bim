from __future__ import annotations

import math

from bim_ai_studio.rules.cn_structural import load_structural_rules
from bim_ai_studio.schema.models import (
    StructuralProjectModel,
    ValidationIssue,
    ValidationReport,
)


def _dist_2d(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(bx - ax, by - ay)


def validate_structural_model(model: StructuralProjectModel) -> ValidationReport:
    """Hard validation gate prior to submitting elements to Revit modeling engine.

    Enforces Principle #6: unconfirmed or un-dimensioned elements are never allowed
    to silently auto-complete or enter modeling.
    """
    rules = load_structural_rules()
    tol = rules["tolerances"]
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    confirmed_counts = {"levels": 0, "grids": 0, "columns": 0, "beams": 0, "walls": 0, "slabs": 0, "foundations": 0, "stairs": 0, "railings": 0, "equipments": 0}
    blocked_counts = {"levels": 0, "grids": 0, "columns": 0, "beams": 0, "walls": 0, "slabs": 0, "foundations": 0, "stairs": 0, "railings": 0, "equipments": 0}

    seen_ids: set[str] = set()
    confirmed_level_elevs: dict[str, float] = {}

    for lvl in model.levels:
        if lvl.business_id in seen_ids:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_BUSINESS_ID",
                    business_id=lvl.business_id,
                    element_kind="level",
                    message=f"Duplicate business_id {lvl.business_id}",
                )
            )
            continue
        seen_ids.add(lvl.business_id)
        if lvl.source.confirmation_status != "confirmed":
            blocked_counts["levels"] += 1
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="UNCONFIRMED_LEVEL",
                    business_id=lvl.business_id,
                    element_kind="level",
                    message=f"Level '{lvl.name}' is {lvl.source.confirmation_status}; must be confirmed before modeling.",
                )
            )
            continue
        if lvl.name in confirmed_level_elevs:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_LEVEL_NAME",
                    business_id=lvl.business_id,
                    element_kind="level",
                    message=f"Duplicate level name '{lvl.name}'",
                )
            )
            continue
        confirmed_level_elevs[lvl.name] = lvl.elevation_mm
        confirmed_counts["levels"] += 1

    for grd in model.grids:
        if grd.business_id in seen_ids:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_BUSINESS_ID",
                    business_id=grd.business_id,
                    element_kind="grid",
                    message=f"Duplicate business_id {grd.business_id}",
                )
            )
            continue
        seen_ids.add(grd.business_id)
        if grd.source.confirmation_status != "confirmed":
            blocked_counts["grids"] += 1
            warnings.append(
                ValidationIssue(
                    severity="warning",
                    code="UNCONFIRMED_GRID",
                    business_id=grd.business_id,
                    element_kind="grid",
                    message=f"Grid '{grd.name}' is {grd.source.confirmation_status} and excluded from submission.",
                )
            )
            continue
        length = _dist_2d(grd.start_mm.x_mm, grd.start_mm.y_mm, grd.end_mm.x_mm, grd.end_mm.y_mm)
        if length < tol["min_line_length_mm"]:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DEGENERATE_GRID_LENGTH",
                    business_id=grd.business_id,
                    element_kind="grid",
                    message=f"Grid '{grd.name}' length {length:.2f} mm is below minimum {tol['min_line_length_mm']} mm.",
                )
            )
            continue
        confirmed_counts["grids"] += 1

    for col in model.columns:
        if col.business_id in seen_ids:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_BUSINESS_ID",
                    business_id=col.business_id,
                    element_kind="column",
                    message=f"Duplicate business_id {col.business_id}",
                )
            )
            continue
        seen_ids.add(col.business_id)

        if col.source.confirmation_status != "confirmed":
            blocked_counts["columns"] += 1
            warnings.append(
                ValidationIssue(
                    severity="warning",
                    code="UNCONFIRMED_COLUMN_EXCLUDED",
                    business_id=col.business_id,
                    element_kind="column",
                    message=f"Column '{col.code}' is {col.source.confirmation_status}; excluded (no auto-completion).",
                )
            )
            continue

        if not col.section.is_dimensioned:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_COLUMN_SECTION",
                    business_id=col.business_id,
                    element_kind="column",
                    message=f"Confirmed column '{col.code}' lacks valid section dimensions.",
                )
            )
            continue

        if col.section.shape in ("rectangular", "h_steel"):
            w = col.section.width_mm or 0.0
            d = col.section.depth_mm or 0.0
            if not (tol["min_column_side_mm"] <= w <= tol["max_column_side_mm"] and tol["min_column_side_mm"] <= d <= tol["max_column_side_mm"]):
                errors.append(
                    ValidationIssue(
                        severity="error",
                        code="COLUMN_SECTION_OUT_OF_RANGE",
                        business_id=col.business_id,
                        element_kind="column",
                        message=f"Column '{col.code}' section {w}x{d} mm out of valid range.",
                    )
                )
                continue

        if col.base_level not in confirmed_level_elevs or col.top_level not in confirmed_level_elevs:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_COLUMN_LEVEL",
                    business_id=col.business_id,
                    element_kind="column",
                    message=f"Column '{col.code}' references unknown level ({col.base_level} -> {col.top_level}).",
                )
            )
            continue

        z_base = confirmed_level_elevs[col.base_level] + col.base_offset_mm
        z_top = confirmed_level_elevs[col.top_level] + col.top_offset_mm
        if z_top <= z_base + 50.0:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="INVALID_COLUMN_HEIGHT",
                    business_id=col.business_id,
                    element_kind="column",
                    message=f"Column '{col.code}' top elevation ({z_top} mm) must exceed base ({z_base} mm).",
                )
            )
            continue

        confirmed_counts["columns"] += 1

    for bm in model.beams:
        if bm.business_id in seen_ids:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_BUSINESS_ID",
                    business_id=bm.business_id,
                    element_kind="beam",
                    message=f"Duplicate business_id {bm.business_id}",
                )
            )
            continue
        seen_ids.add(bm.business_id)

        if bm.source.confirmation_status != "confirmed":
            blocked_counts["beams"] += 1
            warnings.append(
                ValidationIssue(
                    severity="warning",
                    code="UNCONFIRMED_BEAM_EXCLUDED",
                    business_id=bm.business_id,
                    element_kind="beam",
                    message=f"Beam '{bm.code}' is {bm.source.confirmation_status}; excluded (Principle #6).",
                )
            )
            continue

        if not bm.section.is_dimensioned:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_BEAM_SECTION",
                    business_id=bm.business_id,
                    element_kind="beam",
                    message=f"Confirmed beam '{bm.code}' lacks valid section dimensions.",
                )
            )
            continue

        if bm.section.shape in ("rectangular", "h_steel"):
            w = bm.section.width_mm or 0.0
            d = bm.section.depth_mm or 0.0
            if not (tol["min_beam_width_mm"] <= w <= tol["max_beam_width_mm"] and tol["min_beam_depth_mm"] <= d <= tol["max_beam_depth_mm"]):
                errors.append(
                    ValidationIssue(
                        severity="error",
                        code="BEAM_SECTION_OUT_OF_RANGE",
                        business_id=bm.business_id,
                        element_kind="beam",
                        message=f"Beam '{bm.code}' section {w}x{d} mm out of valid range.",
                    )
                )
                continue

        length = _dist_2d(bm.start_mm.x_mm, bm.start_mm.y_mm, bm.end_mm.x_mm, bm.end_mm.y_mm)
        if length < tol["min_line_length_mm"]:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DEGENERATE_BEAM_LENGTH",
                    business_id=bm.business_id,
                    element_kind="beam",
                    message=f"Beam '{bm.code}' length {length:.2f} mm is below minimum {tol['min_line_length_mm']} mm.",
                )
            )
            continue

        if bm.reference_level not in confirmed_level_elevs:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_BEAM_LEVEL",
                    business_id=bm.business_id,
                    element_kind="beam",
                    message=f"Beam '{bm.code}' references unknown level '{bm.reference_level}'.",
                )
            )
            continue

        confirmed_counts["beams"] += 1

    for wal in model.walls:
        if wal.business_id in seen_ids:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_BUSINESS_ID",
                    business_id=wal.business_id,
                    element_kind="wall",
                    message=f"Duplicate business_id {wal.business_id}",
                )
            )
            continue
        seen_ids.add(wal.business_id)
        if wal.source.confirmation_status != "confirmed":
            blocked_counts["walls"] += 1
            warnings.append(
                ValidationIssue(
                    severity="warning",
                    code="UNCONFIRMED_WALL_EXCLUDED",
                    business_id=wal.business_id,
                    element_kind="wall",
                    message=f"Wall '{wal.code}' is {wal.source.confirmation_status}; excluded.",
                )
            )
            continue
        if wal.thickness_mm < 50.0 or wal.thickness_mm > 2000.0:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="INVALID_WALL_THICKNESS",
                    business_id=wal.business_id,
                    element_kind="wall",
                    message=f"Wall '{wal.code}' thickness {wal.thickness_mm} mm invalid.",
                )
            )
            continue
        if wal.base_level not in confirmed_level_elevs or wal.top_level not in confirmed_level_elevs:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_WALL_LEVEL",
                    business_id=wal.business_id,
                    element_kind="wall",
                    message=f"Wall '{wal.code}' references unknown level.",
                )
            )
            continue
        confirmed_counts["walls"] += 1

    for slb in model.slabs:
        if slb.business_id in seen_ids:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_BUSINESS_ID",
                    business_id=slb.business_id,
                    element_kind="slab",
                    message=f"Duplicate business_id {slb.business_id}",
                )
            )
            continue
        seen_ids.add(slb.business_id)
        if slb.source.confirmation_status != "confirmed":
            blocked_counts["slabs"] += 1
            continue
        min_thick = 8.0 if (slb.material or "").upper() in ("STEEL_PLATE", "STEEL_GRATING", "STEEL", "Q355B", "Q235B") else 40.0
        if slb.thickness_mm < min_thick or slb.thickness_mm > 2500.0 or len(slb.boundary_mm) < 3:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="INVALID_SLAB_GEOMETRY",
                    business_id=slb.business_id,
                    element_kind="slab",
                    message=f"Slab '{slb.code}' invalid thickness/boundary.",
                )
            )
            continue
        if slb.reference_level not in confirmed_level_elevs:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_SLAB_LEVEL",
                    business_id=slb.business_id,
                    element_kind="slab",
                    message=f"Slab '{slb.code}' unknown level '{slb.reference_level}'.",
                )
            )
            continue
        confirmed_counts["slabs"] += 1

    for fnd in model.foundations:
        if fnd.business_id in seen_ids:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_BUSINESS_ID",
                    business_id=fnd.business_id,
                    element_kind="foundation",
                    message=f"Duplicate business_id {fnd.business_id}",
                )
            )
            continue
        seen_ids.add(fnd.business_id)
        if fnd.source.confirmation_status != "confirmed":
            blocked_counts["foundations"] += 1
            continue
        if min(fnd.width_mm, fnd.length_mm, fnd.thickness_mm) <= 50.0:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="INVALID_FOUNDATION_DIMS",
                    business_id=fnd.business_id,
                    element_kind="foundation",
                    message=f"Foundation '{fnd.code}' has invalid dimensions.",
                )
            )
            continue
        if fnd.level_name not in confirmed_level_elevs:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_FOUNDATION_LEVEL",
                    business_id=fnd.business_id,
                    element_kind="foundation",
                    message=f"Foundation '{fnd.code}' unknown level '{fnd.level_name}'.",
                )
            )
            continue
        confirmed_counts["foundations"] += 1

    for st in model.stairs:
        if st.business_id in seen_ids:
            errors.append(ValidationIssue(severity="error", code="DUPLICATE_BUSINESS_ID", business_id=st.business_id, element_kind="stair", message=f"Duplicate business_id {st.business_id}"))
            continue
        seen_ids.add(st.business_id)
        if st.source.confirmation_status != "confirmed":
            blocked_counts["stairs"] += 1
            continue
        run_len = _dist_2d(st.start_mm.x_mm, st.start_mm.y_mm, st.end_mm.x_mm, st.end_mm.y_mm)
        if run_len < 150.0 or st.rise_mm <= 100.0 or st.width_mm < 500.0 or st.step_count < 2 or st.base_level not in confirmed_level_elevs:
            errors.append(ValidationIssue(severity="error", code="INVALID_STAIR_FLIGHT", business_id=st.business_id, element_kind="stair", message=f"Stair '{st.code}' has invalid geometry or level '{st.base_level}'."))
            continue
        confirmed_counts["stairs"] += 1

    for rl in model.railings:
        if rl.business_id in seen_ids:
            errors.append(ValidationIssue(severity="error", code="DUPLICATE_BUSINESS_ID", business_id=rl.business_id, element_kind="railing", message=f"Duplicate business_id {rl.business_id}"))
            continue
        seen_ids.add(rl.business_id)
        if rl.source.confirmation_status != "confirmed":
            blocked_counts["railings"] += 1
            continue
        if len(rl.points_3d_mm) < 2 or rl.height_mm < 300.0:
            errors.append(ValidationIssue(severity="error", code="INVALID_RAILING", business_id=rl.business_id, element_kind="railing", message=f"Railing '{rl.code}' requires >=2 3D points and height >=300mm."))
            continue
        confirmed_counts["railings"] += 1

    for eq in model.equipments:
        if eq.business_id in seen_ids:
            errors.append(ValidationIssue(severity="error", code="DUPLICATE_BUSINESS_ID", business_id=eq.business_id, element_kind="equipment", message=f"Duplicate business_id {eq.business_id}"))
            continue
        seen_ids.add(eq.business_id)
        if eq.source.confirmation_status != "confirmed":
            blocked_counts["equipments"] += 1
            continue
        if not eq.primitives:
            errors.append(ValidationIssue(severity="error", code="EMPTY_EQUIPMENT_PRIMITIVES", business_id=eq.business_id, element_kind="equipment", message=f"Equipment '{eq.code}' has no geometry primitives."))
            continue
        prim_bad = False
        for prim in eq.primitives:
            if prim.shape == "box":
                if not prim.center_mm or min(prim.size_x_mm or 0.0, prim.size_y_mm or 0.0, prim.size_z_mm or 0.0) <= 0.0:
                    prim_bad = True
                    break
            elif prim.shape in ("cylinder", "frustum"):
                if not prim.start_mm or not prim.end_mm or (prim.radius_mm or 0.0) <= 0.0:
                    prim_bad = True
                    break
                if math.sqrt(
                    (prim.end_mm.x_mm - prim.start_mm.x_mm) ** 2
                    + (prim.end_mm.y_mm - prim.start_mm.y_mm) ** 2
                    + (prim.end_mm.z_mm - prim.start_mm.z_mm) ** 2
                ) < 5.0:
                    prim_bad = True
                    break
            elif prim.shape == "dome":
                if not prim.center_mm or (prim.radius_mm or 0.0) <= 0.0 or (prim.height_mm or 0.0) <= 0.0:
                    prim_bad = True
                    break
            elif prim.shape == "prism_extrusion":
                if len(prim.base_points_mm) < 3 or prim.z_bottom_mm is None or prim.z_top_mm is None or prim.z_top_mm <= prim.z_bottom_mm:
                    prim_bad = True
                    break
            elif prim.shape == "rect_frustum":
                if (
                    not prim.start_mm
                    or not prim.end_mm
                    or abs(prim.end_mm.z_mm - prim.start_mm.z_mm) < 5.0
                    or min(prim.size_x_mm or 0.0, prim.size_y_mm or 0.0, prim.top_size_x_mm or 0.0, prim.top_size_y_mm or 0.0) <= 0.0
                ):
                    prim_bad = True
                    break
            elif prim.shape == "pipe_sweep":
                if len(prim.path_points_mm) < 2 or (prim.radius_mm or 0.0) <= 0.0:
                    prim_bad = True
                    break
        if prim_bad:
            errors.append(ValidationIssue(severity="error", code="INVALID_EQUIPMENT_PRIMITIVE", business_id=eq.business_id, element_kind="equipment", message=f"Equipment '{eq.code}' contains invalid primitive dimensions."))
            continue
        confirmed_counts["equipments"] += 1

    if model.unconfirmed_items:
        warnings.append(
            ValidationIssue(
                severity="warning",
                code="UNCONFIRMED_ITEMS_PRESENT",
                message=f"{len(model.unconfirmed_items)} unconfirmed engineering items require human/AI confirmation and were not auto-completed.",
            )
        )

    return ValidationReport(
        is_valid=len(errors) == 0,
        confirmed_counts=confirmed_counts,
        blocked_unconfirmed_counts=blocked_counts,
        errors=errors,
        warnings=warnings,
    )
