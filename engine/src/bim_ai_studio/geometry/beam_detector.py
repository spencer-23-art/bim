from __future__ import annotations

from collections import deque
import math

import networkx as nx
from shapely.geometry import LineString, Point

from bim_ai_studio.cad.sheet_splitter import SheetSlice
from bim_ai_studio.rules.cn_structural import load_structural_rules, parse_beam_tag
from bim_ai_studio.schema.models import (
    BeamElement,
    ColumnElement,
    Point2D,
    RecognitionFailure,
    SectionSpec,
    SourceRef,
    UnconfirmedItem,
    make_business_id,
)


def _is_beam_layer(layer: str, beam_layers: set[str]) -> bool:
    u = layer.upper()
    if any(noise in u for noise in ("REIN", "JZ", "TEXT", "NUM", "DIM", "LEAD", "_DE")) or any(
        noise in layer for noise in ("筋", "标注", "文字")
    ):
        return False
    return layer in beam_layers or u in beam_layers or "BEAM" in u or "梁" in layer


def _is_leader_layer(layer: str) -> bool:
    u = layer.upper()
    return "BEAM-JZ" in u or "DIM_LEAD" in u or "LEAD" in u


def _segment_angle_deg(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0


def _pair_parallel_beam_lines(
    segs: list[tuple[float, float, float, float, str, str]],
    *,
    min_width: float = 150.0,
    max_width: float = 1200.0,
    min_overlap: float = 500.0,
) -> tuple[list[tuple[float, float, float, float, float, list[str], str]], list[tuple[float, float, float, float, str, str]]]:
    """Pair double-line beam edges into centerlines with measured CAD widths; return remaining single lines."""
    used: set[int] = set()
    paired: list[tuple[float, float, float, float, float, list[str], str]] = []

    for i in range(len(segs)):
        if i in used:
            continue
        x1, y1, x2, y2, h1, lay1 = segs[i]
        l1 = LineString([(x1, y1), (x2, y2)])
        if l1.length < min_overlap:
            continue
        ang1 = _segment_angle_deg(x1, y1, x2, y2)
        ux = (x2 - x1) / l1.length
        uy = (y2 - y1) / l1.length

        best_j = -1
        best_dist = max_width + 1.0
        for j in range(i + 1, len(segs)):
            if j in used:
                continue
            bx1, by1, bx2, by2, h2, lay2 = segs[j]
            ang2 = _segment_angle_deg(bx1, by1, bx2, by2)
            diff = abs(ang1 - ang2)
            if min(diff, 180.0 - diff) > 2.0:
                continue
            l2 = LineString([(bx1, by1), (bx2, by2)])
            if l2.length < min_overlap:
                continue
            perp = abs((bx1 - x1) * uy - (by1 - y1) * ux)
            if not (min_width <= perp <= max_width):
                continue
            p1a, p1b = sorted([x1 * ux + y1 * uy, x2 * ux + y2 * uy])
            p2a, p2b = sorted([bx1 * ux + by1 * uy, bx2 * ux + by2 * uy])
            ov = min(p1b, p2b) - max(p1a, p2a)
            if ov < min_overlap:
                continue
            if perp < best_dist:
                best_dist = perp
                best_j = j

        if best_j >= 0:
            used.add(i)
            used.add(best_j)
            bx1, by1, bx2, by2, h2, _ = segs[best_j]
            p1a, p1b = sorted([x1 * ux + y1 * uy, x2 * ux + y2 * uy])
            p2a, p2b = sorted([bx1 * ux + by1 * uy, bx2 * ux + by2 * uy])
            s_min = max(p1a, p2a)
            s_max = min(p1b, p2b)
            n1 = x1 * (-uy) + y1 * ux
            n2 = bx1 * (-uy) + by1 * ux
            n_mid = (n1 + n2) / 2.0
            cx1 = s_min * ux + n_mid * (-uy)
            cy1 = s_min * uy + n_mid * ux
            cx2 = s_max * ux + n_mid * (-uy)
            cy2 = s_max * uy + n_mid * ux
            paired.append((cx1, cy1, cx2, cy2, round(best_dist, 1), [h1, h2], lay1))

    singles = [segs[k] for k in range(len(segs)) if k not in used]
    return paired, singles


def _split_line_at_columns(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    columns: list[ColumnElement],
    *,
    snap_radius_mm: float = 650.0,
) -> list[tuple[float, float, float, float, str | None, str | None]]:
    """Split continuous beam lines at column support nodes."""
    length = math.hypot(x2 - x1, y2 - y1)
    if length < 100.0:
        return []
    ux = (x2 - x1) / length
    uy = (y2 - y1) / length

    hits: list[tuple[float, str, float, float]] = []
    for col in columns:
        cx, cy = col.center_mm.x_mm, col.center_mm.y_mm
        t = (cx - x1) * ux + (cy - y1) * uy
        if -snap_radius_mm <= t <= length + snap_radius_mm:
            perp = abs((cx - x1) * uy - (cy - y1) * ux)
            col_r = max((col.section.width_mm or 400.0), (col.section.depth_mm or 400.0)) / 2.0 + 150.0
            if perp <= max(snap_radius_mm, col_r):
                hits.append((max(0.0, min(length, t)), col.business_id, cx, cy))

    if len(hits) < 2:
        start_col = hits[0][1] if hits and hits[0][0] <= snap_radius_mm else None
        end_col = hits[0][1] if hits and (length - hits[0][0]) <= snap_radius_mm else None
        return [(x1, y1, x2, y2, start_col, end_col)]

    hits.sort(key=lambda h: h[0])
    uniq: list[tuple[float, str, float, float]] = []
    for h in hits:
        if not uniq or abs(h[0] - uniq[-1][0]) > 400.0:
            uniq.append(h)

    spans: list[tuple[float, float, float, float, str | None, str | None]] = []
    for k in range(len(uniq) - 1):
        a = uniq[k]
        b = uniq[k + 1]
        if math.hypot(b[2] - a[2], b[3] - a[3]) >= 300.0:
            spans.append((a[2], a[3], b[2], b[3], a[1], b[1]))
    return spans or [(x1, y1, x2, y2, None, None)]


def _collinear_neighbors(
    idx_a: int,
    idx_b: int,
    spans: list[tuple[float, float, float, float, float | None, list[str], str, str | None, str | None]],
) -> bool:
    ax1, ay1, ax2, ay2, *_ = spans[idx_a]
    bx1, by1, bx2, by2, *_ = spans[idx_b]
    ang_a = _segment_angle_deg(ax1, ay1, ax2, ay2)
    ang_b = _segment_angle_deg(bx1, by1, bx2, by2)
    if min(abs(ang_a - ang_b), 180.0 - abs(ang_a - ang_b)) > 2.5:
        return False

    la = LineString([(ax1, ay1), (ax2, ay2)])
    if la.length < 1.0:
        return False
    ux = (ax2 - ax1) / la.length
    uy = (ay2 - ay1) / la.length
    # Normal offset of midpoint of B from line A
    bmx, bmy = (bx1 + bx2) / 2.0, (by1 + by2) / 2.0
    perp = abs((bmx - ax1) * uy - (bmy - ay1) * ux)
    if perp > 300.0:
        return False

    # Closest endpoint distance <= 1600 mm
    end_dists = [
        math.hypot(bx1 - ax1, by1 - ay1),
        math.hypot(bx1 - ax2, by1 - ay2),
        math.hypot(bx2 - ax1, by2 - ay1),
        math.hypot(bx2 - ax2, by2 - ay2),
    ]
    return min(end_dists) <= 1600.0


def detect_beams(
    sheet: SheetSlice,
    *,
    project_id: str,
    source_file: str,
    origin_offset: Point2D,
    columns: list[ColumnElement],
    default_reference_level: str | None,
    reference_level_elevation_mm: float | None = None,
    schedule_sections: dict[str, dict] | None = None,
) -> tuple[list[BeamElement], list[UnconfirmedItem], list[RecognitionFailure], dict[str, int]]:
    """Extract beam centerlines, resolve 22G101 leader + same-sheet + collinear span inheritance."""
    rules = load_structural_rules()
    beam_layers = set(rules["layer_conventions"]["beam_layers"])

    # 1. Parse all beam tags and collect same-sheet deterministic code -> unique section dictionary
    parsed_tags = []
    code_section_variants: dict[str, list[SectionSpec]] = {}
    for t in sheet.texts:
        tag = parse_beam_tag(t.text)
        if tag is not None:
            tx = t.x - origin_offset.x_mm
            ty = t.y - origin_offset.y_mm
            parsed_tags.append((tx, ty, t.rotation_deg % 180.0, tag, t.handle))
            if tag.section is not None and tag.section.is_dimensioned:
                code_section_variants.setdefault(tag.code, []).append(tag.section)

    unique_sheet_sections: dict[str, SectionSpec] = {}
    for code_key, secs in code_section_variants.items():
        suffixes = {s.type_suffix for s in secs}
        if len(suffixes) == 1:
            unique_sheet_sections[code_key] = secs[0]

    # Collect leader segments (e.g. BEAM-JZ-H) to map tags precisely onto beam centerlines
    leader_segs: list[tuple[float, float, float, float]] = []
    for ln in sheet.lines:
        if _is_leader_layer(ln.layer):
            x1 = ln.x1 - origin_offset.x_mm
            y1 = ln.y1 - origin_offset.y_mm
            x2 = ln.x2 - origin_offset.x_mm
            y2 = ln.y2 - origin_offset.y_mm
            if 200.0 <= math.hypot(x2 - x1, y2 - y1) <= 6000.0:
                leader_segs.append((x1, y1, x2, y2))

    # Build tag -> anchor points (text insertion + leader tip if linked)
    tag_anchors: list[tuple[float, float, float, object, str, tuple[float, float] | None]] = []
    for tx, ty, tang, tag, th in parsed_tags:
        anchor_pt: tuple[float, float] | None = None
        best_ld = 1000.0
        for lx1, ly1, lx2, ly2 in leader_segs:
            d1 = math.hypot(tx - lx1, ty - ly1)
            d2 = math.hypot(tx - lx2, ty - ly2)
            if d1 < best_ld:
                best_ld = d1
                anchor_pt = (lx2, ly2)
            if d2 < best_ld:
                best_ld = d2
                anchor_pt = (lx1, ly1)
        tag_anchors.append((tx, ty, tang, tag, th, anchor_pt))

    # 2. Collect raw beam line segments in local coordinates
    raw_segs: list[tuple[float, float, float, float, str, str]] = []
    for ln in sheet.lines:
        if _is_beam_layer(ln.layer, beam_layers):
            x1 = ln.x1 - origin_offset.x_mm
            y1 = ln.y1 - origin_offset.y_mm
            x2 = ln.x2 - origin_offset.x_mm
            y2 = ln.y2 - origin_offset.y_mm
            if math.hypot(x2 - x1, y2 - y1) >= 400.0:
                raw_segs.append((x1, y1, x2, y2, ln.handle, ln.layer))

    for pl in sheet.polylines:
        if not pl.closed and _is_beam_layer(pl.layer, beam_layers):
            for idx in range(len(pl.points) - 1):
                x1 = pl.points[idx][0] - origin_offset.x_mm
                y1 = pl.points[idx][1] - origin_offset.y_mm
                x2 = pl.points[idx + 1][0] - origin_offset.x_mm
                y2 = pl.points[idx + 1][1] - origin_offset.y_mm
                if math.hypot(x2 - x1, y2 - y1) >= 400.0:
                    raw_segs.append((x1, y1, x2, y2, pl.handle, pl.layer))

    paired_double, single_segs = _pair_parallel_beam_lines(raw_segs)
    cand_lines: list[tuple[float, float, float, float, float | None, list[str], str]] = []
    for x1, y1, x2, y2, width_mm, handles, layer in paired_double:
        cand_lines.append((x1, y1, x2, y2, width_mm, handles, layer))
    for x1, y1, x2, y2, handle, layer in single_segs:
        cand_lines.append((x1, y1, x2, y2, None, [handle], layer))

    graph = nx.Graph()
    for col in columns:
        graph.add_node(col.business_id, pos=(col.center_mm.x_mm, col.center_mm.y_mm), kind="column")

    spans_expanded: list[tuple[float, float, float, float, float | None, list[str], str, str | None, str | None]] = []
    for x1, y1, x2, y2, w_hint, handles, layer in cand_lines:
        for sx1, sy1, sx2, sy2, sc, ec in _split_line_at_columns(x1, y1, x2, y2, columns):
            spans_expanded.append((sx1, sy1, sx2, sy2, w_hint, handles, layer, sc, ec))
            if sc and ec:
                graph.add_edge(sc, ec)

    final_spans: list[tuple[float, float, float, float, float | None, list[str], str, str | None, str | None]] = []
    for sp in spans_expanded:
        mx, my = (sp[0] + sp[2]) / 2.0, (sp[1] + sp[3]) / 2.0
        ang = _segment_angle_deg(sp[0], sp[1], sp[2], sp[3])
        dup = False
        for ex in final_spans:
            emx, emy = (ex[0] + ex[2]) / 2.0, (ex[1] + ex[3]) / 2.0
            eang = _segment_angle_deg(ex[0], ex[1], ex[2], ex[3])
            if math.hypot(mx - emx, my - emy) <= 200.0 and min(abs(ang - eang), 180.0 - abs(ang - eang)) <= 3.0:
                dup = True
                break
        if not dup:
            final_spans.append(sp)

    # 3. Direct tag matching for each span (with leader anchor priority + widened search 2200 mm)
    span_bindings: list[dict | None] = [None] * len(final_spans)
    for idx, (x1, y1, x2, y2, w_hint, handles, layer, sc, ec) in enumerate(final_spans):
        line_geom = LineString([(x1, y1), (x2, y2)])
        beam_ang = _segment_angle_deg(x1, y1, x2, y2)

        best_tag = None
        best_score = 2400.0
        tag_handle = None
        for tx, ty, tang, tag, th, anchor_pt in tag_anchors:
            d_txt = float(line_geom.distance(Point(tx, ty)))
            d_anchor = float(line_geom.distance(Point(*anchor_pt))) if anchor_pt else 99999.0
            ang_diff = min(abs(beam_ang - tang), 180.0 - abs(beam_ang - tang))

            if d_anchor <= 250.0:
                score = d_anchor
            elif d_txt <= 2200.0:
                score = d_txt + (0.0 if ang_diff <= 15.0 else 450.0)
            else:
                continue

            if score < best_score:
                best_score = score
                best_tag = tag
                tag_handle = th

        if best_tag is not None:
            sec = best_tag.section
            method = "deterministic"
            if (sec is None or not sec.is_dimensioned) and best_tag.code in unique_sheet_sections:
                sec = unique_sheet_sections[best_tag.code]
                method = "same_sheet_code_inheritance"
            elif (sec is None or not sec.is_dimensioned) and schedule_sections and best_tag.code in schedule_sections:
                sched = schedule_sections[best_tag.code]
                if sched.get("width_mm") and sched.get("depth_mm"):
                    sec = SectionSpec(
                        shape="rectangular",
                        width_mm=float(sched["width_mm"]),
                        depth_mm=float(sched["depth_mm"]),
                        raw_text=str(sched.get("raw_text", best_tag.code)),
                    )
                    method = "schedule_binding"

            if best_tag.absolute_top_elevation_mm is not None and reference_level_elevation_mm is not None:
                z_off = round(best_tag.absolute_top_elevation_mm - reference_level_elevation_mm, 2)
            elif best_tag.elevation_offset_mm is not None:
                z_off = best_tag.elevation_offset_mm
            else:
                z_off = 0.0

            span_bindings[idx] = {
                "code": best_tag.code,
                "section": sec,
                "material": best_tag.material,
                "span_count": best_tag.span_count,
                "z_offset_mm": z_off,
                "raw_text": best_tag.raw_text,
                "tag_handle": tag_handle,
                "method": method,
            }

    # 4. Collinear multi-span / foundation continuous beam propagation (BFS)
    collinear_adj: list[list[int]] = [[] for _ in final_spans]
    for i in range(len(final_spans)):
        for j in range(i + 1, len(final_spans)):
            if _collinear_neighbors(i, j, final_spans):
                collinear_adj[i].append(j)
                collinear_adj[j].append(i)

    q: deque[int] = deque()
    for i, b in enumerate(span_bindings):
        if b is not None and b["section"] is not None and b["section"].is_dimensioned:
            if b["span_count"] > 1 or b["code"].startswith(("JLL", "WKL", "KL", "L")):
                q.append(i)

    inherited_count = 0
    while q:
        cur = q.popleft()
        cur_b = span_bindings[cur]
        assert cur_b is not None
        for nb in collinear_adj[cur]:
            if span_bindings[nb] is None:
                span_bindings[nb] = {
                    "code": cur_b["code"],
                    "section": cur_b["section"],
                    "material": cur_b["material"],
                    "span_count": cur_b["span_count"],
                    "z_offset_mm": cur_b["z_offset_mm"],
                    "raw_text": f"inherited:{cur_b['code']}",
                    "tag_handle": cur_b["tag_handle"],
                    "method": "collinear_span_inheritance",
                }
                inherited_count += 1
                q.append(nb)

    # 5. Assemble BeamElements & enforce Principle #6 + filter tiny unattached splice noise
    beams: list[BeamElement] = []
    unconfirmed: list[UnconfirmedItem] = []
    failures: list[RecognitionFailure] = []
    code_seq: dict[str, int] = {}

    for idx, (x1, y1, x2, y2, w_hint, handles, layer, sc, ec) in enumerate(final_spans, 1):
        binding = span_bindings[idx - 1]
        span_len = math.hypot(x2 - x1, y2 - y1)
        if binding is None and span_len < 1200.0 and sc is None and ec is None:
            # Short unattached detail/splice line, not a structural span
            continue

        code = binding["code"] if binding else f"BM_UNLABELED_{idx}"
        code_seq[code] = code_seq.get(code, 0) + 1
        span_idx = code_seq[code]

        section: SectionSpec | None = binding["section"] if binding else None
        material = binding["material"] if binding else "C30"
        z_offset = binding["z_offset_mm"] if binding else 0.0
        method = binding["method"] if binding else "deterministic"
        tag_handle = binding["tag_handle"] if binding else None
        raw_text = binding["raw_text"] if binding else ""

        missing_fields: list[str] = []
        if section is None or not section.is_dimensioned:
            section = SectionSpec(shape="unknown", width_mm=w_hint, depth_mm=None, raw_text=raw_text)
            missing_fields.append("section_dimensions")
        if not default_reference_level:
            missing_fields.append("reference_level")

        status = "confirmed" if not missing_fields else "unconfirmed"
        all_handles = handles + ([tag_handle] if tag_handle else [])
        bid = make_business_id(
            project_id,
            "beam",
            f"{sheet.metadata.sheet_id}:{code}:{round(x1)}_{round(y1)}_{round(x2)}_{round(y2)}_{default_reference_level or 'NONE'}",
        )
        src = SourceRef(
            file=source_file,
            sheet_id=sheet.metadata.sheet_id,
            sheet_title=sheet.metadata.title,
            dxf_handles=all_handles,
            layer=layer,
            raw_text=raw_text,
            method=method,
            confidence=1.0 if status == "confirmed" else 0.4,
            confirmation_status=status,
        )

        bm = BeamElement(
            business_id=bid,
            code=code,
            start_mm=Point2D(x_mm=round(x1, 2), y_mm=round(y1, 2)),
            end_mm=Point2D(x_mm=round(x2, 2), y_mm=round(y2, 2)),
            section=section,
            reference_level=default_reference_level or "UNCONFIRMED",
            z_offset_mm=z_offset,
            span_index=span_idx,
            span_count=binding["span_count"] if binding else 1,
            material=material,
            start_support_id=sc,
            end_support_id=ec,
            source=src,
        )
        beams.append(bm)

        if missing_fields:
            unconfirmed.append(
                UnconfirmedItem(
                    business_id=bid,
                    element_kind="beam",
                    code=code,
                    reason=(
                        "Beam geometry detected in CAD without confirmed section dimensions (b x h) or reference level; "
                        "auto-completion is forbidden by Principle #6."
                    ),
                    missing_fields=missing_fields,
                    geometry_hint={
                        "start_mm": {"x_mm": round(x1, 2), "y_mm": round(y1, 2)},
                        "end_mm": {"x_mm": round(x2, 2), "y_mm": round(y2, 2)},
                        "measured_plan_width_mm": w_hint,
                    },
                    source=src,
                )
            )
            failures.append(
                RecognitionFailure(
                    failure_id=f"beam_unconfirmed_{idx}",
                    stage="beam_detection",
                    element_kind="beam",
                    message=f"Beam '{code}' ({round(x1)},{round(y1)})->({round(x2)},{round(y2)}) missing {missing_fields}.",
                    dxf_handles=all_handles,
                    raw_text=raw_text,
                    location_mm=Point2D(x_mm=round((x1 + x2) / 2.0, 2), y_mm=round((y1 + y2) / 2.0, 2)),
                )
            )

    topo_stats = {
        "graph_nodes": graph.number_of_nodes(),
        "graph_edges": graph.number_of_edges(),
        "double_line_paired": len(paired_double),
        "single_line_candidates": len(single_segs),
        "collinear_inherited": inherited_count,
    }
    return beams, unconfirmed, failures, topo_stats
