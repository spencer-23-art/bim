"""Curved East-face exterior branding & vertical calligraphy for Qinghai Yuntianhua granulating tower.

Generates watertight OpenCASCADE BREP solids wrapped concentrically onto R = 10305..10345mm
centered at East (+X, 0 deg) azimuth in local tower-center coordinates:
- Molecular diamond icon (TOWER_LOGO_BLUE ring/nodes + TOWER_LOGO_GOLD center diamond)
- Horizontal header "云天化集团" + "YUNTIANHUA GROUP" (TOWER_LOGO_BLUE)
- Giant vertical stylized "云 / 天 / 化" (TOWER_LOGO_BLUE)
"""

from __future__ import annotations

import math
from typing import Iterable

import cadquery as cq

from .common import PartBucket


R_SHELL_IN = 10305.0
R_SHELL_OUT = 10345.0
R_REF = 10325.0
FONT_SIMHEI = r"C:\Windows\Fonts\simhei.ttf"
FONT_ARIALBD = r"C:\Windows\Fonts\arialbd.ttf"


def _make_arc_annulus(
    z_min: float = 68000.0,
    z_max: float = 117000.0,
    r_in: float = R_SHELL_IN,
    r_out: float = R_SHELL_OUT,
) -> cq.Solid:
    h = z_max - z_min
    outer = cq.Solid.makeCylinder(r_out, h, cq.Vector(0.0, 0.0, z_min), cq.Vector(0.0, 0.0, 1.0))
    inner = cq.Solid.makeCylinder(r_in, h + 200.0, cq.Vector(0.0, 0.0, z_min - 100.0), cq.Vector(0.0, 0.0, 1.0))
    return outer.cut(inner)


def _poly_solid_east(pts_uv: list[tuple[float, float]], *, r_ref: float = R_REF, depth: float = 3500.0) -> cq.Solid:
    """Extrude a 2D (u=arc-Y, v=Z) polygon from x=8500 along +X with arc-length unwarping."""
    plane = cq.Plane(origin=cq.Vector(8500.0, 0.0, 0.0), xDir=cq.Vector(0.0, 1.0, 0.0), normal=cq.Vector(1.0, 0.0, 0.0))
    proj_raw = [(r_ref * math.sin(u / r_ref), v) for u, v in pts_uv]
    proj: list[tuple[float, float]] = []
    for x, y in proj_raw:
        if not proj or math.hypot(x - proj[-1][0], y - proj[-1][1]) > 0.5:
            proj.append((x, y))
    if len(proj) >= 2 and math.hypot(proj[0][0] - proj[-1][0], proj[0][1] - proj[-1][1]) <= 0.5:
        proj.pop()
    return cq.Workplane(plane).polyline(proj).close().extrude(depth).val()


def _disc_solid_east(u_c: float, v_c: float, radius: float, *, n_seg: int = 36, r_ref: float = R_REF, depth: float = 3500.0) -> cq.Solid:
    pts = [
        (u_c + radius * math.cos(2.0 * math.pi * i / n_seg), v_c + radius * math.sin(2.0 * math.pi * i / n_seg))
        for i in range(n_seg)
    ]
    return _poly_solid_east(pts, r_ref=r_ref, depth=depth)


def _bar_solid_east(p0: tuple[float, float], p1: tuple[float, float], half_w: float) -> cq.Solid:
    u0, v0 = p0
    u1, v1 = p1
    du, dv = u1 - u0, v1 - v0
    L = max(1e-6, math.hypot(du, dv))
    nx, ny = -dv / L * half_w, du / L * half_w
    pts = [(u0 + nx, v0 + ny), (u1 + nx, v1 + ny), (u1 - nx, v1 - ny), (u0 - nx, v0 - ny)]
    return _poly_solid_east(pts)


def _qbezier(p0: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float], n: int = 12) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        out.append((
            mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0],
            mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1],
        ))
    return out


def _fuse_and_clip(solids: Iterable[cq.Solid], shell: cq.Solid) -> list[cq.Solid]:
    """Fuse overlapping sub-strokes into clean coplanar-free Solids, then wrap onto shell."""
    raw = [s for s in solids if s is not None]
    if not raw:
        return []
    merged = raw[0]
    unmerged: list[cq.Solid] = []
    for s in raw[1:]:
        try:
            cand = merged.fuse(s)
            if cand.isValid() and cand.Volume() > 1.0:
                sols = cand.Solids()
                if len(sols) == 1:
                    merged = sols[0]
                    continue
        except Exception:
            pass
        unmerged.append(s)

    groups = [merged] + unmerged
    out: list[cq.Solid] = []
    for g in groups:
        try:
            clipped = g.intersect(shell)
            for s in clipped.Solids():
                if s.isValid() and s.Volume() > 1.0:
                    out.append(s)
        except Exception:
            pass
    return out


def _build_yth_char_solids(char_key: str, u_c: float, z_c: float, w_mm: float, h_mm: float, shell: cq.Solid) -> list[cq.Solid]:
    """Build exact Yuntianhua stylized calligraphic strokes for '云', '天', '化' in (u, v)."""
    hu, hv = 0.5 * w_mm, 0.5 * h_mm

    def pt(un: float, vn: float) -> tuple[float, float]:
        return (u_c + un * hu, z_c + vn * hv)

    def poly(npts: list[tuple[float, float]]) -> cq.Solid:
        return _poly_solid_east([pt(un, vn) for un, vn in npts])

    if char_key == "云":
        # 1. Top stroke: bold rounded left bulb + crisp dead-horizontal bar
        top_bulb = _disc_solid_east(u_c - 0.80 * hu, z_c + 0.83 * hv, radius=0.145 * hu)
        top_bar = poly([(-0.80, 0.91), (0.84, 0.91), (0.84, 0.75), (-0.80, 0.75)])
        # 2. Middle wide dead-horizontal bar
        mid_bar = poly([(-0.84, 0.52), (0.86, 0.52), (0.86, 0.28), (-0.84, 0.28)])
        # 3. Bottom '厶': level base & inner ceiling, straight vertical outer left heel, upturned right wedge
        bottom_mu = poly([
            (-0.46, 0.30),
            (0.02, 0.30),
            (-0.46, -0.52),
            (0.42, -0.52),
            (0.18, -0.02),
            (0.52, -0.02),
            (0.84, -0.44),
            (0.84, -0.90),
            (-0.84, -0.90),
            (-0.84, -0.36),
        ])
        return _fuse_and_clip([top_bulb, top_bar, mid_bar, bottom_mu], shell)

    if char_key == "天":
        # 1. Top brush bar (100% dead-horizontal)
        top_bar = poly([(-0.86, 0.90), (0.86, 0.90), (0.86, 0.64), (-0.86, 0.64)])
        # 2. Middle cross bar (100% dead-horizontal)
        mid_bar = poly([(-0.86, 0.34), (0.86, 0.34), (0.86, 0.08), (-0.86, 0.08)])
        # 3. Symmetric central spine splitting into broad bell-bottom sweeping wings
        r_outer = _qbezier((0.17, 0.08), (0.32, -0.44), (0.86, -0.56), 10)
        arch_under = _qbezier((0.27, -0.94), (0.0, -0.42), (-0.27, -0.94), 10)
        l_outer = _qbezier((-0.86, -0.56), (-0.32, -0.44), (-0.17, 0.08), 10)
        legs = poly(
            [(-0.17, 0.72), (0.17, 0.72), (0.17, 0.08)]
            + r_outer[1:]
            + [(0.86, -0.94)]
            + arch_under
            + [(-0.86, -0.94)]
            + l_outer
        )
        return _fuse_and_clip([top_bar, mid_bar, legs], shell)

    if char_key == "化":
        # 1. Left '亻': heavy angled upper-left blade + plumb vertical stem
        left_pillar = poly([
            (-0.42, 0.92),
            (-0.28, 0.74),
            (-0.44, 0.36),
            (-0.44, -0.90),
            (-0.76, -0.90),
            (-0.76, 0.28),
            (-0.86, 0.28),
            (-0.86, 0.44),
        ])
        # 2. Middle-right '乚': plumb vertical stem curving cleanly at heel into level horizontal bar + dot
        hook_inner = _qbezier((0.14, -0.54), (0.14, -0.72), (0.34, -0.72), 8)
        hook_outer = _qbezier((0.14, -0.90), (-0.22, -0.90), (-0.22, -0.56), 8)
        mid_l = poly(
            [(-0.22, 0.88), (0.14, 0.88)]
            + hook_inner
            + [(0.76, -0.72), (0.76, -0.90)]
            + hook_outer
        )
        # 3. Upper-right slanted blade swooping into right side of central stem
        blade_outer = _qbezier((0.84, 0.84), (0.80, 0.14), (0.48, -0.22), 10)
        blade_inner = _qbezier((0.10, 0.02), (0.44, 0.24), (0.46, 0.84), 10)
        right_blade = poly(blade_outer + [(0.10, -0.22)] + blade_inner)
        # 4. Iconic trademark circular dot connected cleanly at bottom-right tip
        brand_dot = _disc_solid_east(u_c + 0.76 * hu, z_c - 0.81 * hv, radius=0.165 * hu)
        return _fuse_and_clip([left_pillar], shell) + _fuse_and_clip([mid_l, right_blade, brand_dot], shell)

    raise ValueError(f"Unsupported char_key: {char_key}")


def _radial_text_char(ch: str, u_c: float, z_c: float, size_mm: float, font_path: str, shell: cq.Solid) -> list[cq.Solid]:
    theta = u_c / R_REF
    c, s = math.cos(theta), math.sin(theta)
    pl = cq.Plane(
        origin=cq.Vector(9000.0 * c, 9000.0 * s, z_c),
        xDir=cq.Vector(-s, c, 0.0),
        normal=cq.Vector(c, s, 0.0),
    )
    wp = cq.Workplane(pl).text(ch, size_mm, 2400.0, fontPath=font_path, halign="center", valign="center")
    out: list[cq.Solid] = []
    for sol in wp.val().Solids():
        try:
            clipped = sol.intersect(shell)
            for piece in clipped.Solids():
                if piece.isValid() and piece.Volume() > 1.0:
                    out.append(piece)
        except Exception:
            pass
    return out


def build_tower_logo_yth() -> PartBucket:
    """Build complete curved Yuntianhua Group emblem + header + vertical '云天化' on East face."""
    bucket = PartBucket()
    shell = _make_arc_annulus(z_min=68000.0, z_max=117000.0)

    # 1. Molecular Diamond Emblem (Z = 107.6m .. 114.6m, center u=0, z=111100)
    zc_ico = 111100.0
    d_ico = 2650.0
    nodes = [
        (0.0, zc_ico + d_ico),       # top
        (-d_ico, zc_ico),            # left
        (0.0, zc_ico - d_ico),       # bottom
        (d_ico, zc_ico),             # right (top<->right intentionally OPEN!)
    ]
    ico_solids: list[cq.Solid] = [_disc_solid_east(nu, nv, 770.0) for nu, nv in nodes]
    for a_idx, b_idx in ((0, 1), (1, 2), (2, 3)):
        ico_solids.append(_bar_solid_east(nodes[a_idx], nodes[b_idx], half_w=275.0))
    for s in _fuse_and_clip(ico_solids, shell):
        bucket.add("TOWER_LOGO_BLUE", s)

    gold_diamond = _poly_solid_east([
        (0.0, zc_ico + 1360.0),
        (1360.0, zc_ico),
        (0.0, zc_ico - 1360.0),
        (-1360.0, zc_ico),
    ])
    for s in _fuse_and_clip([gold_diamond], shell):
        bucket.add("TOWER_LOGO_GOLD", s)

    # 2. Horizontal "云天化集团" (Z_center = 105450mm, 5 chars across u = -3360..+3360)
    zh_cn = 105450.0
    for ch, u_pos in (("云", -3360.0), ("天", -1680.0), ("化", 0.0), ("集", 1680.0), ("团", 3360.0)):
        if ch in ("云", "天", "化"):
            for s in _build_yth_char_solids(ch, u_pos, zh_cn, 1420.0, 1500.0, shell):
                bucket.add("TOWER_LOGO_BLUE", s)
        else:
            for s in _radial_text_char(ch, u_pos, zh_cn, 1620.0, FONT_SIMHEI, shell):
                bucket.add("TOWER_LOGO_BLUE", s)

    # 3. English "YUNTIANHUA GROUP" (Z_center = 103750mm)
    zh_en = 103750.0
    en_text = "YUNTIANHUA GROUP"
    # Balanced glyph advance weights (spaces & narrow letters slightly tighter)
    weights = [0.68 if c == " " else (0.55 if c == "I" else 1.0) for c in en_text]
    tot_w = sum(weights)
    span_en = 8100.0
    cur_u = -0.5 * span_en
    for ch, w in zip(en_text, weights):
        adv = span_en * (w / tot_w)
        u_mid = cur_u + 0.5 * adv
        cur_u += adv
        if ch == " ":
            continue
        for s in _radial_text_char(ch, u_mid, zh_en, 610.0, FONT_ARIALBD, shell):
            bucket.add("TOWER_LOGO_BLUE", s)

    # 4. Giant Stylized Vertical "云 / 天 / 化" (Z = 71.0m .. 100.2m, u=0)
    vertical_specs = (
        ("云", 96300.0, 6400.0, 7700.0),
        ("天", 86000.0, 6600.0, 8400.0),
        ("化", 75200.0, 6600.0, 8600.0),
    )
    for ch, zc, cw, ch_h in vertical_specs:
        for s in _build_yth_char_solids(ch, 0.0, zc, cw, ch_h, shell):
            bucket.add("TOWER_LOGO_BLUE", s)

    return bucket
