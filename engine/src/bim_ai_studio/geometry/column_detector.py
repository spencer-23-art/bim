from __future__ import annotations

import math

from shapely.geometry import Polygon

from bim_ai_studio.cad.sheet_splitter import SheetSlice
from bim_ai_studio.rules.cn_structural import load_structural_rules, parse_column_tag
from bim_ai_studio.schema.models import (
    ColumnElement,
    GridElement,
    Point2D,
    RecognitionFailure,
    SectionSpec,
    SourceRef,
    UnconfirmedItem,
    make_business_id,
)


def _is_column_layer(layer: str, col_layers: set[str]) -> bool:
    u = layer.upper()
    if layer in col_layers or u in col_layers:
        return True
    if "COLU" in u or u == "COLUMN" or "柱_主零件" in layer or "柱_混凝土" in layer:
        return True
    return False


def _nearest_grid_intersection(cx: float, cy: float, grids: list[GridElement], tol: float = 650.0) -> str:
    best_v = None
    best_vd = tol
    best_h = None
    best_hd = tol
    for g in grids:
        if g.orientation == "vertical":
            d = abs(cx - g.start_mm.x_mm)
            if d <= best_vd:
                best_vd = d
                best_v = g.name
        elif g.orientation == "horizontal":
            d = abs(cy - g.start_mm.y_mm)
            if d <= best_hd:
                best_hd = d
                best_h = g.name
    if best_v and best_h:
        return f"{best_v}x{best_h}"
    return best_v or best_h or ""


def _extract_rect_params(poly: Polygon) -> tuple[float, float, float, float, float]:
    """Return (cx, cy, width_mm, depth_mm, rotation_deg) from Shapely minimum_rotated_rectangle."""
    mrr = poly.minimum_rotated_rectangle
    coords = list(mrr.exterior.coords)
    cx = float(poly.centroid.x)
    cy = float(poly.centroid.y)
    e0 = (coords[1][0] - coords[0][0], coords[1][1] - coords[0][1])
    e1 = (coords[2][0] - coords[1][0], coords[2][1] - coords[1][1])
    l0 = math.hypot(*e0)
    l1 = math.hypot(*e1)

    # Align width_mm to local X-like edge and depth_mm to Y-like edge when axis-aligned
    a0 = abs(math.degrees(math.atan2(e0[1], e0[0]))) % 180.0
    if a0 <= 45.0 or a0 >= 135.0:
        width_mm, depth_mm = l0, l1
        rot_deg = math.degrees(math.atan2(e0[1], e0[0]))
    else:
        width_mm, depth_mm = l1, l0
        rot_deg = math.degrees(math.atan2(e1[1], e1[0]))

    # Normalize rotation into [-90, 90)
    while rot_deg >= 90.0:
        rot_deg -= 180.0
    while rot_deg < -90.0:
        rot_deg += 180.0
    if abs(rot_deg) < 0.05:
        rot_deg = 0.0
    return cx, cy, round(width_mm, 1), round(depth_mm, 1), round(rot_deg, 2)


def _cluster_coords(vals: list[float], tol: float = 2.0) -> list[float]:
    if not vals:
        return []
    s = sorted(vals)
    clusters: list[list[float]] = [[s[0]]]
    for v in s[1:]:
        if v - clusters[-1][-1] <= tol:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [sum(c) / len(c) for c in clusters]


def _extract_h_steel_section(
    points: list[tuple[float, float]],
    cx_w: float,
    cy_w: float,
    rot_deg: float,
) -> SectionSpec | None:
    """Extract H-steel (d, bf, tw, tf) from a 12-20 vertex symmetric I/H-section CAD polyline."""
    rad = math.radians(-rot_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    lx: list[float] = []
    ly: list[float] = []
    for x, y in points:
        dx, dy = x - cx_w, y - cy_w
        lx.append(dx * cos_a - dy * sin_a)
        ly.append(dx * sin_a + dy * cos_a)

    ux = _cluster_coords(lx, tol=2.0)
    uy = _cluster_coords(ly, tol=2.0)
    if len(ux) < 4 or len(uy) < 4:
        return None

    span_x = ux[-1] - ux[0]
    span_y = uy[-1] - uy[0]

    # Identify web axis vs flange axis by finding which axis has thin central web pair near 0
    def _try_orientation(flange_coords: list[float], depth_coords: list[float], bf_val: float, d_val: float) -> SectionSpec | None:
        # Web thickness = innermost symmetric pair around 0 along flange axis
        neg_f = [v for v in flange_coords if v < -0.5]
        pos_f = [v for v in flange_coords if v > 0.5]
        if not neg_f or not pos_f:
            return None
        tw = round(pos_f[0] - neg_f[-1], 1)
        # Flange thickness = outer flange face minus inner flange face at ends of depth axis
        tf_top = round(depth_coords[-1] - depth_coords[-2], 1)
        tf_bot = round(depth_coords[1] - depth_coords[0], 1)
        tf = round((tf_top + tf_bot) / 2.0, 1)
        if not (4.0 <= tw <= 60.0 and 4.0 <= tf <= 80.0):
            return None
        if abs(tf_top - tf_bot) > 4.0:
            return None
        if tw >= bf_val * 0.45 or tf * 2.0 >= d_val * 0.6:
            return None
        bf_r = round(bf_val, 1)
        d_r = round(d_val, 1)
        return SectionSpec(
            shape="h_steel",
            width_mm=bf_r,
            depth_mm=d_r,
            web_thickness_mm=tw,
            flange_thickness_mm=tf,
            raw_text=f"H{int(round(d_r))}x{int(round(bf_r))}x{int(round(tw))}x{int(round(tf))}",
        )

    # Standard vertical web in local coords (flanges along X, web height along Y)
    sec = _try_orientation(ux, uy, span_x, span_y)
    if sec is not None:
        return sec
    # Rotated 90 deg (flanges along Y, web height along X)
    return _try_orientation(uy, ux, span_y, span_x)


def detect_columns(
    sheet: SheetSlice,
    *,
    project_id: str,
    source_file: str,
    origin_offset: Point2D,
    grids: list[GridElement],
    default_base_level: str | None,
    default_top_level: str | None,
    schedule_sections: dict[str, dict] | None = None,
) -> tuple[list[ColumnElement], list[UnconfirmedItem], list[RecognitionFailure]]:
    """Extract structural columns from closed CAD column polylines and bind column tags."""
    rules = load_structural_rules()
    col_layers = set(rules["layer_conventions"]["column_layers"])
    ignored_pedestal = set(rules["layer_conventions"]["pedestal_ignored_layers"])
    tol = rules["tolerances"]

    min_area = float(tol["min_column_side_mm"]) ** 2
    max_area = float(tol["max_column_side_mm"]) ** 2

    # Parse column tag texts first
    parsed_tags = []
    for t in sheet.texts:
        tag = parse_column_tag(t.text)
        if tag is not None:
            parsed_tags.append((t.x - origin_offset.x_mm, t.y - origin_offset.y_mm, tag, t.handle))

    # Extract closed column polygons (prioritize inner column shaft over outer pedestal layers)
    raw_cands: list[tuple[int, float, float, SectionSpec, float, str, str]] = []
    for pl in sheet.polylines:
        if not pl.closed or len(pl.points) < 4:
            continue
        if not _is_column_layer(pl.layer, col_layers):
            continue
        try:
            poly = Polygon(pl.points)
            if not poly.is_valid:
                poly = poly.buffer(0)
            area = float(poly.area)
            mrr = poly.minimum_rotated_rectangle
            mrr_area = float(mrr.area)
        except Exception:
            continue
        if not (min_area <= mrr_area <= max_area) or area <= 0.0:
            continue
        ratio = area / mrr_area
        cx_w, cy_w, w_mm, d_mm, rot = _extract_rect_params(poly)
        cx = round(cx_w - origin_offset.x_mm, 2)
        cy = round(cy_w - origin_offset.y_mm, 2)

        poly_section: SectionSpec | None = None
        if ratio >= 0.85:
            poly_section = SectionSpec(
                shape="rectangular",
                width_mm=w_mm,
                depth_mm=d_mm,
                raw_text=f"{int(round(w_mm))}x{int(round(d_mm))}",
            )
        elif 12 <= len(pl.points) <= 20 and 0.08 <= ratio <= 0.65:
            poly_section = _extract_h_steel_section(pl.points, cx_w, cy_w, rot)

        if poly_section is None:
            continue

        priority = 1 if pl.layer in ignored_pedestal else 0
        raw_cands.append((priority, cx, cy, poly_section, rot, pl.layer, pl.handle))

    # Deduplicate overlapping polygons (prefer priority 0 over pedestal layer 1)
    raw_cands.sort(key=lambda c: (c[0], c[1], c[2]))
    deduped: list[tuple[int, float, float, SectionSpec, float, str, str]] = []
    for item in raw_cands:
        _, cx, cy, *_ = item
        if any(math.hypot(cx - d[1], cy - d[2]) <= 80.0 for d in deduped):
            continue
        deduped.append(item)

    columns: list[ColumnElement] = []
    unconfirmed: list[UnconfirmedItem] = []
    failures: list[RecognitionFailure] = []
    code_counter: dict[str, int] = {}

    for idx, (_, cx, cy, poly_section, rot, layer, handle) in enumerate(deduped, 1):
        # Find nearest column tag within 2500 mm
        best_tag = None
        best_d = 2500.0
        tag_handle = None
        for tx, ty, tag, th in parsed_tags:
            d = math.hypot(tx - cx, ty - cy)
            if d < best_d:
                best_d = d
                best_tag = tag
                tag_handle = th

        base_code = best_tag.code if best_tag else f"Z{idx}"
        code_counter[base_code] = code_counter.get(base_code, 0) + 1
        grid_inter = _nearest_grid_intersection(cx, cy, grids)

        section = poly_section
        material = "Q355B" if section.shape == "h_steel" else (best_tag.material if best_tag else "C30")
        handles = [handle] + ([tag_handle] if tag_handle else [])

        if schedule_sections and base_code in schedule_sections:
            sched = schedule_sections[base_code]
            if sched.get("shape") == "h_steel":
                section = SectionSpec(
                    shape="h_steel",
                    width_mm=float(sched["width_mm"]),
                    depth_mm=float(sched["depth_mm"]),
                    web_thickness_mm=float(sched["web_thickness_mm"]),
                    flange_thickness_mm=float(sched["flange_thickness_mm"]),
                    raw_text=str(sched.get("raw_text", base_code)),
                )
                material = str(sched.get("material", "Q355B"))

        # Check level confirmation (Principle #6: do NOT invent missing levels)
        missing_fields: list[str] = []
        if not default_base_level:
            missing_fields.append("base_level")
        if not default_top_level:
            missing_fields.append("top_level")

        status = "confirmed" if not missing_fields else "unconfirmed"
        bid = make_business_id(
            project_id,
            "column",
            f"{sheet.metadata.sheet_id}:{base_code}:{round(cx)}_{round(cy)}_{default_base_level or 'NONE'}",
        )
        src = SourceRef(
            file=source_file,
            sheet_id=sheet.metadata.sheet_id,
            sheet_title=sheet.metadata.title,
            dxf_handles=handles,
            layer=layer,
            raw_text=best_tag.raw_text if best_tag else section.raw_text,
            confidence=1.0 if best_tag else 0.85,
            confirmation_status=status,
        )

        col = ColumnElement(
            business_id=bid,
            code=base_code,
            center_mm=Point2D(x_mm=cx, y_mm=cy),
            section=section,
            rotation_deg=rot,
            base_level=default_base_level or "UNCONFIRMED",
            top_level=default_top_level or "UNCONFIRMED",
            material=material,
            grid_intersection=grid_inter,
            source=src,
        )
        columns.append(col)

        if missing_fields:
            unconfirmed.append(
                UnconfirmedItem(
                    business_id=bid,
                    element_kind="column",
                    code=base_code,
                    reason="Missing confirmed base_level or top_level from elevation input.",
                    missing_fields=missing_fields,
                    geometry_hint={"center_mm": {"x_mm": cx, "y_mm": cy}, "section": section.model_dump()},
                    source=src,
                )
            )
            failures.append(
                RecognitionFailure(
                    failure_id=f"col_lvl_{idx}",
                    stage="column_detection",
                    element_kind="column",
                    message=f"Column {base_code} at ({cx},{cy}) lacks confirmed levels: {missing_fields}",
                    dxf_handles=handles,
                    location_mm=Point2D(x_mm=cx, y_mm=cy),
                )
            )

    return columns, unconfirmed, failures
