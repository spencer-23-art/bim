from __future__ import annotations

from typing import Any

from bim_ai_studio.schema.models import (
    GridElement,
    Point2D,
    RecognitionFailure,
    SlabElement,
    SourceRef,
    UnconfirmedItem,
    make_business_id,
)


def build_slabs_from_spec(
    slabs_spec: list[dict[str, Any]],
    *,
    project_id: str,
    source_file: str,
    sheet_id: str,
    sheet_title: str,
    grids: list[GridElement],
) -> tuple[list[SlabElement], list[UnconfirmedItem], list[RecognitionFailure]]:
    """Build deterministic SlabElements from explicit slab specifications (never invents thickness)."""
    slabs: list[SlabElement] = []
    unconfirmed: list[UnconfirmedItem] = []
    failures: list[RecognitionFailure] = []

    for idx, item in enumerate(slabs_spec, 1):
        code = str(item.get("code") or f"LB{idx}")
        thick = item.get("thickness_mm")
        ref_lvl = item.get("reference_level")
        z_off = float(item.get("z_offset_mm", 0.0))
        mat = str(item.get("material", "C30"))

        boundary_pts: list[Point2D] = []
        if item.get("boundary_mm"):
            boundary_pts = [Point2D(x_mm=float(p["x_mm"]), y_mm=float(p["y_mm"])) for p in item["boundary_mm"]]
        elif item.get("use_grid_envelope") and grids:
            xs = [g.start_mm.x_mm for g in grids if g.orientation == "vertical"]
            ys = [g.start_mm.y_mm for g in grids if g.orientation == "horizontal"]
            if xs and ys:
                x0, x1 = min(xs), max(xs)
                y0, y1 = min(ys), max(ys)
                boundary_pts = [
                    Point2D(x_mm=x0, y_mm=y0),
                    Point2D(x_mm=x1, y_mm=y0),
                    Point2D(x_mm=x1, y_mm=y1),
                    Point2D(x_mm=x0, y_mm=y1),
                ]

        missing: list[str] = []
        if thick is None or float(thick) <= 0:
            missing.append("thickness_mm")
        if not ref_lvl:
            missing.append("reference_level")
        if len(boundary_pts) < 3:
            missing.append("boundary_mm")

        status = "confirmed" if not missing else "unconfirmed"
        bid = make_business_id(project_id, "slab", f"{sheet_id}:{code}:{idx}")
        src = SourceRef(
            file=source_file,
            sheet_id=sheet_id,
            sheet_title=sheet_title,
            raw_text=f"SLAB {code} t={thick}",
            method="explicit_slab_spec",
            confidence=1.0 if status == "confirmed" else 0.3,
            confirmation_status=status,
        )
        slb = SlabElement(
            business_id=bid,
            code=code,
            boundary_mm=boundary_pts if boundary_pts else [Point2D(x_mm=0, y_mm=0), Point2D(x_mm=100, y_mm=0), Point2D(x_mm=0, y_mm=100)],
            thickness_mm=float(thick or 0.0),
            reference_level=str(ref_lvl or "UNCONFIRMED"),
            z_offset_mm=z_off,
            material=mat,
            source=src,
        )
        slabs.append(slb)
        if missing:
            unconfirmed.append(
                UnconfirmedItem(
                    business_id=bid,
                    element_kind="slab",
                    code=code,
                    reason="Slab missing confirmed thickness, boundary, or reference level.",
                    missing_fields=missing,
                    source=src,
                )
            )
            failures.append(
                RecognitionFailure(
                    failure_id=f"slab_unconfirmed_{idx}",
                    stage="slab_detection",
                    element_kind="slab",
                    message=f"Slab '{code}' missing {missing}",
                )
            )

    return slabs, unconfirmed, failures
