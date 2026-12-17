from __future__ import annotations

import math

from bim_ai_studio.cad.dxf_parser import DxfLineEntity
from bim_ai_studio.cad.sheet_splitter import SheetSlice
from bim_ai_studio.rules.cn_structural import is_valid_axis_label, load_structural_rules
from bim_ai_studio.schema.models import (
    GridElement,
    Point2D,
    RecognitionFailure,
    SourceRef,
    make_business_id,
)


def _is_axis_layer(layer: str, axis_layers: set[str]) -> bool:
    u = layer.upper()
    if any(noise in u for noise in ("DIM", "NUM", "TEXT", "SYMB", "LEAD")) or any(
        noise in layer for noise in ("标注", "尺寸", "文字")
    ):
        return False
    return layer in axis_layers or u in axis_layers or "AXIS" in u or "轴" in layer or u == "DOTE"


def _merge_1d_axis_lines(
    segments: list[tuple[float, float, float, str]],
    *,
    coord_tol: float = 15.0,
) -> list[tuple[float, float, float, list[str]]]:
    """Merge collinear horizontal or vertical segments sharing almost identical anchor coord."""
    if not segments:
        return []
    segments.sort(key=lambda s: s[0])
    groups: list[list[tuple[float, float, float, str]]] = []
    for seg in segments:
        if not groups or abs(seg[0] - groups[-1][0][0]) > coord_tol:
            groups.append([seg])
        else:
            groups[-1].append(seg)
    merged: list[tuple[float, float, float, list[str]]] = []
    for grp in groups:
        anchor = sum(s[0] for s in grp) / len(grp)
        smin = min(s[1] for s in grp)
        smax = max(s[2] for s in grp)
        handles = list(dict.fromkeys(s[3] for s in grp))
        merged.append((anchor, smin, smax, handles))
    return merged


def detect_grids(
    sheet: SheetSlice,
    *,
    project_id: str,
    source_file: str,
) -> tuple[list[GridElement], Point2D, list[RecognitionFailure]]:
    """Detect structural grids, bind axis labels deterministically, and compute local origin offset."""
    rules = load_structural_rules()
    axis_layers = set(rules["layer_conventions"]["axis_layers"])
    snap_tol = float(rules["tolerances"]["max_axis_snap_dist_mm"])
    failures: list[RecognitionFailure] = []

    # Gather candidate axis lines from LINE + 2-point LWPOLYLINE on axis layers
    raw_lines: list[DxfLineEntity] = list(sheet.lines)
    for pl in sheet.polylines:
        if _is_axis_layer(pl.layer, axis_layers) and len(pl.points) == 2 and not pl.closed:
            raw_lines.append(
                DxfLineEntity(
                    handle=pl.handle,
                    layer=pl.layer,
                    x1=pl.points[0][0],
                    y1=pl.points[0][1],
                    x2=pl.points[1][0],
                    y2=pl.points[1][1],
                    block_path=pl.block_path,
                )
            )

    vert_segs: list[tuple[float, float, float, str]] = []
    horiz_segs: list[tuple[float, float, float, str]] = []
    angled_lines: list[DxfLineEntity] = []

    for ln in raw_lines:
        if not _is_axis_layer(ln.layer, axis_layers):
            continue
        dx = ln.x2 - ln.x1
        dy = ln.y2 - ln.y1
        length = math.hypot(dx, dy)
        if length < 1500.0:
            continue
        angle = abs(math.degrees(math.atan2(dy, dx))) % 180.0
        if angle <= 1.0 or angle >= 179.0:
            y_avg = (ln.y1 + ln.y2) / 2.0
            horiz_segs.append((y_avg, min(ln.x1, ln.x2), max(ln.x1, ln.x2), ln.handle))
        elif 89.0 <= angle <= 91.0:
            x_avg = (ln.x1 + ln.x2) / 2.0
            vert_segs.append((x_avg, min(ln.y1, ln.y2), max(ln.y1, ln.y2), ln.handle))
        else:
            angled_lines.append(ln)

    merged_v = _merge_1d_axis_lines(vert_segs)
    merged_h = _merge_1d_axis_lines(horiz_segs)

    # Collect axis label candidates: Strategy A (block bubbles) + Strategy B (circle + text)
    bubble_cands: list[tuple[float, float, str, str]] = []
    for b in sheet.axis_bubbles:
        if is_valid_axis_label(b.label):
            bubble_cands.append((b.x, b.y, b.label, b.handle))

    if not bubble_cands:
        for c in sheet.circles:
            if 180.0 <= c.radius <= 800.0:
                best_txt = None
                best_d = c.radius * 0.9
                for t in sheet.texts:
                    if is_valid_axis_label(t.text):
                        d = math.hypot(t.x - c.cx, t.y - c.cy)
                        if d <= best_d:
                            best_d = d
                            best_txt = t
                if best_txt is not None:
                    bubble_cands.append((c.cx, c.cy, best_txt.text, c.handle))

    # Determine local origin = intersection of leftmost vertical grid and bottommost horizontal grid
    origin_x = merged_v[0][0] if merged_v else (sheet.metadata.bbox.min_x)
    origin_y = merged_h[0][0] if merged_h else (sheet.metadata.bbox.min_y)
    origin_offset = Point2D(x_mm=round(origin_x, 2), y_mm=round(origin_y, 2))

    grids: list[GridElement] = []
    used_names: dict[str, int] = {}

    def _unique_name(base: str) -> str:
        if base not in used_names:
            used_names[base] = 1
            return base
        used_names[base] += 1
        return f"{base}_{used_names[base]}"

    # Bind vertical grids (constant X)
    for idx, (x_val, y_min, y_max, handles) in enumerate(merged_v, 1):
        matched_labels: list[tuple[float, str, str]] = []
        for bx, by, lbl, bh in bubble_cands:
            perp_d = abs(bx - x_val)
            if perp_d <= snap_tol and (y_min - 8000.0) <= by <= (y_max + 8000.0):
                matched_labels.append((perp_d, lbl, bh))
        matched_labels.sort(key=lambda m: m[0])
        if matched_labels:
            label = matched_labels[0][1]
            handles = handles + [matched_labels[0][2]]
            conf = 1.0
        else:
            label = f"V{idx}"
            conf = 0.65
            failures.append(
                RecognitionFailure(
                    failure_id=f"grid_lbl_v_{idx}",
                    stage="grid_detection",
                    element_kind="grid",
                    message=f"Vertical grid at X={round(x_val - origin_x, 1)} mm had no matching axis bubble; assigned provisional '{label}'.",
                    dxf_handles=handles,
                    location_mm=Point2D(x_mm=round(x_val - origin_x, 2), y_mm=round(y_min - origin_y, 2)),
                )
            )
        final_name = _unique_name(label)
        grids.append(
            GridElement(
                business_id=make_business_id(project_id, "grid", f"{sheet.metadata.sheet_id}:V:{final_name}:{round(x_val - origin_x, 1)}"),
                name=final_name,
                orientation="vertical",
                start_mm=Point2D(x_mm=round(x_val - origin_x, 2), y_mm=round(y_min - origin_y, 2)),
                end_mm=Point2D(x_mm=round(x_val - origin_x, 2), y_mm=round(y_max - origin_y, 2)),
                source=SourceRef(
                    file=source_file,
                    sheet_id=sheet.metadata.sheet_id,
                    sheet_title=sheet.metadata.title,
                    dxf_handles=handles,
                    layer="AXIS",
                    raw_text=label,
                    confidence=conf,
                    confirmation_status="confirmed",
                ),
            )
        )

    # Bind horizontal grids (constant Y)
    for idx, (y_val, x_min, x_max, handles) in enumerate(merged_h, 1):
        matched_labels = []
        for bx, by, lbl, bh in bubble_cands:
            perp_d = abs(by - y_val)
            if perp_d <= snap_tol and (x_min - 8000.0) <= bx <= (x_max + 8000.0):
                matched_labels.append((perp_d, lbl, bh))
        matched_labels.sort(key=lambda m: m[0])
        if matched_labels:
            label = matched_labels[0][1]
            handles = handles + [matched_labels[0][2]]
            conf = 1.0
        else:
            label = f"H{idx}"
            conf = 0.65
            failures.append(
                RecognitionFailure(
                    failure_id=f"grid_lbl_h_{idx}",
                    stage="grid_detection",
                    element_kind="grid",
                    message=f"Horizontal grid at Y={round(y_val - origin_y, 1)} mm had no matching axis bubble; assigned provisional '{label}'.",
                    dxf_handles=handles,
                    location_mm=Point2D(x_mm=round(x_min - origin_x, 2), y_mm=round(y_val - origin_y, 2)),
                )
            )
        final_name = _unique_name(label)
        grids.append(
            GridElement(
                business_id=make_business_id(project_id, "grid", f"{sheet.metadata.sheet_id}:H:{final_name}:{round(y_val - origin_y, 1)}"),
                name=final_name,
                orientation="horizontal",
                start_mm=Point2D(x_mm=round(x_min - origin_x, 2), y_mm=round(y_val - origin_y, 2)),
                end_mm=Point2D(x_mm=round(x_max - origin_x, 2), y_mm=round(y_val - origin_y, 2)),
                source=SourceRef(
                    file=source_file,
                    sheet_id=sheet.metadata.sheet_id,
                    sheet_title=sheet.metadata.title,
                    dxf_handles=handles,
                    layer="AXIS",
                    raw_text=label,
                    confidence=conf,
                    confirmation_status="confirmed",
                ),
            )
        )

    for idx, ln in enumerate(angled_lines, 1):
        name = _unique_name(f"AG{idx}")
        grids.append(
            GridElement(
                business_id=make_business_id(project_id, "grid", f"{sheet.metadata.sheet_id}:A:{name}"),
                name=name,
                orientation="angled",
                start_mm=Point2D(x_mm=round(ln.x1 - origin_x, 2), y_mm=round(ln.y1 - origin_y, 2)),
                end_mm=Point2D(x_mm=round(ln.x2 - origin_x, 2), y_mm=round(ln.y2 - origin_y, 2)),
                source=SourceRef(
                    file=source_file,
                    sheet_id=sheet.metadata.sheet_id,
                    sheet_title=sheet.metadata.title,
                    dxf_handles=[ln.handle],
                    layer=ln.layer,
                    confidence=0.85,
                    confirmation_status="confirmed",
                ),
            )
        )

    return grids, origin_offset, failures
