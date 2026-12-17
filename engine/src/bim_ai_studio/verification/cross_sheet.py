from __future__ import annotations

import math

from bim_ai_studio.schema.models import (
    CrossSheetDiscrepancy,
    CrossSheetReport,
    StructuralProjectModel,
)


def cross_check_structural_models(
    model_a: StructuralProjectModel,
    model_b: StructuralProjectModel,
    *,
    coord_tol_mm: float = 50.0,
) -> CrossSheetReport:
    """Cross-check two related structural sheets (e.g. Foundation Plan S06 vs Foundation Beam Plan S07).

    Aligns both sheets by matching shared named grid intersections (or origin) and compares
    grid positions, column locations, and section sizes.
    """
    title_a = model_a.selected_sheet.title if model_a.selected_sheet else model_a.project_id
    title_b = model_b.selected_sheet.title if model_b.selected_sheet else model_b.project_id

    grids_a_v = {g.name: g.start_mm.x_mm for g in model_a.grids if g.orientation == "vertical"}
    grids_a_h = {g.name: g.start_mm.y_mm for g in model_a.grids if g.orientation == "horizontal"}
    grids_b_v = {g.name: g.start_mm.x_mm for g in model_b.grids if g.orientation == "vertical"}
    grids_b_h = {g.name: g.start_mm.y_mm for g in model_b.grids if g.orientation == "horizontal"}

    shared_v = sorted(k for k in grids_a_v if k in grids_b_v and not k.startswith("V"))
    shared_h = sorted(k for k in grids_a_h if k in grids_b_h and not k.startswith("H"))

    dx_shift = 0.0
    dy_shift = 0.0
    if shared_v:
        dx_offsets = [grids_a_v[k] - grids_b_v[k] for k in shared_v]
        dx_shift = sorted(dx_offsets)[len(dx_offsets) // 2]
    if shared_h:
        dy_offsets = [grids_a_h[k] - grids_b_h[k] for k in shared_h]
        dy_shift = sorted(dy_offsets)[len(dy_offsets) // 2]

    discrepancies: list[CrossSheetDiscrepancy] = []
    for k in shared_v:
        delta = abs(grids_a_v[k] - (grids_b_v[k] + dx_shift))
        if delta > coord_tol_mm:
            discrepancies.append(
                CrossSheetDiscrepancy(
                    severity="error",
                    category="grid_mismatch",
                    code=k,
                    delta_mm=round(delta, 2),
                    sheet_a_ref=title_a,
                    sheet_b_ref=title_b,
                    message=f"Vertical grid '{k}' shifted by {delta:.1f} mm between sheets.",
                )
            )
    for k in shared_h:
        delta = abs(grids_a_h[k] - (grids_b_h[k] + dy_shift))
        if delta > coord_tol_mm:
            discrepancies.append(
                CrossSheetDiscrepancy(
                    severity="error",
                    category="grid_mismatch",
                    code=k,
                    delta_mm=round(delta, 2),
                    sheet_a_ref=title_a,
                    sheet_b_ref=title_b,
                    message=f"Horizontal grid '{k}' shifted by {delta:.1f} mm between sheets.",
                )
            )

    matched_cols = 0
    max_col_shift = 0.0
    used_b: set[int] = set()
    for ca in model_a.columns:
        best_j = -1
        best_d = 600.0
        for j, cb in enumerate(model_b.columns):
            if j in used_b:
                continue
            d = math.hypot(ca.center_mm.x_mm - (cb.center_mm.x_mm + dx_shift), ca.center_mm.y_mm - (cb.center_mm.y_mm + dy_shift))
            if d < best_d:
                best_d = d
                best_j = j
        if best_j >= 0:
            used_b.add(best_j)
            matched_cols += 1
            max_col_shift = max(max_col_shift, best_d)
            cb = model_b.columns[best_j]
            if best_d > coord_tol_mm:
                discrepancies.append(
                    CrossSheetDiscrepancy(
                        severity="warning",
                        category="column_shift",
                        code=ca.code,
                        delta_mm=round(best_d, 2),
                        sheet_a_ref=title_a,
                        sheet_b_ref=title_b,
                        message=f"Column '{ca.code}' shifted {best_d:.1f} mm vs '{cb.code}'.",
                    )
                )
            if ca.section.type_suffix != cb.section.type_suffix:
                discrepancies.append(
                    CrossSheetDiscrepancy(
                        severity="warning",
                        category="section_mismatch",
                        code=ca.code,
                        sheet_a_ref=title_a,
                        sheet_b_ref=title_b,
                        message=f"Column '{ca.code}' section {ca.section.type_suffix} vs {cb.section.type_suffix}.",
                    )
                )
        else:
            discrepancies.append(
                CrossSheetDiscrepancy(
                    severity="warning",
                    category="column_missing",
                    code=ca.code,
                    sheet_a_ref=title_a,
                    sheet_b_ref=title_b,
                    message=f"Column '{ca.code}' at ({ca.center_mm.x_mm},{ca.center_mm.y_mm}) not found in '{title_b}'.",
                )
            )

    for j, cb in enumerate(model_b.columns):
        if j not in used_b:
            discrepancies.append(
                CrossSheetDiscrepancy(
                    severity="warning",
                    category="column_missing",
                    code=cb.code,
                    sheet_a_ref=title_a,
                    sheet_b_ref=title_b,
                    message=f"Column '{cb.code}' at ({cb.center_mm.x_mm},{cb.center_mm.y_mm}) only present in '{title_b}'.",
                )
            )

    has_error = any(d.severity == "error" for d in discrepancies)
    return CrossSheetReport(
        passed=not has_error,
        sheet_a_title=title_a,
        sheet_b_title=title_b,
        grid_alignment_summary={
            "shared_vertical_grids": len(shared_v),
            "shared_horizontal_grids": len(shared_h),
            "dx_shift_mm": round(dx_shift, 2),
            "dy_shift_mm": round(dy_shift, 2),
            "columns_a": len(model_a.columns),
            "columns_b": len(model_b.columns),
        },
        matched_columns=matched_cols,
        max_column_shift_mm=round(max_col_shift, 2),
        discrepancies=discrepancies,
    )


def render_cross_sheet_markdown(report: CrossSheetReport) -> str:
    lines = [
        "# Multi-Sheet Cross-Check Report",
        "",
        f"- **Sheet A**: {report.sheet_a_title}",
        f"- **Sheet B**: {report.sheet_b_title}",
        f"- **Passed**: `{report.passed}`",
        f"- **Matched Columns**: `{report.matched_columns}` (Max shift: `{report.max_column_shift_mm} mm`)",
        f"- **Shared Grids**: V=`{report.grid_alignment_summary.get('shared_vertical_grids')}`, H=`{report.grid_alignment_summary.get('shared_horizontal_grids')}`",
        "",
        f"## Discrepancies ({len(report.discrepancies)})",
    ]
    for d in report.discrepancies[:40]:
        lines.append(f"- [{d.severity}] `{d.category}` **{d.code}**: {d.message}")
    return "\n".join(lines) + "\n"
