from __future__ import annotations

import math

from shapely.geometry import LineString

from bim_ai_studio.cad.sheet_splitter import SheetSlice
from bim_ai_studio.geometry.beam_detector import _pair_parallel_beam_lines
from bim_ai_studio.schema.models import (
    Point2D,
    RecognitionFailure,
    SourceRef,
    UnconfirmedItem,
    WallElement,
    make_business_id,
)


def _is_wall_layer(layer: str) -> bool:
    u = layer.upper()
    return "WALL" in u or "墙" in layer


def detect_walls(
    sheet: SheetSlice,
    *,
    project_id: str,
    source_file: str,
    origin_offset: Point2D,
    default_base_level: str | None,
    default_top_level: str | None,
    default_wall_thickness_mm: float | None = None,
) -> tuple[list[WallElement], list[UnconfirmedItem], list[RecognitionFailure]]:
    """Detect structural / retaining walls from paired parallel wall lines or single wall centerlines."""
    raw_segs: list[tuple[float, float, float, float, str, str]] = []
    for ln in sheet.lines:
        if _is_wall_layer(ln.layer):
            x1 = ln.x1 - origin_offset.x_mm
            y1 = ln.y1 - origin_offset.y_mm
            x2 = ln.x2 - origin_offset.x_mm
            y2 = ln.y2 - origin_offset.y_mm
            if math.hypot(x2 - x1, y2 - y1) >= 400.0:
                raw_segs.append((x1, y1, x2, y2, ln.handle, ln.layer))

    for pl in sheet.polylines:
        if _is_wall_layer(pl.layer):
            pts = pl.points
            count = len(pts) if pl.closed else len(pts) - 1
            for i in range(count):
                a = pts[i]
                b = pts[(i + 1) % len(pts)]
                x1, y1 = a[0] - origin_offset.x_mm, a[1] - origin_offset.y_mm
                x2, y2 = b[0] - origin_offset.x_mm, b[1] - origin_offset.y_mm
                if math.hypot(x2 - x1, y2 - y1) >= 400.0:
                    raw_segs.append((x1, y1, x2, y2, pl.handle, pl.layer))

    paired, singles = _pair_parallel_beam_lines(raw_segs, min_width=120.0, max_width=800.0, min_overlap=500.0)

    # Deduplicate paired walls by midpoint + angle
    walls: list[WallElement] = []
    unconfirmed: list[UnconfirmedItem] = []
    failures: list[RecognitionFailure] = []
    seen_mid: list[tuple[float, float, float]] = []

    candidates: list[tuple[float, float, float, float, float | None, list[str], str]] = []
    for x1, y1, x2, y2, w_mm, handles, layer in paired:
        candidates.append((x1, y1, x2, y2, w_mm, handles, layer))
    if default_wall_thickness_mm is not None:
        for x1, y1, x2, y2, h, layer in singles:
            if math.hypot(x2 - x1, y2 - y1) >= 1200.0:
                candidates.append((x1, y1, x2, y2, default_wall_thickness_mm, [h], layer))

    for idx, (x1, y1, x2, y2, thick, handles, layer) in enumerate(candidates, 1):
        if math.hypot(x2 - x1, y2 - y1) < 300.0:
            continue
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
        if any(math.hypot(mx - smx, my - smy) <= 250.0 and min(abs(ang - sang), 180.0 - abs(ang - sang)) <= 5.0 for smx, smy, sang in seen_mid):
            continue
        seen_mid.append((mx, my, ang))

        missing: list[str] = []
        if not thick or thick <= 0:
            missing.append("thickness_mm")
        if not default_base_level:
            missing.append("base_level")
        if not default_top_level:
            missing.append("top_level")

        status = "confirmed" if not missing else "unconfirmed"
        code = f"DWQ{idx}"
        bid = make_business_id(project_id, "wall", f"{sheet.metadata.sheet_id}:{code}:{round(x1)}_{round(y1)}_{round(x2)}_{round(y2)}")
        src = SourceRef(
            file=source_file,
            sheet_id=sheet.metadata.sheet_id,
            sheet_title=sheet.metadata.title,
            dxf_handles=handles,
            layer=layer,
            raw_text=f"WALL_t={int(round(thick or 0))}",
            method="parallel_wall_pair" if len(handles) == 2 else "single_line_confirmed_thickness",
            confidence=1.0 if status == "confirmed" else 0.5,
            confirmation_status=status,
        )
        wal = WallElement(
            business_id=bid,
            code=code,
            start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
            end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
            thickness_mm=float(thick or 0.0),
            base_level=default_base_level or "UNCONFIRMED",
            top_level=default_top_level or "UNCONFIRMED",
            structural=True,
            material="C30",
            source=src,
        )
        walls.append(wal)
        if missing:
            unconfirmed.append(
                UnconfirmedItem(
                    business_id=bid,
                    element_kind="wall",
                    code=code,
                    reason="Wall missing confirmed thickness or levels.",
                    missing_fields=missing,
                    source=src,
                )
            )
            failures.append(
                RecognitionFailure(
                    failure_id=f"wall_unconfirmed_{idx}",
                    stage="wall_detection",
                    element_kind="wall",
                    message=f"Wall '{code}' missing {missing}",
                    dxf_handles=handles,
                    location_mm=Point2D(x_mm=round(mx, 2), y_mm=round(my, 2)),
                )
            )

    return walls, unconfirmed, failures
