from __future__ import annotations

import math
import re

from shapely.geometry import Polygon

from bim_ai_studio.cad.sheet_splitter import SheetSlice
from bim_ai_studio.geometry.column_detector import _extract_rect_params
from bim_ai_studio.rules.cn_structural import parse_elevation_text
from bim_ai_studio.schema.models import (
    ColumnElement,
    FoundationElement,
    Point2D,
    RecognitionFailure,
    SourceRef,
    UnconfirmedItem,
    make_business_id,
)


_FDN_TAG_RE = re.compile(r"\b(DJ[a-zA-Z]?\d+|JC\d+|CT\d+|J[-_]?\d+)\b", re.I)


def detect_foundations(
    sheet: SheetSlice,
    *,
    project_id: str,
    source_file: str,
    origin_offset: Point2D,
    columns: list[ColumnElement],
    default_level_name: str | None,
    default_level_elev_mm: float | None = None,
    foundation_schedule: dict[str, dict] | None = None,
) -> tuple[list[FoundationElement], list[UnconfirmedItem], list[RecognitionFailure]]:
    """Detect isolated pad footings from foundation plans or column pedestal contours."""
    fdn_tags: list[tuple[float, float, str, str]] = []
    elev_tags: list[tuple[float, float, float]] = []
    for t in sheet.texts:
        tx = t.x - origin_offset.x_mm
        ty = t.y - origin_offset.y_mm
        m = _FDN_TAG_RE.search(t.text)
        if m:
            fdn_tags.append((tx, ty, m.group(1), t.handle))
        ev = parse_elevation_text(t.text)
        if ev is not None and ("底" in t.text or "基础" in t.text):
            elev_tags.append((tx, ty, ev))

    raw_rects: list[tuple[float, float, float, float, float, str, str]] = []
    for pl in sheet.polylines:
        if not pl.closed or len(pl.points) < 4:
            continue
        u = pl.layer.upper()
        if not (u in ("0", "S", "FOUND", "FOUNDATION", "BASE") or any(k in pl.layer for k in ("独基", "基础", "短柱"))):
            continue
        try:
            poly = Polygon(pl.points)
            if not poly.is_valid:
                poly = poly.buffer(0)
            area = float(poly.area)
            mrr_area = float(poly.minimum_rotated_rectangle.area) or 1.0
        except Exception:
            continue
        if area / mrr_area < 0.85:
            continue
        cx_w, cy_w, w_mm, l_mm, rot = _extract_rect_params(poly)
        if not (900.0 <= min(w_mm, l_mm) and max(w_mm, l_mm) <= 9000.0):
            continue
        cx = round(cx_w - origin_offset.x_mm, 2)
        cy = round(cy_w - origin_offset.y_mm, 2)
        raw_rects.append((cx, cy, w_mm, l_mm, rot, pl.layer, pl.handle))

    # Deduplicate concentric footing steps: keep outermost pad rectangle around each center
    raw_rects.sort(key=lambda r: -(r[2] * r[3]))
    kept: list[tuple[float, float, float, float, float, str, str]] = []
    for item in raw_rects:
        cx, cy, *_ = item
        if any(math.hypot(cx - k[0], cy - k[1]) <= 300.0 for k in kept):
            continue
        kept.append(item)

    foundations: list[FoundationElement] = []
    unconfirmed: list[UnconfirmedItem] = []
    failures: list[RecognitionFailure] = []

    for idx, (cx, cy, w_mm, l_mm, rot, layer, handle) in enumerate(kept, 1):
        best_tag = None
        best_td = 3500.0
        tag_handle = None
        for tx, ty, code, th in fdn_tags:
            d = math.hypot(tx - cx, ty - cy)
            if d < best_td:
                best_td = d
                best_tag = code
                tag_handle = th

        # Also check nearest column
        col_code = ""
        best_cd = 1500.0
        for col in columns:
            d = math.hypot(col.center_mm.x_mm - cx, col.center_mm.y_mm - cy)
            if d < best_cd:
                best_cd = d
                col_code = col.code

        code = best_tag or f"DJ{idx}"
        sched = (foundation_schedule or {}).get(code) or (foundation_schedule or {}).get("*")
        thick_mm = float(sched["thickness_mm"]) if sched and sched.get("thickness_mm") else None

        # Match nearest base elevation text if any
        elev_offset = 0.0
        for ex, ey, ev in elev_tags:
            if math.hypot(ex - cx, ey - cy) <= 4000.0 and default_level_elev_mm is not None:
                elev_offset = round(ev - default_level_elev_mm, 2)
                break

        missing: list[str] = []
        if not thick_mm or thick_mm <= 0:
            missing.append("thickness_mm")
        if not default_level_name:
            missing.append("level_name")

        status = "confirmed" if not missing else "unconfirmed"
        all_handles = [handle] + ([tag_handle] if tag_handle else [])
        bid = make_business_id(project_id, "foundation", f"{sheet.metadata.sheet_id}:{code}:{round(cx)}_{round(cy)}")
        src = SourceRef(
            file=source_file,
            sheet_id=sheet.metadata.sheet_id,
            sheet_title=sheet.metadata.title,
            dxf_handles=all_handles,
            layer=layer,
            raw_text=f"{code} {int(round(w_mm))}x{int(round(l_mm))}",
            method="schedule_binding" if sched else "deterministic",
            confidence=1.0 if status == "confirmed" else 0.5,
            confirmation_status=status,
        )
        fnd = FoundationElement(
            business_id=bid,
            code=code,
            center_mm=Point2D(x_mm=cx, y_mm=cy),
            width_mm=w_mm,
            length_mm=l_mm,
            thickness_mm=float(thick_mm or 0.0),
            level_name=default_level_name or "UNCONFIRMED",
            elevation_offset_mm=elev_offset,
            rotation_deg=rot,
            column_code=col_code,
            source=src,
        )
        foundations.append(fnd)
        if missing:
            unconfirmed.append(
                UnconfirmedItem(
                    business_id=bid,
                    element_kind="foundation",
                    code=code,
                    reason="Pad foundation geometry detected without confirmed thickness or level.",
                    missing_fields=missing,
                    geometry_hint={"center_mm": {"x_mm": cx, "y_mm": cy}, "width_mm": w_mm, "length_mm": l_mm},
                    source=src,
                )
            )
            failures.append(
                RecognitionFailure(
                    failure_id=f"fdn_unconfirmed_{idx}",
                    stage="foundation_detection",
                    element_kind="foundation",
                    message=f"Foundation '{code}' missing {missing}",
                    dxf_handles=all_handles,
                    location_mm=Point2D(x_mm=cx, y_mm=cy),
                )
            )

    return foundations, unconfirmed, failures
