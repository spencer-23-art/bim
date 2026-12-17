from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from bim_ai_studio.ifc.exporter import export_structural_model_to_ifc4
from bim_ai_studio.ifc.verifier import verify_ifc_against_model
from bim_ai_studio.pipeline.master_assembler import (
    MASTER_ELEVATIONS_MM,
    build_unified_master_model,
)
from bim_ai_studio.validation.validator import validate_structural_model


@pytest.fixture(scope="module")
def master_bundle():
    return build_unified_master_model()


def _pt_in_poly(x: float, y: float, pts) -> bool:
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i].x_mm, pts[i].y_mm
        x2, y2 = pts[(i + 1) % n].x_mm, pts[(i + 1) % n].y_mm
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1):
            inside = not inside
    return inside


def _slab_solid_at(slab, x: float, y: float) -> bool:
    if not _pt_in_poly(x, y, slab.boundary_mm):
        return False
    for hole in slab.opening_loops_mm:
        if _pt_in_poly(x, y, hole):
            return False
    return True


def _sample_primitive_aabb_and_pts(p):
    """Return exact tight (min_xyz, max_xyz, inner_sample_pts) in world mm."""
    if p.shape == "box" and p.center_mm is not None:
        cx, cy, cz = p.center_mm.x_mm, p.center_mm.y_mm, p.center_mm.z_mm
        hx = 0.5 * (p.size_x_mm or 100.0)
        hy = 0.5 * (p.size_y_mm or 100.0)
        hz = 0.5 * (p.size_z_mm or 100.0)
        yaw = math.radians(p.yaw_deg or 0.0)
        pitch = math.radians(p.pitch_deg or 0.0)
        cyw, syw = math.cos(yaw), math.sin(yaw)
        cp, sp = math.cos(pitch), math.sin(pitch)
        u = (cyw * cp, syw * cp, -sp)
        v = (-syw, cyw, 0.0)
        w = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])

        def to_w(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
            return (
                cx + lx * u[0] + ly * v[0] + lz * w[0],
                cy + lx * u[1] + ly * v[1] + lz * w[1],
                cz + lx * u[2] + ly * v[2] + lz * w[2],
            )

        corners = [
            to_w(sx * hx, sy * hy, sz * hz)
            for sx in (-1.0, 1.0)
            for sy in (-1.0, 1.0)
            for sz in (-1.0, 1.0)
        ]
        inner = [
            to_w(sx * hx * 0.7, sy * hy * 0.7, sz * hz * 0.7)
            for sx in (-1.0, 0.0, 1.0)
            for sy in (-1.0, 0.0, 1.0)
            for sz in (-1.0, 0.0, 1.0)
        ]
        mn = tuple(min(c[d] for c in corners) for d in range(3))
        mx = tuple(max(c[d] for c in corners) for d in range(3))
        return mn, mx, inner

    if p.shape in ("cylinder", "frustum") and p.start_mm is not None and p.end_mm is not None:
        a = (p.start_mm.x_mm, p.start_mm.y_mm, p.start_mm.z_mm)
        b = (p.end_mm.x_mm, p.end_mm.y_mm, p.end_mm.z_mm)
        dv = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        axis_len = math.sqrt(sum(val * val for val in dv)) or 1.0
        u = tuple(val / axis_len for val in dv)
        r0 = p.radius_mm or 50.0
        r1 = p.radius_end_mm if (p.shape == "frustum" and p.radius_end_mm is not None) else r0
        ext = [math.sqrt(max(0.0, 1.0 - u[d] * u[d])) for d in range(3)]
        mn = tuple(min(a[d] - r0 * ext[d], b[d] - r1 * ext[d]) for d in range(3))
        mx = tuple(max(a[d] + r0 * ext[d], b[d] + r1 * ext[d]) for d in range(3))
        pts = [
            (
                a[0] + (b[0] - a[0]) * (k / 4.0),
                a[1] + (b[1] - a[1]) * (k / 4.0),
                a[2] + (b[2] - a[2]) * (k / 4.0),
            )
            for k in range(5)
        ]
        return mn, mx, pts

    if p.shape == "dome" and p.center_mm is not None:
        cx, cy, cz = p.center_mm.x_mm, p.center_mm.y_mm, p.center_mm.z_mm
        r = p.radius_mm or 100.0
        h = p.height_mm or 100.0
        z0, z1 = (cz, cz + h) if (p.axis_z or 1.0) >= 0 else (cz - h, cz)
        return (cx - r, cy - r, z0), (cx + r, cy + r, z1), [(cx, cy, 0.5 * (z0 + z1))]

    if p.shape == "rect_frustum" and p.start_mm is not None and p.end_mm is not None:
        p0, p1 = p.start_mm, p.end_mm
        bx, by = p.size_x_mm or 100.0, p.size_y_mm or 100.0
        tx = p.top_size_x_mm if p.top_size_x_mm is not None else bx
        ty = p.top_size_y_mm if p.top_size_y_mm is not None else by
        if p1.z_mm < p0.z_mm:
            p0, p1 = p1, p0
            bx, tx = tx, bx
            by, ty = ty, by
        yaw = math.radians(p.yaw_deg or 0.0)
        cyw, syw = math.cos(yaw), math.sin(yaw)

        def _rf_ring(cx_r: float, cy_r: float, cz_r: float, sx_r: float, sy_r: float, scale: float = 1.0):
            hx, hy = 0.5 * sx_r * scale, 0.5 * sy_r * scale
            return [
                (cx_r + lx * cyw - ly * syw, cy_r + lx * syw + ly * cyw, cz_r)
                for lx, ly in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))
            ]

        corners = _rf_ring(p0.x_mm, p0.y_mm, p0.z_mm, bx, by) + _rf_ring(p1.x_mm, p1.y_mm, p1.z_mm, tx, ty)
        mn = tuple(min(c[d] for c in corners) for d in range(3))
        mx = tuple(max(c[d] for c in corners) for d in range(3))
        pts = []
        for f in (0.2, 0.5, 0.8):
            cx_f = p0.x_mm + (p1.x_mm - p0.x_mm) * f
            cy_f = p0.y_mm + (p1.y_mm - p0.y_mm) * f
            cz_f = p0.z_mm + (p1.z_mm - p0.z_mm) * f
            sx_f = bx + (tx - bx) * f
            sy_f = by + (ty - by) * f
            pts.append((cx_f, cy_f, cz_f))
            pts.extend(_rf_ring(cx_f, cy_f, cz_f, sx_f, sy_f, scale=0.7))
        return mn, mx, pts

    if p.shape == "prism_extrusion" and p.base_points_mm and p.z_bottom_mm is not None and p.z_top_mm is not None:
        xs = [pt.x_mm for pt in p.base_points_mm]
        ys = [pt.y_mm for pt in p.base_points_mm]
        mn = (min(xs), min(ys), p.z_bottom_mm)
        mx = (max(xs), max(ys), p.z_top_mm)
        cx, cy = 0.5 * (mn[0] + mx[0]), 0.5 * (mn[1] + mx[1])
        pts = [(cx, cy, p.z_bottom_mm + (p.z_top_mm - p.z_bottom_mm) * f) for f in (0.2, 0.5, 0.8)]
        return mn, mx, pts

    if p.shape == "pipe_sweep" and p.path_points_mm:
        r = p.radius_mm or 30.0
        xs = [pt.x_mm for pt in p.path_points_mm]
        ys = [pt.y_mm for pt in p.path_points_mm]
        zs = [pt.z_mm for pt in p.path_points_mm]
        mn = (min(xs) - r, min(ys) - r, min(zs) - r)
        mx = (max(xs) + r, max(ys) + r, max(zs) + r)
        pts = [(pt.x_mm, pt.y_mm, pt.z_mm) for pt in p.path_points_mm]
        for i in range(len(p.path_points_mm) - 1):
            a, b = p.path_points_mm[i], p.path_points_mm[i + 1]
            pts.append((0.5 * (a.x_mm + b.x_mm), 0.5 * (a.y_mm + b.y_mm), 0.5 * (a.z_mm + b.z_mm)))
        return mn, mx, pts

    return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), []


def _aabb_overlap(a0, a1, b0, b1, tol: float = 50.0) -> bool:
    return (
        a1[0] > b0[0] + tol
        and b1[0] > a0[0] + tol
        and a1[1] > b0[1] + tol
        and b1[1] > a0[1] + tol
        and a1[2] > b0[2] + tol
        and b1[2] > a0[2] + tol
    )


def test_full_schedule_coverage_and_validation(master_bundle):
    model, stats = master_bundle
    report = validate_structural_model(model)
    assert report.is_valid, f"Validation errors: {report.errors}"
    assert len(model.equipments) >= 135
    assert report.confirmed_counts["equipments"] == len(model.equipments)
    assert stats["breakdown"]["process_equipments"] == len(model.equipments)

    codes = {e.code for e in model.equipments}
    # Check every single numbered base item from HY202609G-GY10104 (1..116)
    expected_prefixes = (
        [f"A101{i:02d}" for i in range(1, 8)] + ["A10108A", "A10108B", "A10109", "A10110", "A10111"]
        + ["C10101", "C10102"] + [f"C10103{c}" for c in "ABCDEFGH"] + ["C10104", "C10105"]
        + ["D10101", "D10102", "D10103", "E10101"]
        + [f"L101{i:02d}" for i in range(1, 29)] + ["L10129A", "L10129B"]
        + [f"M101{i:02d}" for i in range(1, 18)] + ["M10118A", "M10118B", "M10119", "M10120", "M10121"]
        + ["P10101A", "P10101B", "P10102A", "P10102B", "P10103A", "P10103B"]
        + ["R10101", "R10102", "R10103", "T10101A", "T10101B", "T10102"]
        + [f"V101{i:02d}" for i in range(1, 15)] + ["V10115A", "V10115B", "V10115C", "V10116", "V10117", "V10118", "V10119"]
        + [f"W101{i:02d}" for i in range(1, 13)] + ["W10113A", "W10113B", "W10114", "W10115", "W10116"]
        + ["W10117A", "W10117B", "W10117C", "W10118A", "W10118B", "TANK_ROOF_WATER"]
    )
    missing = [tag for tag in expected_prefixes if tag not in codes]
    assert not missing, f"Missing schedule equipment codes: {missing}"


def test_zero_structural_clash_across_plant(master_bundle):
    model, _ = master_bundle
    elev = dict(MASTER_ELEVATIONS_MM)

    # 1. Verify conical tray clearances beneath A10110 blades
    a10 = next(e for e in model.equipments if e.code == "A10110")
    for p in a10.primitives:
        if p.part_role == "arm_upper":
            z_bot = p.center_mm.z_mm - 0.5 * p.size_z_mm
            assert z_bot > 7000.0 + 50.0, f"A10110 upper blade too low: {z_bot}"
        elif p.part_role == "arm_lower":
            z_bot = p.center_mm.z_mm - 0.5 * p.size_z_mm
            assert z_bot > 5100.0 + 50.0, f"A10110 lower blade too low: {z_bot}"

    # 2. Check L10120 clears every column (Z=[0, 6000]) by >= 50mm
    l20 = next(e for e in model.equipments if e.code == "L10120")
    belt_prim = l20.primitives[0]
    cx, cy = belt_prim.center_mm.x_mm, belt_prim.center_mm.y_mm
    yaw = math.radians(belt_prim.yaw_deg)
    half_len = 0.5 * belt_prim.size_x_mm
    x0, y0 = cx - half_len * math.cos(yaw), cy - half_len * math.sin(yaw)
    x1, y1 = cx + half_len * math.cos(yaw), cy + half_len * math.sin(yaw)
    dx, dy = x1 - x0, y1 - y0
    for col in model.columns:
        bz = elev[col.base_level] + col.base_offset_mm
        tz = elev[col.top_level] + col.top_offset_mm
        if bz > 6000.0 or tz < 400.0:
            continue
        t = max(0.0, min(1.0, ((col.center_mm.x_mm - x0) * dx + (col.center_mm.y_mm - y0) * dy) / (dx * dx + dy * dy)))
        d = math.hypot(col.center_mm.x_mm - (x0 + t * dx), col.center_mm.y_mm - (y0 + t * dy))
        b_len = math.hypot(dx, dy)
        nx, ny = -dy / b_len, dx / b_len
        c_rot = math.radians(col.rotation_deg or 0.0)
        ux, uy = math.cos(c_rot), math.sin(c_rot)
        vx, vy = -uy, ux
        hw = 0.5 * (col.section.width_mm or 400.0)
        hd = 0.5 * (col.section.depth_mm or 400.0)
        col_half_proj = abs(nx * ux + ny * uy) * hw + abs(nx * vx + ny * vy) * hd
        if d < 1200.0:
            assert d >= 500.0 + col_half_proj, f"L10120 belt overlaps column {col.code} at d={d:.1f}mm (need {500.0 + col_half_proj:.1f}mm)"

    # 3. Check 0 strict through-penetrations against solid slabs (using exact analytical AABBs)
    slab_penetrations = []
    for eq in model.equipments:
        for p in eq.primitives:
            if p.part_role in ("support", "collar", "priller_head", "hopper", "arm_upper", "arm_lower", "rail"):
                continue
            mn, mx, pts = _sample_primitive_aabb_and_pts(p)
            for s in model.slabs:
                if s.conical_slope_drop_mm or s.slope_ratio:
                    continue
                sz_top = elev[s.reference_level] + s.z_offset_mm
                sz_bot = sz_top - s.thickness_mm
                if mn[2] < sz_bot - 60.0 and mx[2] > sz_top + 60.0:
                    hits = sum(1 for px, py, _ in pts if _slab_solid_at(s, px, py))
                    cx_p, cy_p = 0.5 * (mn[0] + mx[0]), 0.5 * (mn[1] + mx[1])
                    if _slab_solid_at(s, cx_p, cy_p) and hits > 0:
                        slab_penetrations.append(f"{eq.code}({p.part_role}) vs {s.code}@z={sz_top:.0f}")
    assert not slab_penetrations, f"Equipment penetrates solid slab without opening: {slab_penetrations}"

    # 4. Check 0 column clashes across all equipment bodies/conveyors/motors
    col_clashes = []
    for eq in model.equipments:
        for p in eq.primitives:
            if p.part_role in ("rail", "arm_upper", "arm_lower"):
                continue
            mn, mx, _ = _sample_primitive_aabb_and_pts(p)
            for col in model.columns:
                bz = elev[col.base_level] + col.base_offset_mm
                tz = elev[col.top_level] + col.top_offset_mm
                if mx[2] <= bz + 50.0 or mn[2] >= tz - 50.0:
                    continue
                c_rot = math.radians(col.rotation_deg or 0.0)
                hw0 = 0.5 * (col.section.width_mm or 400.0)
                hd0 = 0.5 * (col.section.depth_mm or 400.0)
                chx = abs(math.cos(c_rot)) * hw0 + abs(math.sin(c_rot)) * hd0
                chy = abs(math.sin(c_rot)) * hw0 + abs(math.cos(c_rot)) * hd0
                ccx, ccy = col.center_mm.x_mm, col.center_mm.y_mm
                if not _aabb_overlap(mn, mx, (ccx - chx, ccy - chy, bz), (ccx + chx, ccy + chy, tz), tol=50.0):
                    continue
                if p.shape == "box" and abs(p.yaw_deg or 0.0) > 1.0:
                    pyaw = math.radians(p.yaw_deg)
                    dx_c, dy_c = ccx - p.center_mm.x_mm, ccy - p.center_mm.y_mm
                    lx = dx_c * math.cos(pyaw) + dy_c * math.sin(pyaw)
                    ly = -dx_c * math.sin(pyaw) + dy_c * math.cos(pyaw)
                    ux_p, uy_p = math.cos(pyaw - c_rot), math.sin(pyaw - c_rot)
                    vx_p, vy_p = -uy_p, ux_p
                    proj_x = abs(ux_p) * hw0 + abs(vx_p) * hd0
                    proj_y = abs(uy_p) * hw0 + abs(vy_p) * hd0
                    if abs(lx) >= 0.5 * p.size_x_mm + proj_x - 50.0 or abs(ly) >= 0.5 * p.size_y_mm + proj_y - 50.0:
                        continue
                col_clashes.append(f"{eq.code}({p.part_role}) vs {col.code}")
    assert not col_clashes, f"Equipment clashes with structural columns: {col_clashes}"

    # 5. Check 0 solid straight-wall clashes (accounting for WallOpenings)
    wall_clashes = []
    for eq in model.equipments:
        for p in eq.primitives:
            if p.part_role in ("support", "collar", "rail", "arm_upper", "arm_lower"):
                continue
            mn, mx, _ = _sample_primitive_aabb_and_pts(p)
            for w in model.walls:
                if w.arc_mid_mm is not None:
                    continue
                wbz = elev[w.base_level] + w.base_offset_mm
                wtz = elev[w.top_level] + w.top_offset_mm if w.top_level else wbz + 3000.0
                if mx[2] <= wbz + 60.0 or mn[2] >= wtz - 60.0:
                    continue
                sx, sy = w.start_mm.x_mm, w.start_mm.y_mm
                ex, ey = w.end_mm.x_mm, w.end_mm.y_mm
                wlen = math.hypot(ex - sx, ey - sy)
                if wlen < 10.0:
                    continue
                ux, uy = (ex - sx) / wlen, (ey - sy) / wlen
                nx, ny = -uy, ux
                ht = 0.5 * w.thickness_mm
                if not _aabb_overlap(mn, mx, (min(sx, ex) - ht, min(sy, ey) - ht, wbz), (max(sx, ex) + ht, max(sy, ey) + ht, wtz), tol=60.0):
                    continue
                pcx, pcy, pcz = 0.5 * (mn[0] + mx[0]), 0.5 * (mn[1] + mx[1]), 0.5 * (mn[2] + mx[2])
                if p.shape == "box" and abs(p.yaw_deg or 0.0) > 1.0:
                    pyaw = math.radians(p.yaw_deg)
                    hl = 0.5 * p.size_x_mm
                    p0x, p0y = p.center_mm.x_mm - hl * math.cos(pyaw), p.center_mm.y_mm - hl * math.sin(pyaw)
                    p1x, p1y = p.center_mm.x_mm + hl * math.cos(pyaw), p.center_mm.y_mm + hl * math.sin(pyaw)
                    d0 = (p0x - sx) * nx + (p0y - sy) * ny
                    d1 = (p1x - sx) * nx + (p1y - sy) * ny
                    if d0 * d1 > 0 and min(abs(d0), abs(d1)) > ht + 0.5 * p.size_y_mm - 60.0:
                        continue
                    t_c = abs(d0) / (abs(d0) + abs(d1) + 1e-9) if d0 * d1 <= 0 else (0.0 if abs(d0) < abs(d1) else 1.0)
                    ix, iy = p0x + t_c * (p1x - p0x), p0y + t_c * (p1y - p0y)
                    ppitch = math.radians(p.pitch_deg or 0.0)
                    iz = p.center_mm.z_mm + (2.0 * t_c - 1.0) * 0.5 * p.size_x_mm * (-math.sin(ppitch))
                    hz_eff = 0.5 * p.size_z_mm * math.cos(ppitch)
                    if iz + hz_eff <= wbz + 60.0 or iz - hz_eff >= wtz - 60.0:
                        continue
                    along = (ix - sx) * ux + (iy - sy) * uy
                    perp = abs((ix - sx) * nx + (iy - sy) * ny)
                    if along < -60.0 or along > wlen + 60.0 or perp > ht + 0.5 * p.size_y_mm - 60.0:
                        continue
                else:
                    along = (pcx - sx) * ux + (pcy - sy) * uy
                    perp = abs((pcx - sx) * nx + (pcy - sy) * ny)
                    pa_half = 0.5 * (mx[0] - mn[0]) * abs(ux) + 0.5 * (mx[1] - mn[1]) * abs(uy)
                    px_half = 0.5 * (mx[0] - mn[0]) * abs(nx) + 0.5 * (mx[1] - mn[1]) * abs(ny)
                    if along + pa_half < 60.0 or along - pa_half > wlen - 60.0 or perp > ht + px_half - 60.0:
                        continue
                    iz = pcz
                in_op = any(
                    (op.offset_from_start_mm - 60.0 <= along <= op.offset_from_start_mm + op.width_mm + 60.0)
                    and (wbz + op.sill_height_mm - 60.0 <= iz <= wbz + op.sill_height_mm + op.height_mm + 60.0)
                    for op in (w.openings or [])
                )
                if not in_op:
                    wall_clashes.append(f"{eq.code}({p.part_role}) vs {w.code}@along={along:.0f},z={iz:.0f}")
    assert not wall_clashes, f"Equipment clashes with solid straight wall: {wall_clashes}"

    # 6. Verify L10121 sits cleanly inside LJ_SLAB holes and rotary drums stay within their bay/elevation bounds
    l21 = next(e for e in model.equipments if e.code == "L10121")
    assert abs(l21.anchor_mm.x_mm - 75300.0) < 1.0 and abs(l21.anchor_mm.y_mm - 7100.0) < 1.0
    for sc in ("LJ_SLAB_7.0", "LJ_SLAB_12.5", "LJ_MEZZ_20300"):
        slb = next(s for s in model.slabs if s.code == sc)
        assert not _slab_solid_at(slb, l21.anchor_mm.x_mm, l21.anchor_mm.y_mm), f"L10121 blocked by {sc}"

    drum_bounds = {
        "M10116": (7500.0, 35600.0, 0.0, 5200.0),
        "M10117": (8250.0, 17000.0, 12500.0, 16000.0),
        "M10118A": (12750.0, 23500.0, 7000.0, 10500.0),
        "M10118B": (12750.0, 23500.0, 7000.0, 10500.0),
        "M10120": (30950.0, 43050.0, 0.0, 5600.0),
    }
    for dcode, (ymin, ymax, zmin, zmax) in drum_bounds.items():
        deq = next(e for e in model.equipments if e.code == dcode)
        for p in deq.primitives:
            if p.part_role in ("tiein_pipe", "chute", "flex_sleeve", "valve", "collar"):
                continue
            mn, mx, _ = _sample_primitive_aabb_and_pts(p)
            assert mn[1] >= ymin - 50.0 and mx[1] <= ymax + 50.0, f"{dcode}({p.part_role}) Y={mn[1]:.0f}..{mx[1]:.0f} out of [{ymin},{ymax}]"
            assert mn[2] >= zmin - 50.0 and mx[2] <= zmax + 50.0, f"{dcode}({p.part_role}) Z={mn[2]:.0f}..{mx[2]:.0f} out of [{zmin},{zmax}]"


def test_nwd_piping_nozzles_and_ifc4_export(master_bundle, tmp_path):
    model, _ = master_bundle
    with_nozzles = [e for e in model.equipments if len(e.nozzles) > 0]
    assert len(with_nozzles) >= 35

    contacts_path = Path(r"c:\Users\Administrator\Desktop\云天化bim\bim-ai-studio\src\bim_ai_studio\pipeline\data\nwd_eq_pipe_contacts.json")
    contacts = json.loads(contacts_path.read_text(encoding="utf-8"))
    all_nwd_pipes = {c["pipe"]: c["contact_xyz"] for clist in contacts.values() for c in clist}
    for eq in with_nozzles:
        for noz in eq.nozzles:
            if noz.connected_pipe in all_nwd_pipes:
                assert noz.dn_mm >= 25.0 and len(noz.direction) == 3

    ifc_out = tmp_path / "test_process_master.ifc"
    res = export_structural_model_to_ifc4(model, ifc_out)
    assert res["status"] == "success" and res["counts"]["equipments"] == len(model.equipments)
    vrep = verify_ifc_against_model(ifc_out, model)
    assert vrep.passed, f"IFC4 verify failed: {vrep.issues}"
    assert vrep.actual_counts["equipments"] == len(model.equipments)


def test_zero_floating_nozzles_and_lod450_detail(master_bundle):
    model, _ = master_bundle
    with_nozzles = [e for e in model.equipments if len(e.nozzles) > 0]
    total_noz = sum(len(e.nozzles) for e in model.equipments)
    total_prims = sum(len(e.primitives) for e in model.equipments)
    sweep_cnt = sum(1 for e in model.equipments for p in e.primitives if p.shape == "pipe_sweep")

    # After removing 3 bogus auto-matched equipments & upgrading 13 GY10117 fan/baghouse ducts to CadQuery BREP parts
    assert len(with_nozzles) >= 65
    assert total_noz >= 165
    assert total_prims >= 6000
    assert sweep_cnt >= 95

    # Verify ZERO floating nozzles across the entire plant:
    # Each nozzle root must lie within 40mm of its equipment shell primitives OR the start of a tiein_pipe!
    floating = []
    for eq in with_nozzles:
        shell_boxes = []
        tiein_pts = []
        for p in eq.primitives:
            if p.part_role == "tiein_pipe" and p.path_points_mm:
                tiein_pts.extend((pt.x_mm, pt.y_mm, pt.z_mm) for pt in p.path_points_mm)
            elif p.part_role not in ("rail", "ladder", "support", "guard", "bolt", "tiein_pipe", "instrument", "valve", "manhole", "flex_sleeve"):
                mn, mx, _ = _sample_primitive_aabb_and_pts(p)
                if mn != mx:
                    shell_boxes.append((mn, mx))
        for noz in eq.nozzles:
            dx, dy, dz = noz.direction
            norm = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
            rx = noz.position_mm.x_mm - dx / norm * noz.length_mm
            ry = noz.position_mm.y_mm - dy / norm * noz.length_mm
            rz = noz.position_mm.z_mm - dz / norm * noz.length_mm
            best_d = 1e9
            for mn, mx in shell_boxes:
                ox = max(0.0, mn[0] - rx, rx - mx[0])
                oy = max(0.0, mn[1] - ry, ry - mx[1])
                oz = max(0.0, mn[2] - rz, rz - mx[2])
                best_d = min(best_d, math.sqrt(ox * ox + oy * oy + oz * oz))
            for tx, ty, tz in tiein_pts:
                best_d = min(best_d, math.dist((rx, ry, rz), (tx, ty, tz)))
            if best_d > 40.0:
                floating.append((eq.code, noz.tag, noz.connected_pipe, round(best_d, 1)))
    assert not floating, f"Floating nozzles detected: {floating}"
