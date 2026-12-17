"""Parametric CadQuery BREP generators for GY10117 special ductwork transitions
(天圆地方 / 大小头变径) and GY10111 HG/T 21629 welded large-pipe shoes (RS10101 / RS10102).
"""

from __future__ import annotations

import math
from typing import Iterable

import cadquery as cq

from bim_ai_studio.cadquery_models.common import (
    PartBucket,
    box_at,
    box_z,
    cyl_pts,
)


def _ortho_frame(normal: tuple[float, float, float]) -> tuple[cq.Vector, cq.Vector, cq.Vector]:
    n = cq.Vector(*normal).normalized()
    if abs(n.z) >= 0.9:
        u = cq.Vector(1.0, 0.0, 0.0)
        v = n.cross(u).normalized()
        return n, u, v
    # Horizontal plane normal -> u is horizontal transverse, v is vertical (+Z)
    v = cq.Vector(0.0, 0.0, 1.0)
    u = v.cross(n).normalized()
    return n, u, v


def _loft_section_rect_to_circle(
    p_rect: tuple[float, float, float],
    n_rect: tuple[float, float, float],
    rect_u: float,
    rect_v: float,
    p_circ: tuple[float, float, float],
    n_circ: tuple[float, float, float],
    circ_r: float,
) -> cq.Solid:
    """Create a guaranteed twist-free solid loft from a rectangle to a circle via aligned 32-vertex rings."""
    nr, ur, vr = _ortho_frame(n_rect)
    nc, uc, vc = _ortho_frame(n_circ)
    _ = (nr, nc)

    if uc.dot(ur) < 0.0:
        uc = uc * -1.0
    if vc.dot(vr) < 0.0:
        vc = vc * -1.0

    n_pts = 32
    hu, hv = 0.5 * rect_u, 0.5 * rect_v
    pts_r: list[cq.Vector] = []
    pts_c: list[cq.Vector] = []
    pr_vec = cq.Vector(*p_rect)
    pc_vec = cq.Vector(*p_circ)
    for i in range(n_pts):
        ang = 2.0 * math.pi * (i / n_pts)
        ca, sa = math.cos(ang), math.sin(ang)
        scale = min(hu / max(abs(ca), 1e-6), hv / max(abs(sa), 1e-6))
        pts_r.append(pr_vec + ur * (ca * scale) + vr * (sa * scale))
        pts_c.append(pc_vec + uc * (ca * circ_r) + vc * (sa * circ_r))
    wr_poly = cq.Wire.makePolygon(pts_r + [pts_r[0]])
    wc_poly = cq.Wire.makePolygon(pts_c + [pts_c[0]])
    return cq.Solid.makeLoft([wr_poly, wc_poly], ruled=True)


def add_rect_flange_and_bolts(
    b: PartBucket,
    center: tuple[float, float, float],
    normal: tuple[float, float, float],
    w_u: float,
    h_v: float,
    flange_w: float = 55.0,
    thick: float = 24.0,
) -> None:
    """Place a bolted rectangular steel flange ring perpendicular to `normal`."""
    n, u, v = _ortho_frame(normal)
    pl = cq.Plane(origin=cq.Vector(*center) - n * (0.5 * thick), xDir=u, normal=n)
    outer = cq.Workplane(pl).rect(w_u + 2.0 * flange_w, h_v + 2.0 * flange_w).extrude(thick).val()
    b.add("EQUIP_FLANGE", outer)
    # Corner + edge bolts
    c_vec = cq.Vector(*center)
    bu, bv = 0.5 * (w_u + flange_w), 0.5 * (h_v + flange_w)
    for su in (-1.0, 0.0, 1.0):
        for sv in (-1.0, 0.0, 1.0):
            if su == 0.0 and sv == 0.0:
                continue
            bp = c_vec + u * (su * bu) + v * (sv * bv)
            b.add(
                "EQUIP_BOLT",
                cyl_pts(
                    (bp.x - n.x * 26.0, bp.y - n.y * 26.0, bp.z - n.z * 26.0),
                    (bp.x + n.x * 26.0, bp.y + n.y * 26.0, bp.z + n.z * 26.0),
                    11.0,
                ),
            )


def build_rect_to_round_transition(
    p_rect: tuple[float, float, float],
    n_rect: tuple[float, float, float],
    rect_u: float,
    rect_v: float,
    p_circ: tuple[float, float, float],
    n_circ: tuple[float, float, float],
    round_od: float,
    body_mat: str = "EQUIP_CS_VESSEL",
    bucket: PartBucket | None = None,
) -> PartBucket:
    """Build a GY10117 square-to-round duct transition (天圆地方) + mating flanges."""
    b = bucket if bucket is not None else PartBucket()
    r_c = 0.5 * round_od
    solid = _loft_section_rect_to_circle(p_rect, n_rect, rect_u, rect_v, p_circ, n_circ, r_c)
    b.add(body_mat, solid)
    add_rect_flange_and_bolts(b, p_rect, n_rect, rect_u, rect_v)
    nc = cq.Vector(*n_circ).normalized()
    b.add_flanged_collar(
        (p_circ[0] - nc.x * 24.0, p_circ[1] - nc.y * 24.0, p_circ[2] - nc.z * 24.0),
        (p_circ[0] + nc.x * 24.0, p_circ[1] + nc.y * 24.0, p_circ[2] + nc.z * 24.0),
        r_c,
        n_bolts=12,
    )
    return b


def build_dual_rect_to_round_transition(
    p_rect_a: tuple[float, float, float],
    rect_a_uv: tuple[float, float],
    p_rect_b: tuple[float, float, float],
    rect_b_uv: tuple[float, float],
    n_rect: tuple[float, float, float],
    p_circ: tuple[float, float, float],
    n_circ: tuple[float, float, float],
    round_od: float,
    body_mat: str = "EQUIP_CS_VESSEL",
) -> PartBucket:
    """Twin rectangular inlets merging to a single circular duct header (D10103 <-> TG-10132)."""
    b = PartBucket()
    r_c = 0.5 * round_od
    nr = cq.Vector(*n_rect).normalized()
    nc = cq.Vector(*n_circ).normalized()
    # Loft both rectangular ports smoothly into the common round header ring
    p_mid = (
        p_circ[0] - nc.x * 160.0,
        p_circ[1] - nc.y * 160.0,
        p_circ[2] - nc.z * 160.0,
    )
    b.add(body_mat, _loft_section_rect_to_circle(p_rect_a, n_rect, rect_a_uv[0], rect_a_uv[1], p_mid, n_circ, r_c * 0.96))
    b.add(body_mat, _loft_section_rect_to_circle(p_rect_b, n_rect, rect_b_uv[0], rect_b_uv[1], p_mid, n_circ, r_c * 0.96))
    b.add(body_mat, cyl_pts(p_mid, p_circ, r_c))
    add_rect_flange_and_bolts(b, p_rect_a, n_rect, rect_a_uv[0], rect_a_uv[1])
    add_rect_flange_and_bolts(b, p_rect_b, n_rect, rect_b_uv[0], rect_b_uv[1])
    b.add_flanged_collar(
        (p_circ[0] - nc.x * 24.0, p_circ[1] - nc.y * 24.0, p_circ[2] - nc.z * 24.0),
        (p_circ[0] + nc.x * 24.0, p_circ[1] + nc.y * 24.0, p_circ[2] + nc.z * 24.0),
        r_c,
        n_bolts=16,
    )
    _ = nr
    return b


def build_pipe_reducer_spool(
    p_a: tuple[float, float, float],
    p_b: tuple[float, float, float],
    od_a: float,
    od_b: float,
    body_mat: str = "EQUIP_CS_VESSEL",
    n_bolts: int = 12,
) -> PartBucket:
    """Bolted flanged concentric/eccentric circular reducer (GY10117 变径短节)."""
    b = PartBucket()
    va, vb = cq.Vector(*p_a), cq.Vector(*p_b)
    d = vb - va
    if d.Length < 40.0:
        # Short mating flange spool along centerline
        n = d.normalized() if d.Length > 1.0 else cq.Vector(0.0, 1.0, 0.0)
        p0 = (va.x - n.x * 40.0, va.y - n.y * 40.0, va.z - n.z * 40.0)
        p1 = (vb.x + n.x * 40.0, vb.y + n.y * 40.0, vb.z + n.z * 40.0)
        b.add(body_mat, cyl_pts(p0, p1, 0.5 * max(od_a, od_b)))
        b.add_flanged_collar(p0, p1, 0.5 * max(od_a, od_b), n_bolts=n_bolts)
        return b

    n = d.normalized()
    _, u, _ = _ortho_frame((n.x, n.y, n.z))
    wa = cq.Workplane(cq.Plane(origin=va, xDir=u, normal=n)).circle(0.5 * od_a).wires().val()
    wb = cq.Workplane(cq.Plane(origin=vb, xDir=u, normal=n)).circle(0.5 * od_b).wires().val()
    b.add(body_mat, cq.Solid.makeLoft([wa, wb], ruled=True))
    b.add_flanged_collar(p_a, (va.x + n.x * 24.0, va.y + n.y * 24.0, va.z + n.z * 24.0), 0.5 * od_a, n_bolts=n_bolts)
    b.add_flanged_collar((vb.x - n.x * 24.0, vb.y - n.y * 24.0, vb.z - n.z * 24.0), p_b, 0.5 * od_b, n_bolts=n_bolts)
    return b


def build_welded_pipe_shoe_j3_800(
    shoe_h_mm: float = 440.0,
    length_mm: float = 300.0,
    pipe_od_mm: float = 813.0,
) -> PartBucket:
    """HG/T 21629 J3-800 welded sliding pipe shoe (RS10101 H=440, RS10102 H=340).
    Local origin (0, 0, 0) sits flush on steel beam GL1/GCL1 top (EL 7.260m).
    Pipe axis runs along X (length_mm=300 along X; curved cradle top meets pipe bottom at Z=shoe_h_mm).
    """
    b = PartBucket()
    r_pipe = 0.5 * pipe_od_mm
    # Bottom sliding shoe plate (Z=0..16, wide enough to seat securely on HN400/HN300 flange)
    base_w_y = 260.0
    b.add("EQUIP_FLANGE", box_z(0.0, 0.0, 0.0, 16.0, length_mm, base_w_y))
    # Twin longitudinal vertical web plates (along X) rising up to pipe cradle height
    web_h = max(140.0, shoe_h_mm - 20.0)
    for sy in (-75.0, 75.0):
        b.add("EQUIP_FRAME", box_z(0.0, sy, 16.0, shoe_h_mm + 12.0, length_mm - 20.0, 14.0))
    # End & center transverse stiffener ribs
    for sx in (-0.5 * length_mm + 24.0, 0.0, 0.5 * length_mm - 24.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 16.0, shoe_h_mm - 8.0, 12.0, base_w_y - 24.0))
    # Curved top saddle arc (Arc cradle extruded along X, bottom center at Z=shoe_h_mm)
    r_in = r_pipe
    r_out = r_pipe + 14.0
    z_center = shoe_h_mm + r_pipe
    arc_deg = 52.0
    pts_arc: list[tuple[float, float]] = []
    for k in range(13):
        a = math.radians(-arc_deg + 2.0 * arc_deg * (k / 12.0))
        pts_arc.append((r_in * math.sin(a), z_center - r_in * math.cos(a)))
    for k in range(12, -1, -1):
        a = math.radians(-arc_deg + 2.0 * arc_deg * (k / 12.0))
        pts_arc.append((r_out * math.sin(a), z_center - r_out * math.cos(a)))
    saddle = (
        cq.Workplane("YZ")
        .polyline(pts_arc)
        .close()
        .extrude(length_mm)
        .translate((-0.5 * length_mm, 0.0, 0.0))
        .val()
    )
    b.add("EQUIP_CS_VESSEL", saddle)
    _ = web_h
    return b


def build_gy10117_connector_for_world(
    eq_code: str,
    pipe_code: str,
) -> PartBucket:
    """Build exact world-space CadQuery transition fitting (in local coordinates relative to parent equipment)
    so it mounts directly into `cadquery_parts/_masters/<master>/` OR as world offset part.
    Wait: returns PartBucket in **equipment-local coordinates** for clean master caching!
    """
    # Supported per-equipment GY10117 assemblies in equipment-local coords:
    # Each host has unique master (`dust_d10101`, `dust_d10102`, `dust_d10103`, `C10101`, `fan_c10102`, `fan_c10104`, `fan_c10105`).
    b = PartBucket()
    if eq_code == "D10101":
        # origin = (40470, 32182, 0), +Y wall y=5940, -Y wall y=-5940
        if pipe_code == "TG-10115":
            # +Y port centered at (-550, 6125, 6600) □1500x750 -> NWD TG-10115 ring (-1055, 7358, 6600) Ø1020
            build_rect_to_round_transition(
                (-550.0, 6125.0, 6600.0), (0.0, 1.0, 0.0), 1500.0, 750.0,
                (-1055.0, 7358.0, 6600.0), (0.0, 1.0, 0.0), 1020.0,
                body_mat="EQUIP_CS_VESSEL", bucket=b,
            )
        elif pipe_code == "TG-10116":
            # -Y port centered at (-550, -6125, 6190) □1500x750 -> NWD TG-10116 ring (-1055, -6018, 6190) Ø1020?
            # Put -Y port flush inside casing at y=-5150 or transition from (-550, -5650, 6190) to (-1055, -5943, 6190)
            build_rect_to_round_transition(
                (-550.0, -5640.0, 6190.0), (0.0, -1.0, 0.0), 1500.0, 750.0,
                (-1055.0, -6018.0, 6190.0), (0.0, -1.0, 0.0), 1020.0,
                body_mat="EQUIP_CS_VESSEL", bucket=b,
            )
    elif eq_code == "D10102":
        # origin = (48495, 51008, 107000), -Y wall y=-3580, +Y wall y=+3580
        if pipe_code == "TG-10120":
            # NWD TG-10120 tip: world [47670, 47000, 110998] -> local (-825, -4008, 3998)
            build_rect_to_round_transition(
                (-650.0, -3765.0, 3998.0), (0.0, -1.0, 0.0), 1500.0, 750.0,
                (-825.0, -4008.0, 3998.0), (0.0, -1.0, 0.0), 820.0,
                body_mat="EQUIP_SS304", bucket=b,
            )
        elif pipe_code == "TG-10121":
            # NWD TG-10121 tip: world [47670, 55191, 110998] -> local (-825, 4183, 3998)
            build_rect_to_round_transition(
                (-650.0, 3765.0, 3998.0), (0.0, 1.0, 0.0), 1500.0, 750.0,
                (-825.0, 4183.0, 3998.0), (0.0, 1.0, 0.0), 820.0,
                body_mat="EQUIP_SS304", bucket=b,
            )
    elif eq_code == "D10103":
        # origin = (60385, 21512, 0), +Y wall y=+6820, -Y wall y=-6820
        if pipe_code == "TG-10132":
            # Twin inlets □2000x610 + □2000x750 at +Y end -> NWD TG-10132 @ local (2545, 7394, 5991) Ø1220
            return build_dual_rect_to_round_transition(
                (540.0, 7005.0, 5550.0), (1500.0, 610.0),
                (540.0, 7005.0, 6450.0), (1500.0, 750.0),
                (0.0, 1.0, 0.0),
                (2545.0, 7394.0, 5991.0), (0.0, 1.0, 0.0),
                1220.0, body_mat="EQUIP_CS_VESSEL",
            )
        elif pipe_code == "TG-10133":
            # -Y port -> NWD TG-10133 @ local (1280, -7498, 6054) -> world (61665, 14014, 6054) Ø1220
            build_rect_to_round_transition(
                (540.0, -7005.0, 6054.0), (0.0, -1.0, 0.0), 2000.0, 610.0,
                (1280.0, -7498.0, 6054.0), (0.0, -1.0, 0.0), 1220.0,
                body_mat="EQUIP_CS_VESSEL", bucket=b,
            )
    elif eq_code == "C10101":
        # C10101 uses World Coordinates directly! (origin=(0,0,0) in structural.json)
        if pipe_code == "TG-10116":
            return build_pipe_reducer_spool(
                (44700.0, 26546.5, 1510.0), (44700.0, 26396.5, 1510.0), 790.0, 820.0, "EQUIP_CS_VESSEL"
            )
        elif pipe_code == "WG-10101":
            # C10101 B向 discharge (45584, 27145, 2331) 609x403 -> NWD WG-10101 @ (45584, 26500, 2513) Ø1020
            build_rect_to_round_transition(
                (45584.0, 27145.0, 2345.0), (0.0, 0.0, 1.0), 609.0, 403.0,
                (45584.0, 26500.0, 2513.0), (0.0, 0.0, 1.0), 1020.0,
                body_mat="EQUIP_CS_VESSEL", bucket=b,
            )
    elif eq_code == "C10102":
        # local coords before yaw=-90 -> world X=ox+y, Y=oy-x
        if pipe_code == "TG-10121":
            # local inlet (0, 0, 1330) Ø590 -> world (49182, 56200, 117380) => local (0, -154.5, 1380) Ø820
            return build_pipe_reducer_spool(
                (0.0, 0.0, 1330.0), (0.0, -154.5, 1380.0), 590.0, 820.0, "EQUIP_SS304"
            )
        elif pipe_code == "WG-10102":
            # local B向 (753, 481.5, 2283) 515x336 -> NWD WG-10102 world (49818, 55447, 118423) => local (753, 481.5, 2423) Ø820
            build_rect_to_round_transition(
                (753.0, 481.5, 2295.0), (0.0, 0.0, 1.0), 515.0, 336.0,
                (753.0, 481.5, 2440.0), (0.0, 0.0, 1.0), 820.0,
                body_mat="EQUIP_SS304", bucket=b,
            )
    elif eq_code == "C10104":
        # origin = (67100, 16907, 0), yaw=0
        if pipe_code == "TG-10133":
            # local inlet (0, 0, 1740) Ø1016 -> NWD TG-10133 world (67000, 16635, 1740) => local (-100, -272, 1740) Ø1020
            return build_pipe_reducer_spool(
                (0.0, 0.0, 1740.0), (-100.0, -272.0, 1740.0), 1016.0, 1020.0, "EQUIP_CS_VESSEL", n_bolts=20
            )
        elif pipe_code == "WG-10104":
            # local B向 (874, 573, 2547) 856x640 -> NWD WG-10104 world (67874, 16980, 2547) => local (774, 73, 2547) Ø1020
            build_rect_to_round_transition(
                (874.0, 573.0, 2480.0), (0.0, 0.0, 1.0), 856.0, 640.0,
                (774.0, 73.0, 2547.0), (0.0, 0.0, 1.0), 1020.0,
                body_mat="EQUIP_CS_VESSEL", bucket=b,
            )
    elif eq_code == "C10105":
        # origin = (76680, 30396.5, 18300), yaw=0 -> NWD CCA-10102 world (77100, 30725, 19820) => local (420, 328.5, 1520)
        if pipe_code == "CCA-10102":
            # local B向 (420, 340, 1260) 280x210 -> local (420, 328.5, 1520) Ø273
            build_rect_to_round_transition(
                (420.0, 340.0, 1270.0), (0.0, 0.0, 1.0), 280.0, 210.0,
                (420.0, 328.5, 1520.0), (0.0, 0.0, 1.0), 273.0,
                body_mat="EQUIP_CS_VESSEL", bucket=b,
            )
    return b


def _merge_bucket(dst: PartBucket, src: PartBucket) -> None:
    for mat, sols in src.buckets.items():
        for s in sols:
            dst.add(mat, s)


def build_baghouse_d10101_with_connectors(*args, **kwargs) -> PartBucket:
    from bim_ai_studio.cadquery_models.hoppers_and_dust import build_bag_dust_collector

    b = build_bag_dust_collector(*args, **kwargs)
    for pipe_c in ("TG-10115", "TG-10116"):
        _merge_bucket(b, build_gy10117_connector_for_world("D10101", pipe_c))
    return b


def build_baghouse_d10102_with_connectors(*args, **kwargs) -> PartBucket:
    from bim_ai_studio.cadquery_models.hoppers_and_dust import build_bag_dust_collector

    b = build_bag_dust_collector(*args, **kwargs)
    for pipe_c in ("TG-10120", "TG-10121"):
        _merge_bucket(b, build_gy10117_connector_for_world("D10102", pipe_c))
    return b


def build_baghouse_d10103_with_connectors(*args, **kwargs) -> PartBucket:
    from bim_ai_studio.cadquery_models.hoppers_and_dust import build_bag_dust_collector

    b = build_bag_dust_collector(*args, **kwargs)
    for pipe_c in ("TG-10132", "TG-10133"):
        _merge_bucket(b, build_gy10117_connector_for_world("D10103", pipe_c))
    return b


def build_fan_with_connectors(code: str) -> PartBucket:
    from bim_ai_studio.cadquery_models.centrifugal_fan import (
        C10102_LOCAL_SPEC,
        C10104_LOCAL_SPEC,
        C10105_LOCAL_SPEC,
        build_centrifugal_fan_bucket,
    )

    spec_map = {
        "C10102": (C10102_LOCAL_SPEC, ("TG-10121", "WG-10102")),
        "C10104": (C10104_LOCAL_SPEC, ("TG-10133", "WG-10104")),
        "C10105": (C10105_LOCAL_SPEC, ("CCA-10102",)),
    }
    spec, pipes = spec_map[code]
    b = build_centrifugal_fan_bucket(spec)
    for pipe_c in pipes:
        _merge_bucket(b, build_gy10117_connector_for_world(code, pipe_c))
    return b
