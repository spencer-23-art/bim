"""Shared CadQuery primitives, motors, structural steel & civil concrete foundations.

All functions generate clean, valid OpenCASCADE Solids/Compounds in millimeters (mm)
and group geometry strictly by Revit `MaterialHelper.cs` tags so every exported `.step`
file imports as a single coherent material bucket with zero degenerate solids.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import cadquery as cq
import numpy as np
import trimesh


MATERIAL_RGB: dict[str, tuple[int, int, int]] = {
    "C30": (200, 204, 208),
    "EQUIP_FRAME": (71, 85, 105),
    "EQUIP_SS304": (184, 201, 212),
    "EQUIP_CS_VESSEL": (59, 130, 166),
    "EQUIP_FRP": (42, 157, 143),
    "EQUIP_FLANGE": (100, 116, 139),
    "EQUIP_MOTOR": (29, 78, 216),
    "EQUIP_CONVEYOR": (13, 148, 136),
    "EQUIP_CRUSHER": (217, 119, 6),
    "EQUIP_HOIST": (234, 88, 12),
    "EQUIP_SAFETY": (235, 185, 35),
    "EQUIP_BOLT": (48, 56, 68),
    "EQUIP_RUBBER": (38, 42, 48),
    "EQUIP_VALVE": (198, 40, 40),
    "EQUIP_COPPER": (186, 134, 62),
    "EQUIP_CABINET": (206, 214, 220),
    "EQUIP_INSULATION": (216, 224, 232),
    "RAILING_STEEL": (235, 185, 35),
    "PURLIN_GALV": (214, 220, 226),
    "STEEL_PLATE": (76, 86, 98),
    "STEEL_GRATING": (148, 158, 168),
    "STEEL_CONN": (46, 56, 68),
    "WINDOW_WOOD": (138, 86, 48),
    "WINDOW_GLASS": (142, 192, 218),
    "TOWER_WHITE": (248, 250, 252),
    "TOWER_RED": (158, 22, 28),
    "TOWER_LOGO_BLUE": (16, 38, 108),
    "TOWER_LOGO_GOLD": (204, 146, 20),
}


def box_at(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, yaw_deg: float = 0.0) -> cq.Solid:
    s = cq.Solid.makeBox(max(2.0, sx), max(2.0, sy), max(2.0, sz))
    s = s.translate(cq.Vector(-0.5 * sx, -0.5 * sy, -0.5 * sz))
    if abs(yaw_deg) > 1e-6:
        s = s.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), yaw_deg)
    return s.translate(cq.Vector(cx, cy, cz))


def box_z(cx: float, cy: float, z0: float, z1: float, sx: float, sy: float, yaw_deg: float = 0.0) -> cq.Solid:
    h = max(4.0, abs(z1 - z0))
    zb = min(z0, z1)
    return box_at(cx, cy, zb + 0.5 * h, sx, sy, h, yaw_deg=yaw_deg)


def cyl_pts(p0: tuple[float, float, float], p1: tuple[float, float, float], r: float) -> cq.Solid:
    v0, v1 = cq.Vector(*p0), cq.Vector(*p1)
    d = v1 - v0
    h = max(2.0, d.Length)
    dir_v = d.normalized() if d.Length > 1e-6 else cq.Vector(0, 0, 1)
    return cq.Solid.makeCylinder(max(2.0, r), h, v0, dir_v)


def cone_pts(p0: tuple[float, float, float], p1: tuple[float, float, float], r0: float, r1: float) -> cq.Solid:
    v0, v1 = cq.Vector(*p0), cq.Vector(*p1)
    d = v1 - v0
    h = max(2.0, d.Length)
    dir_v = d.normalized() if d.Length > 1e-6 else cq.Vector(0, 0, 1)
    return cq.Solid.makeCone(max(1.0, r0), max(1.0, r1), h, v0, dir_v)


def ring_pts(p0: tuple[float, float, float], p1: tuple[float, float, float], r_out: float, r_in: float) -> cq.Solid:
    outer = cyl_pts(p0, p1, r_out)
    v0, v1 = cq.Vector(*p0), cq.Vector(*p1)
    d = v1 - v0
    ax = d.normalized() if d.Length > 1e-6 else cq.Vector(0, 0, 1)
    inner = cq.Solid.makeCylinder(max(2.0, r_in), d.Length + 4.0, v0 - ax * 2.0, ax)
    try:
        res = outer.cut(inner)
        if res.isValid() and res.Volume() > 1.0:
            return res
    except Exception:
        pass
    return outer


def rect_frustum(
    cx0: float, cy0: float, z0: float, sx0: float, sy0: float,
    cx1: float, cy1: float, z1: float, sx1: float, sy1: float,
    yaw_deg: float = 0.0,
) -> cq.Solid:
    """True OpenCASCADE BREP pyramid/frustum between two Z planes."""
    if z1 < z0:
        cx0, cy0, z0, sx0, sy0, cx1, cy1, z1, sx1, sy1 = cx1, cy1, z1, sx1, sy1, cx0, cy0, z0, sx0, sy0
    dz = max(10.0, z1 - z0)
    wp = (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .center(cx0, cy0)
        .rect(max(10.0, sx0), max(10.0, sy0))
        .workplane(offset=dz)
        .center(cx1 - cx0, cy1 - cy0)
        .rect(max(10.0, sx1), max(10.0, sy1))
        .loft(ruled=True)
    )
    s = wp.val()
    if abs(yaw_deg) > 1e-6:
        mx, my = 0.5 * (cx0 + cx1), 0.5 * (cy0 + cy1)
        s = s.rotate(cq.Vector(mx, my, 0), cq.Vector(mx, my, 1), yaw_deg)
    return s


def dished_head(cx: float, cy: float, z_seam: float, r: float, h: float, up: bool = True) -> cq.Solid:
    """True revolved elliptical torispherical vessel head."""
    sign = 1.0 if up else -1.0
    n = 10
    pts = [(0.0, 0.0)] + [
        (max(0.0, r * math.cos(i / n * 0.5 * math.pi)), sign * h * math.sin(i / n * 0.5 * math.pi))
        for i in range(n + 1)
    ]
    pts[-1] = (0.0, sign * h)
    # Use normal=-Y so local Y axis is world +Z and revolve 360 around world Z.
    plane = cq.Plane(origin=cq.Vector(cx, cy, z_seam), xDir=cq.Vector(1, 0, 0), normal=cq.Vector(0, -1, 0))
    return (
        cq.Workplane(plane)
        .polyline(pts)
        .close()
        .revolve(360.0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
        .val()
    )


def hex_bolt(cx: float, cy: float, z: float, r: float = 8.0, h: float = 16.0, axis: tuple[float, float, float] = (0, 0, 1)) -> cq.Solid:
    """Compact 1-solid flanged hex bolt head to keep Revit solid count lightweight."""
    ax = cq.Vector(*axis).normalized()
    ref = cq.Vector(0, 0, 1) if abs(ax.z) < 0.9 else cq.Vector(1, 0, 0)
    u = ax.cross(ref).normalized()
    v = ax.cross(u).normalized()
    plane = cq.Plane(cq.Vector(cx, cy, z), u, v)
    return cq.Workplane(plane).polygon(6, r * 3.4).extrude(h).val()


class PartBucket:
    """Collects valid CadQuery Solids/Compounds grouped by Revit material tag."""

    def __init__(self) -> None:
        self.buckets: dict[str, list[cq.Solid]] = {}

    def add(self, mat_tag: str, *shapes: cq.Shape | None) -> None:
        lst = self.buckets.setdefault(mat_tag, [])
        for shp in shapes:
            if shp is None:
                continue
            for s in shp.Solids():
                try:
                    if s.Volume() > 1e-3:
                        lst.append(s)
                except Exception:
                    pass

    def add_motor(self, p0: tuple[float, float, float], p1: tuple[float, float, float], od: float = 340.0, fin_count: int = 16) -> None:
        """Industrial finned TEFC cast-iron motor w/ fan cowl, terminal box & mounting feet."""
        v0, v1 = cq.Vector(*p0), cq.Vector(*p1)
        d = v1 - v0
        L = max(120.0, d.Length)
        ax = d.normalized() if d.Length > 1e-6 else cq.Vector(1, 0, 0)
        r = 0.5 * od
        up_ref = cq.Vector(0, 0, 1) if abs(ax.z) < 0.88 else cq.Vector(1, 0, 0)
        side = ax.cross(up_ref).normalized()
        up = side.cross(ax).normalized()

        # Stator core + rear beveled fan cowl + front drive shield + terminal box
        b0 = v0 + ax * (0.14 * L)
        b1 = v0 + ax * (0.76 * L)
        cowl0 = b1
        cowl1 = v0 + ax * (0.96 * L)
        self.add("EQUIP_MOTOR", cyl_pts((b0.x, b0.y, b0.z), (b1.x, b1.y, b1.z), r * 0.88))
        self.add("EQUIP_MOTOR", cone_pts((v0.x, v0.y, v0.z), (b0.x, b0.y, b0.z), r * 0.65, r * 0.88))
        self.add("EQUIP_MOTOR", cyl_pts((cowl0.x, cowl0.y, cowl0.z), (cowl1.x, cowl1.y, cowl1.z), r * 1.02))
        self.add("EQUIP_MOTOR", cone_pts((cowl1.x, cowl1.y, cowl1.z), (v1.x, v1.y, v1.z), r * 1.02, r * 0.68))

        # Radial axial cooling fins along stator barrel
        fin_len = (b1 - b0).Length * 0.88
        fin_mid = b0 + ax * ((b1 - b0).Length * 0.5)
        for i in range(fin_count):
            ang = i * (2.0 * math.pi / fin_count)
            rad_dir = side * math.cos(ang) + up * math.sin(ang)
            tang = -side * math.sin(ang) + up * math.cos(ang)
            ctr = fin_mid + rad_dir * (r * 0.94)
            pl = cq.Plane(ctr, ax, rad_dir)
            fin = cq.Workplane(pl).rect(fin_len, r * 0.22).extrude(max(4.0, r * 0.045)).translate(-tang * (r * 0.02)).val()
            self.add("EQUIP_MOTOR", fin)

        # Top terminal junction box + cable gland
        jb_ctr = fin_mid + up * (r * 1.08)
        pl_jb = cq.Plane(jb_ctr - up * (r * 0.2), ax, side)
        self.add("EQUIP_MOTOR", cq.Workplane(pl_jb).rect(L * 0.26, r * 0.72).extrude(r * 0.55).val())
        self.add("EQUIP_BOLT", cyl_pts((jb_ctr.x, jb_ctr.y, jb_ctr.z), (jb_ctr.x + side.x * r * 0.52, jb_ctr.y + side.y * r * 0.52, jb_ctr.z + side.z * r * 0.52), r * 0.08))

        # Mounting feet pads (when horizontal)
        if abs(ax.z) < 0.5:
            for sgn in (-1.0, 1.0):
                ft_ctr = fin_mid + side * (sgn * r * 0.78) - up * (r * 0.92)
                pl_f = cq.Plane(ft_ctr, ax, side)
                self.add("EQUIP_MOTOR", cq.Workplane(pl_f).rect(L * 0.56, r * 0.42).extrude(r * 0.22).val())

    def add_gearbox(self, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, yaw_deg: float = 0.0) -> None:
        self.add("EQUIP_FRAME", box_at(cx, cy, cz, sx, sy, sz, yaw_deg=yaw_deg))
        self.add("EQUIP_FLANGE", box_at(cx, cy, cz, sx * 1.08, sy * 1.08, min(32.0, sz * 0.14), yaw_deg=yaw_deg))
        self.add("EQUIP_VALVE", cyl_pts((cx, cy, cz + 0.5 * sz), (cx, cy, cz + 0.5 * sz + 45.0), min(sx, sy) * 0.10))

    def add_flanged_collar(self, p0: tuple[float, float, float], p1: tuple[float, float, float], r_pipe: float, n_bolts: int = 8) -> None:
        v0, v1 = cq.Vector(*p0), cq.Vector(*p1)
        d = v1 - v0
        ax = d.normalized() if d.Length > 1e-6 else cq.Vector(0, 0, 1)
        self.add("EQUIP_SS304", cyl_pts(p0, p1, r_pipe))
        r_flg = r_pipe + max(28.0, r_pipe * 0.22)
        ft = 22.0
        f0 = v1 - ax * ft
        self.add("EQUIP_FLANGE", ring_pts((f0.x, f0.y, f0.z), p1, r_flg, r_pipe * 0.92))
        ref = cq.Vector(0, 0, 1) if abs(ax.z) < 0.9 else cq.Vector(1, 0, 0)
        u = ax.cross(ref).normalized()
        v = ax.cross(u).normalized()
        rp = 0.5 * (r_pipe + r_flg)
        for i in range(n_bolts):
            ang = i * (2.0 * math.pi / n_bolts)
            bp = v1 - ax * (ft + 6.0) + (u * math.cos(ang) + v * math.sin(ang)) * rp
            self.add("EQUIP_BOLT", hex_bolt(bp.x, bp.y, bp.z, r=max(6.0, r_pipe * 0.03), h=ft + 12.0, axis=(ax.x, ax.y, ax.z)))

    def add_concrete_plinth(
        self,
        cx: float, cy: float, z0: float, sx: float, sy: float, h: float,
        yaw_deg: float = 0.0,
        embed_pts: list[tuple[float, float, float]] | None = None,
        n_bolts_xy: tuple[int, int] | None = None,
    ) -> None:
        """Chamfered above-slab C30 concrete equipment plinth (+ optional embed plates / anchor bolts)."""
        wp = cq.Workplane("XY").rect(sx, sy).extrude(h)
        try:
            wp = wp.faces(">Z").edges().chamfer(min(14.0, h * 0.12))
        except Exception:
            pass
        s = wp.val()
        if abs(yaw_deg) > 1e-6:
            s = s.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), yaw_deg)
        self.add("C30", s.translate(cq.Vector(cx, cy, z0)))

        if embed_pts:
            for ex, ey, es in embed_pts:
                self.add("EQUIP_FLANGE", box_at(cx + ex, cy + ey, z0 + h + 6.0, es, es, 12.0, yaw_deg=yaw_deg))
                self.add("EQUIP_BOLT", hex_bolt(cx + ex, cy + ey, z0 + h + 12.0, r=9.0, h=20.0))
        elif n_bolts_xy:
            nx, ny = n_bolts_xy
            xs = [-0.38 * sx + i * (0.76 * sx / max(1, nx - 1)) for i in range(nx)] if nx > 1 else [0.0]
            ys = [-0.38 * sy + j * (0.76 * sy / max(1, ny - 1)) for j in range(ny)] if ny > 1 else [0.0]
            rad = math.radians(yaw_deg)
            c, sn = math.cos(rad), math.sin(rad)
            for lx in xs:
                for ly in ys:
                    wx = cx + lx * c - ly * sn
                    wy = cy + lx * sn + ly * c
                    self.add("EQUIP_BOLT", hex_bolt(wx, wy, z0 + h, r=8.0, h=22.0))

    def add_concrete_foot_wrap(self, cx: float, cy: float, z0: float, size: float = 440.0, h: float = 200.0) -> None:
        """Civil drawing `素混凝土包柱脚` (200mm C30 curb wrapping steel column foot on Z=0)."""
        wp = cq.Workplane("XY").rect(size, size).extrude(h)
        try:
            wp = wp.faces(">Z").edges().chamfer(12.0)
        except Exception:
            pass
        self.add("C30", wp.val().translate(cq.Vector(cx, cy, z0)))

    def add_steel_support_frame(
        self,
        cx: float, cy: float, z_bot: float, z_top: float,
        span_x: float, span_y: float,
        col_sz: float = 160.0,
        mid_tier_z: float | None = None,
        diagonal_brace: bool = True,
        ground_foot_wraps: bool = False,
        yaw_deg: float = 0.0,
    ) -> None:
        """Full 4-column H/box steel structural equipment frame + baseplates + horizontal beams + K/X bracing."""
        h = z_top - z_bot
        if h < 40.0:
            return
        hx, hy = 0.5 * span_x, 0.5 * span_y
        rad = math.radians(yaw_deg)
        c, sn = math.cos(rad), math.sin(rad)

        def _w(lx: float, ly: float) -> tuple[float, float]:
            return cx + lx * c - ly * sn, cy + lx * sn + ly * c

        corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
        for lx, ly in corners:
            wx, wy = _w(lx, ly)
            if ground_foot_wraps:
                self.add_concrete_foot_wrap(wx, wy, z_bot, size=max(380.0, col_sz * 2.2), h=min(200.0, h * 0.4))
            self.add("EQUIP_FRAME", box_z(wx, wy, z_bot, z_top, col_sz, col_sz, yaw_deg=yaw_deg))
            self.add("EQUIP_FLANGE", box_z(wx, wy, z_bot, z_bot + 24.0, col_sz * 1.55, col_sz * 1.55, yaw_deg=yaw_deg))
            self.add("EQUIP_FLANGE", box_z(wx, wy, z_top - 22.0, z_top, col_sz * 1.45, col_sz * 1.45, yaw_deg=yaw_deg))

        beam_zs = [z_top - 0.5 * col_sz]
        if h > 1600.0:
            beam_zs.append(mid_tier_z if mid_tier_z is not None else z_bot + 0.48 * h)
        elif h > 700.0 and mid_tier_z is not None:
            beam_zs.append(mid_tier_z)

        bh = min(180.0, max(90.0, col_sz * 0.9))
        bw = min(130.0, max(70.0, col_sz * 0.72))
        for bz in beam_zs:
            for sy_s in (-hy, hy):
                wx, wy = _w(0.0, sy_s)
                self.add("EQUIP_FRAME", box_at(wx, wy, bz, span_x, bw, bh, yaw_deg=yaw_deg))
            for sx_s in (-hx, hx):
                wx, wy = _w(sx_s, 0.0)
                self.add("EQUIP_FRAME", box_at(wx, wy, bz, bw, span_y, bh, yaw_deg=yaw_deg))

        if diagonal_brace and h >= 900.0:
            z_b0 = z_bot + (200.0 if ground_foot_wraps else 80.0)
            z_b1 = z_top - bh
            for sy_s in (-hy, hy):
                p0x, p0y = _w(-hx, sy_s)
                p1x, p1y = _w(hx, sy_s)
                self.add("EQUIP_FRAME", cyl_pts((p0x, p0y, z_b0), (p1x, p1y, z_b1), max(28.0, col_sz * 0.22)))
                self.add("EQUIP_FRAME", cyl_pts((p1x, p1y, z_b0), (p0x, p0y, z_b1), max(28.0, col_sz * 0.22)))
            for sx_s in (-hx, hx):
                p0x, p0y = _w(sx_s, -hy)
                p1x, p1y = _w(sx_s, hy)
                self.add("EQUIP_FRAME", cyl_pts((p0x, p0y, z_b0), (p1x, p1y, z_b1), max(28.0, col_sz * 0.22)))

    def add_caged_ladder(self, bx: float, by: float, z0: float, z1: float, dir_xy: tuple[float, float]) -> None:
        h = z1 - z0
        if h < 600.0:
            return
        dx, dy = dir_xy
        dl = max(1e-6, math.hypot(dx, dy))
        ux, uy = dx / dl, dy / dl
        tx, ty = -uy, ux
        # Two stringers + rungs every 320mm + safety cage hoops above 2100mm
        for sgn in (-220.0, 220.0):
            self.add("RAILING_STEEL", cyl_pts((bx + sgn * tx, by + sgn * ty, z0), (bx + sgn * tx, by + sgn * ty, z1 + 1050.0), 22.0))
        n_rungs = max(2, int(h // 320.0))
        for k in range(1, n_rungs + 1):
            zr = z0 + k * (h / (n_rungs + 0.5))
            self.add("RAILING_STEEL", cyl_pts((bx - 220.0 * tx, by - 220.0 * ty, zr), (bx + 220.0 * tx, by + 220.0 * ty, zr), 14.0))
        # Cage vertical bars & hoops
        z_cage0 = z0 + min(2000.0, 0.35 * h)
        if z1 - z_cage0 > 800.0:
            for ang in (-0.8, 0.0, 0.8):
                cx_b = bx + ux * 360.0 * math.cos(ang) + tx * 360.0 * math.sin(ang)
                cy_b = by + uy * 360.0 * math.cos(ang) + ty * 360.0 * math.sin(ang)
                self.add("RAILING_STEEL", cyl_pts((cx_b, cy_b, z_cage0), (cx_b, cy_b, z1 + 1050.0), 14.0))
            n_hoops = max(2, int((z1 - z_cage0) // 1100.0))
            for hk in range(n_hoops + 1):
                zh = z_cage0 + hk * ((z1 + 900.0 - z_cage0) / max(1, n_hoops))
                self.add("RAILING_STEEL", ring_pts((bx + ux * 160.0, by + uy * 160.0, zh), (bx + ux * 160.0, by + uy * 160.0, zh + 26.0), 370.0, 342.0))


def export_master_archetype(
    master_key: str,
    bucket: PartBucket,
    master_dir: str | Path,
) -> dict[str, Any]:
    """Export one reusable local-origin archetype: AP214 colored per-material .step files + .glb."""
    out_path = Path(master_dir) / master_key
    out_path.mkdir(parents=True, exist_ok=True)
    for old in out_path.glob("*.step"):
        old.unlink()

    scene = trimesh.Scene()
    parts_meta: list[dict[str, Any]] = []
    bmin = [float("inf"), float("inf"), float("inf")]
    bmax = [float("-inf"), float("-inf"), float("-inf")]

    for idx, (mat_tag, solids) in enumerate(sorted(bucket.buckets.items()), 1):
        if not solids:
            continue
        rgb = MATERIAL_RGB.get(mat_tag, (184, 201, 212))
        comp = cq.Compound.makeCompound(solids)
        bb = comp.BoundingBox()
        bmin = [min(bmin[0], bb.xmin), min(bmin[1], bb.ymin), min(bmin[2], bb.zmin)]
        bmax = [max(bmax[0], bb.xmax), max(bmax[1], bb.ymax), max(bmax[2], bb.zmax)]

        part_name = f"{idx:02d}_{mat_tag}"
        step_file = out_path / f"{part_name}.step"
        assy = cq.Assembly(name=f"{master_key}_{part_name}")
        assy.add(comp, name=part_name, color=cq.Color(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, 1.0))
        assy.save(str(step_file), exportType="STEP")

        verts, tris = comp.tessellate(1.0, 0.25)
        if verts and tris:
            v_arr = np.array([[v.x, v.y, v.z] for v in verts], dtype=np.float64)
            f_arr = np.array(tris, dtype=np.int64)
            mesh = trimesh.Trimesh(vertices=v_arr, faces=f_arr, process=False)
            rgba = np.array([rgb[0], rgb[1], rgb[2], 255], dtype=np.uint8)
            mesh.visual = trimesh.visual.ColorVisuals(mesh=mesh, face_colors=np.tile(rgba, (len(f_arr), 1)))
            scene.add_geometry(mesh, node_name=part_name, geom_name=part_name)

        all_valid = all(s.isValid() for s in solids)
        parts_meta.append(
            {
                "name": part_name,
                "part_role": mat_tag.lower(),
                "material": mat_tag,
                "step_path": str(step_file.resolve()),
                "solid_count": len(solids),
                "all_valid": bool(all_valid),
            }
        )

    glb_path = out_path / f"{master_key}.glb"
    scene.export(str(glb_path), file_type="glb")

    manifest = {
        "master_key": master_key,
        "local_bbox_mm": [round(v, 2) for v in (*bmin, *bmax)],
        "preview_glb_rel": f"_masters/{master_key}/{master_key}.glb",
        "parts": parts_meta,
    }
    (out_path / f"{master_key}_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
