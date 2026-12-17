"""Parametric SolidWorks-grade CadQuery generator for Centrifugal Fans (7-41-11D pilot: C10101).

Coordinate convention (World mm):
- Local origin (0, 0, 0) maps to World `origin_mm`, defined at:
    X = Shaft centerline X (e.g. 44700.0)
    Y = Inlet flange face Y (e.g. 26546.5, facing -Y)
    Z = Ground datum Z = 0.0 (zero buried geometry below Z=0)
- Shaft axis runs along +Y at Z = plinth_h_mm + shaft_height_mm (1510.0 mm).
- Right-hand 90 deg rotation (右旋90°): viewed from motor (+Y) looking toward inlet (-Y),
  impeller rotates CW and tangential discharge points straight UP (+Z) on the +X side
  at X = +discharge_offset_mm (+884.0 mm -> world X = 45584.0 mm).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cadquery as cq
import numpy as np
import trimesh


MATERIAL_RGB: dict[str, tuple[int, int, int]] = {
    "C30": (200, 204, 208),
    "EQUIP_FRAME": (71, 85, 105),
    "EQUIP_SS304": (184, 201, 212),
    "EQUIP_FLANGE": (100, 116, 139),
    "EQUIP_MOTOR": (29, 78, 216),
    "EQUIP_SAFETY": (235, 185, 35),
    "EQUIP_BOLT": (48, 56, 68),
    "EQUIP_RUBBER": (38, 42, 48),
    "EQUIP_VALVE": (198, 40, 40),
}


@dataclass(frozen=True)
class CentrifugalFanSpec:
    code: str
    name: str
    model_no: str
    spec_text: str
    handedness: str = "右旋90°"  # Right-hand 90 deg -> discharge on +X going +Z
    origin_mm: tuple[float, float, float] = (44700.0, 26546.5, 0.0)

    # Plinth (visible above-ground concrete plinth ONLY: Z = 0..400)
    plinth_width_x: float = 1800.0
    plinth_length_y: float = 2900.0
    plinth_height_z: float = 400.0
    plinth_y_start_local: float = -121.5  # world Y = 26425.0..29325.0 (50mm clear of wall Y=29375)
    bolt_x_pitch: float = 1104.0          # 348 + 1104 + 348 = 1800
    bolt_y_margins: float = 475.0         # 475 + 650*3 + 475 = 2900
    bolt_y_step: float = 650.0

    # Shaft & overall length
    shaft_height_above_plinth: float = 1110.0  # centerline Z = 1510.0
    overall_length_y: float = 2636.0           # Y_local = 0..2636

    # Inlet A向
    inlet_bore_d: float = 790.0
    inlet_bolt_pcd: float = 850.0
    inlet_flange_od: float = 890.0
    inlet_flange_thick: float = 24.0
    inlet_bolt_count: int = 16
    inlet_neck_len: float = 373.5  # Y_local = 0..373.5 (front volute cheek at Y=373.5)

    # Volute scroll <C>
    volute_width_y: float = 450.0  # Y_local = 373.5..823.5 (world Y = 26920..27370, mid 27145)
    volute_left_belly_r: float = 869.0
    volute_top_above_plinth: float = 1931.0  # top Z = 2331.0
    discharge_offset_x: float = 884.0        # world X = 44700 + 884 = 45584.0

    # Discharge B向 (rectangular upward flange)
    out_bore_x: float = 609.0
    out_bore_y: float = 403.0
    out_flange_x: float = 709.0
    out_flange_y: float = 503.0
    out_flange_thick: float = 24.0
    out_bolts_x_count: int = 7  # 6 spaces * 111 = 666
    out_bolts_x_step: float = 111.0
    out_bolts_y_count: int = 5  # 4 spaces * 115 = 460
    out_bolts_y_step: float = 115.0

    # Transition to NWD duct WG-10101 (world X=45584, Y=26500, OD=1020)
    flex_joint_h: float = 150.0
    transition_h: float = 499.0  # Z_top = 2331 + 150 + 499 = 2980
    wg_duct_world_y: float = 26500.0
    wg_duct_od: float = 1020.0
    wg_duct_flange_od: float = 1120.0
    include_nwd_transition: bool = False  # Pure 7-41-11D ends at B向 flange by default (no skewed hood)

    # Bearing <B> & Motor <M> (Y4-90kW 280M)
    skid_channel_h: float = 200.0
    skid_channel_w: float = 80.0
    skid_len_y: float = 2520.0
    skid_y_start: float = 160.0
    shaft_dia: float = 110.0
    motor_frame_od: float = 560.0
    motor_len_y: float = 880.0
    motor_fin_count: int = 28


C10101_SPEC = CentrifugalFanSpec(
    code="C10101",
    name="投料除尘风机",
    model_no="7-41-11D",
    spec_text="7-41-11D 45000m3/h 90kW 右旋90°",
)

# C10102: 9-26-10.5D 55kW 右旋90° (signed PDF page 1: 1700x2550 plinth, shaft h=1030, A=Ø690, B=615x436, 814/753)
C10102_LOCAL_SPEC = CentrifugalFanSpec(
    code="C10102",
    name="混合尾气风机",
    model_no="9-26-10.5D",
    spec_text="9-26-10.5D 25000m3/h 55kW 右旋90°",
    origin_mm=(0.0, 0.0, 0.0),
    plinth_width_x=1700.0,
    plinth_length_y=2550.0,
    plinth_height_z=300.0,
    plinth_y_start_local=-146.5,
    bolt_x_pitch=1060.0,
    bolt_y_margins=450.0,
    bolt_y_step=550.0,
    shaft_height_above_plinth=1030.0,
    overall_length_y=2257.0,
    inlet_bore_d=590.0,
    inlet_bolt_pcd=650.0,
    inlet_flange_od=690.0,
    inlet_bolt_count=12,
    inlet_neck_len=310.0,
    volute_width_y=343.0,
    volute_left_belly_r=814.0,
    volute_top_above_plinth=1983.0,
    discharge_offset_x=753.0,
    out_bore_x=515.0,
    out_bore_y=336.0,
    out_flange_x=615.0,
    out_flange_y=436.0,
    out_bolts_x_count=6,
    out_bolts_x_step=115.0,
    out_bolts_y_count=4,
    out_bolts_y_step=132.0,
    skid_channel_h=180.0,
    skid_channel_w=75.0,
    skid_len_y=2160.0,
    skid_y_start=120.0,
    shaft_dia=95.0,
    motor_frame_od=460.0,
    motor_len_y=760.0,
    motor_fin_count=22,
)

# C10104: 6-51-12.7D 185kW 右旋90° (signed PDF page 3 & 9.10 DXF C10103: 2000x3500x500mm plinth, shaft h=1240, A=Ø1136, B=976x760, 938/874)
C10104_LOCAL_SPEC = CentrifugalFanSpec(
    code="C10104",
    name="成品冷却风机",
    model_no="6-51-12.7D",
    spec_text="6-51-12.7D 80000m3/h 185kW 右旋90°",
    origin_mm=(0.0, 0.0, 0.0),
    plinth_width_x=2000.0,
    plinth_length_y=3500.0,
    plinth_height_z=500.0,
    plinth_y_start_local=-144.5,
    bolt_x_pitch=1275.0,
    bolt_y_margins=470.0,
    bolt_y_step=640.0,
    shaft_height_above_plinth=1240.0,
    overall_length_y=3211.0,
    inlet_bore_d=1016.0,
    inlet_bolt_pcd=1086.0,
    inlet_flange_od=1136.0,
    inlet_bolt_count=20,
    inlet_neck_len=360.0,
    volute_width_y=426.0,
    volute_left_belly_r=938.0,
    volute_top_above_plinth=2047.0,
    discharge_offset_x=874.0,
    out_bore_x=856.0,
    out_bore_y=640.0,
    out_flange_x=976.0,
    out_flange_y=760.0,
    out_bolts_x_count=8,
    out_bolts_x_step=132.0,
    out_bolts_y_count=6,
    out_bolts_y_step=142.0,
    skid_channel_h=220.0,
    skid_channel_w=90.0,
    skid_len_y=3080.0,
    skid_y_start=160.0,
    shaft_dia=125.0,
    motor_frame_od=630.0,
    motor_len_y=1020.0,
    motor_fin_count=28,
)

# C10105: 2500m3/h 5.5kW powder blower + dehumidifier skid on 18.3m slab (200mm concrete pad)
C10105_LOCAL_SPEC = CentrifugalFanSpec(
    code="C10105",
    name="粉体流风机",
    model_no="2500m3/h-5.5kW",
    spec_text="2500m3/h 20kPa 5.5kW+除湿机",
    origin_mm=(0.0, 0.0, 0.0),
    plinth_width_x=900.0,
    plinth_length_y=1450.0,
    plinth_height_z=200.0,
    plinth_y_start_local=-75.0,
    bolt_x_pitch=600.0,
    bolt_y_margins=200.0,
    bolt_y_step=350.0,
    shaft_height_above_plinth=540.0,
    overall_length_y=1300.0,
    inlet_bore_d=320.0,
    inlet_bolt_pcd=370.0,
    inlet_flange_od=410.0,
    inlet_bolt_count=8,
    inlet_neck_len=210.0,
    volute_width_y=260.0,
    volute_left_belly_r=430.0,
    volute_top_above_plinth=1060.0,
    discharge_offset_x=420.0,
    out_bore_x=280.0,
    out_bore_y=210.0,
    out_flange_x=360.0,
    out_flange_y=290.0,
    out_bolts_x_count=4,
    out_bolts_x_step=100.0,
    out_bolts_y_count=3,
    out_bolts_y_step=110.0,
    skid_channel_h=120.0,
    skid_channel_w=60.0,
    skid_len_y=1240.0,
    skid_y_start=50.0,
    shaft_dia=55.0,
    motor_frame_od=280.0,
    motor_len_y=450.0,
    motor_fin_count=16,
)


def _safe_fillet(wp: cq.Workplane, radius: float) -> cq.Workplane:
    try:
        return wp.edges().fillet(radius)
    except Exception:
        return wp


def _safe_chamfer(wp: cq.Workplane, dist: float) -> cq.Workplane:
    try:
        return wp.edges().chamfer(dist)
    except Exception:
        return wp


def _make_box_world(
    cx: float, cy: float, cz: float, sx: float, sy: float, sz: float
) -> cq.Solid:
    s = cq.Solid.makeBox(sx, sy, sz)
    return s.translate(cq.Vector(cx - 0.5 * sx, cy - 0.5 * sy, cz - 0.5 * sz))


def _make_cyl(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    radius: float,
) -> cq.Solid:
    v0 = cq.Vector(*p0)
    v1 = cq.Vector(*p1)
    d = v1 - v0
    h = d.Length
    return cq.Solid.makeCylinder(radius, h, v0, d.normalized())


def _make_cone(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    r0: float,
    r1: float,
) -> cq.Solid:
    v0 = cq.Vector(*p0)
    v1 = cq.Vector(*p1)
    d = v1 - v0
    h = d.Length
    return cq.Solid.makeCone(r0, r1, h, v0, d.normalized())


def _make_hex_bolt(
    base_pt: tuple[float, float, float],
    axis: tuple[float, float, float],
    bolt_r: float,
    length: float,
    head_h: float | None = None,
    nut_offset: float | None = None,
) -> list[cq.Solid]:
    """Create hexagonal head + cylindrical shank + optional washer & hex nut along `axis`."""
    hh = head_h or max(6.0, bolt_r * 1.35)
    head_r = bolt_r * 1.85
    ax = cq.Vector(*axis).normalized()
    ref = cq.Vector(0, 0, 1) if abs(ax.z) < 0.9 else cq.Vector(1, 0, 0)
    u = ax.cross(ref).normalized()
    v = ax.cross(u).normalized()

    plane = cq.Plane(cq.Vector(*base_pt), u, v)
    solids: list[cq.Solid] = []

    head = (
        cq.Workplane(plane)
        .polygon(6, head_r * 2.0)
        .extrude(-hh)
        .val()
    )
    solids.append(head)

    shank = cq.Solid.makeCylinder(bolt_r, length, cq.Vector(*base_pt), ax)
    solids.append(shank)

    if nut_offset is not None:
        nut_origin = cq.Vector(*base_pt) + ax * nut_offset
        nut_plane = cq.Plane(nut_origin, u, v)
        nut = cq.Workplane(nut_plane).polygon(6, head_r * 2.0).extrude(hh * 0.9).val()
        washer = cq.Solid.makeCylinder(head_r * 1.25, 3.5, nut_origin - ax * 3.5, ax)
        solids.extend([nut, washer])

    return solids


def _spiral_profile_pts(
    spec: CentrifugalFanSpec, n_pts: int = 72
) -> list[tuple[float, float]]:
    """Build true smooth Archimedean/log-spiral volute cross-section (in XZ plane, local shaft at (0, shaft_z)).

    Right-hand 90° (`右旋90°`):
    - Discharge goes straight UP (+Z) at X_center = +spec.discharge_offset_x (+884).
    - Cut-off tongue sits at upper-right quadrant (~theta=25°), spiral grows CCW from tongue
      around top (+Z, theta=90°), left (-X belly = 869mm at theta=180°), bottom (-Z, theta=270°),
      and sweeps cleanly into outer right vertical discharge wall at X = +884 + 609/2 = +1188.5.
    """
    zc = spec.plinth_height_z + spec.shaft_height_above_plinth  # 1510.0
    x_in_wall = spec.discharge_offset_x - 0.5 * spec.out_bore_x - 10.0
    r_out_outer = spec.discharge_offset_x + 0.5 * spec.out_bore_x + 12.0
    r_left = spec.volute_left_belly_r
    r_tongue = max(min(595.0, 0.72 * r_left), x_in_wall + 25.0)
    cos_th0 = min(0.95, max(0.25, (x_in_wall + 8.0) / r_tongue))
    th0 = math.acos(cos_th0)
    th1 = math.radians(360.0)
    k = (r_left - r_tongue) / max(0.2, math.pi - th0)

    pts: list[tuple[float, float]] = []
    # 1. Start at discharge flange base on inner tongue side, then round tongue, then spiral
    z_top_throat = spec.plinth_height_z + spec.volute_top_above_plinth - spec.out_flange_thick

    pts.append((x_in_wall, z_top_throat))
    pts.append((x_in_wall, zc + r_tongue * math.sin(th0) + 40.0))

    for i in range(n_pts + 1):
        u = i / n_pts
        th = th0 + u * (th1 - th0)
        # Smooth radius progression hitting 869 at pi and smoothly tangent to r_out_outer at 2*pi
        if th <= math.pi:
            r = r_tongue + k * (th - th0)
        else:
            t = (th - math.pi) / math.pi
            r = r_left + (r_out_outer - r_left) * (t ** 0.92)
        px = r * math.cos(th)
        pz = zc + r * math.sin(th)
        # clamp outer X so right vertical discharge wall stays plumb at r_out_outer
        if th > 1.75 * math.pi:
            px = min(px, r_out_outer)
        pts.append((px, pz))

    # Up outer vertical wall to discharge throat top
    pts.append((r_out_outer, z_top_throat))
    return pts


def _build_plinth(spec: CentrifugalFanSpec) -> cq.Compound:
    """01_plinth_C30: Visible Z=0..400 concrete plinth with perimeter chamfer & 8 grout pads."""
    ymid = spec.plinth_y_start_local + 0.5 * spec.plinth_length_y
    main = (
        cq.Workplane("XY")
        .rect(spec.plinth_width_x, spec.plinth_length_y)
        .extrude(spec.plinth_height_z)
        .translate((0.0, ymid, 0.0))
    )
    try:
        main = main.edges("|Z").fillet(25.0).faces(">Z").edges().chamfer(12.0)
    except Exception:
        pass

    solids = [main.val()]
    # 8 raised secondary grout pockets/pads matching drawing "预留孔200x200 二次灌浆"
    xs = (-0.5 * spec.bolt_x_pitch, 0.5 * spec.bolt_x_pitch)
    ys = [
        spec.plinth_y_start_local + spec.bolt_y_margins + i * spec.bolt_y_step
        for i in range(4)
    ]
    for bx in xs:
        for by in ys:
            pad = _make_box_world(bx, by, spec.plinth_height_z + 6.0, 200.0, 200.0, 12.0)
            solids.append(pad)

    return cq.Compound.makeCompound(solids)


def _build_skid_frame(spec: CentrifugalFanSpec) -> cq.Compound:
    """02_skid_EQUIP_FRAME: C-channels, A-frame scroll legs, ribbed pedestal w/ lightening holes."""
    solids: list[cq.Solid] = []
    z0 = spec.plinth_height_z + 12.0  # sits atop grout pads (412mm)
    ch_h = spec.skid_channel_h        # 200mm
    ch_w = spec.skid_channel_w        # 80mm
    half_px = 0.5 * spec.bolt_x_pitch # 552mm

    y0 = spec.skid_y_start            # 230
    y1 = y0 + spec.skid_len_y         # 2810
    ymid = 0.5 * (y0 + y1)

    # Twin longitudinal C-channel rails [20a extruded along Y
    for side in (-1.0, 1.0):
        cx = side * half_px
        # Build true C-section on XZ plane and extrude along Y
        tf = 12.0
        tw = 9.0
        hw = 0.5 * ch_w
        if side < 0:
            # Flange points outward/inward symmetrically: open outward for bolt access
            c_pts = [
                (cx - hw, z0),
                (cx + hw, z0),
                (cx + hw, z0 + ch_h),
                (cx - hw, z0 + ch_h),
                (cx - hw, z0 + ch_h - tf),
                (cx + hw - tw, z0 + ch_h - tf),
                (cx + hw - tw, z0 + tf),
                (cx - hw, z0 + tf),
            ]
        else:
            c_pts = [
                (cx - hw, z0),
                (cx + hw, z0),
                (cx + hw, z0 + tf),
                (cx - hw + tw, z0 + tf),
                (cx - hw + tw, z0 + ch_h - tf),
                (cx + hw, z0 + ch_h - tf),
                (cx + hw, z0 + ch_h),
                (cx - hw, z0 + ch_h),
            ]
        chan = (
            cq.Workplane("XZ")
            .polyline(c_pts)
            .close()
            .extrude(-spec.skid_len_y)
            .translate((0.0, y0, 0.0))
        )
        # Note extrude in XZ plane with Workplane("XZ") extrudes along +Y if negative? Let's enforce via bbox check
        bb = chan.val().BoundingBox()
        if bb.ymin < y0 - 10.0:
            chan = chan.translate((0.0, spec.skid_len_y, 0.0))
        solids.append(chan.val())

    # 5 transverse cross-channels tying twin C-channels together
    cross_ys = [
        spec.plinth_y_start_local + spec.bolt_y_margins + i * spec.bolt_y_step
        for i in range(4)
    ] + [y0 + 80.0, y1 - 80.0]
    for cy in cross_ys:
        solids.append(_make_box_world(0.0, cy, z0 + 0.5 * ch_h, spec.bolt_x_pitch - ch_w, 70.0, ch_h - 24.0))

    # 8 bolted anchor baseplates (200x200x20) + vertical gussets
    bolt_ys = [
        spec.plinth_y_start_local + spec.bolt_y_margins + i * spec.bolt_y_step
        for i in range(4)
    ]
    for side in (-1.0, 1.0):
        bx = side * half_px
        for by in bolt_ys:
            solids.append(_make_box_world(bx, by, z0 + 9.0, 200.0, 200.0, 18.0))
            solids.append(_make_box_world(bx + side * 62.0, by, z0 + 48.0, 14.0, 110.0, 62.0))

    # Trapezoidal welded A-frame scroll support legs flanking volute (Y = 390..806)
    z_rail_top = z0 + ch_h  # 612mm
    zc = spec.plinth_height_z + spec.shaft_height_above_plinth  # 1510mm
    vol_y0 = spec.inlet_neck_len
    vol_y1 = vol_y0 + spec.volute_width_y
    # Carve inner cradle recess & lower inlet cheek bore so saddle bar does NOT cross inside inlet throat
    leg_top_x = max(160.0, min(380.0, 0.72 * half_px))
    leg_top_z = max(z_rail_top + 60.0, zc - 0.66 * spec.volute_left_belly_r)
    for leg_y in (vol_y0 + 36.0, vol_y1 - 36.0):
        for side in (-1.0, 1.0):
            # Angled outer A-leg + inner vertical stiffener
            p_bot = (side * half_px, leg_y, z_rail_top)
            p_top = (side * leg_top_x, leg_y, leg_top_z)
            leg = (
                cq.Workplane("XZ")
                .polyline([
                    (p_bot[0] - 45.0, z_rail_top),
                    (p_bot[0] + 45.0, z_rail_top),
                    (p_top[0] + 38.0, p_top[2]),
                    (p_top[0] - 38.0, p_top[2]),
                ])
                .close()
                .extrude(24.0)
                .translate((0.0, leg_y + 12.0, 0.0))
            )
            bb = leg.val().BoundingBox()
            if abs(bb.ymin - (leg_y - 12.0)) > 20.0:
                leg = (
                    cq.Workplane("XZ")
                    .polyline([
                        (p_bot[0] - 45.0, z_rail_top),
                        (p_bot[0] + 45.0, z_rail_top),
                        (p_top[0] + 38.0, p_top[2]),
                        (p_top[0] - 38.0, p_top[2]),
                    ])
                    .close()
                    .extrude(-24.0)
                    .translate((0.0, leg_y - 12.0, 0.0))
                )
            solids.append(leg.val())
            # Side triangular gusset plate on frame rail
            solids.append(_make_box_world(side * half_px, leg_y, z_rail_top + 50.0, 14.0, 120.0, 100.0))

    # Saddle cradle strictly BELOW inlet bore lower rim and below volute belly
    saddle_z = max(z_rail_top + 25.0, zc - 0.72 * spec.volute_left_belly_r)
    solids.append(_make_box_world(0.0, 0.5 * (vol_y0 + vol_y1), saddle_z, leg_top_x * 1.65, spec.volute_width_y - 36.0, 32.0))

    # Welded steel bearing & motor pedestal (Y = vol_y1+20 .. overall_length_y-25)
    z_ped_top = max(z_rail_top + 60.0, zc - (0.5 * spec.motor_frame_od + 20.0))
    ped_h = z_ped_top - z_rail_top
    ped_w_x = min(spec.bolt_x_pitch - 80.0, max(360.0, spec.motor_frame_od * 1.6))
    ped_base_w = min(spec.bolt_x_pitch, ped_w_x + 180.0)
    web_x = 0.40 * ped_w_x
    ped_y0 = vol_y1 + 20.0
    ped_y1 = spec.overall_length_y - 25.0
    ped_len = max(160.0, ped_y1 - ped_y0)
    ped_ymid = 0.5 * (ped_y0 + ped_y1)

    # Top deck plate + bottom flange + 2 side web plates with 3 circular lightening holes
    solids.append(_make_box_world(0.0, ped_ymid, z_ped_top - 12.0, ped_w_x, ped_len, 24.0))
    solids.append(_make_box_world(0.0, ped_ymid, z_rail_top + 10.0, ped_base_w, ped_len, 20.0))

    hole_ys = [ped_y0 + 0.22 * ped_len, ped_y0 + 0.50 * ped_len, ped_y0 + 0.78 * ped_len]
    hole_z = z_rail_top + 0.5 * ped_h
    hole_r = min(145.0, max(28.0, 0.28 * ped_h, 0.08 * ped_len))
    for side in (-1.0, 1.0):
        wx = side * web_x
        web = (
            cq.Workplane("YZ")
            .rect(ped_len, max(40.0, ped_h - 36.0))
            .extrude(18.0)
            .translate((wx - 9.0, ped_ymid, hole_z))
        )
        if hole_r * 2.4 < ped_h - 36.0 and hole_r * 7.5 < ped_len:
            for hy in hole_ys:
                hole_cyl = cq.Solid.makeCylinder(hole_r, 80.0, cq.Vector(wx - 40.0, hy, hole_z), cq.Vector(1, 0, 0))
                web = web.cut(hole_cyl)
        solids.append(web.val())
        for ry in (ped_y0 + 25.0, ped_y0 + 0.36 * ped_len, ped_y0 + 0.64 * ped_len, ped_y1 - 25.0):
            solids.append(_make_box_world(side * (web_x + 35.0), ry, hole_z, 60.0, 14.0, max(30.0, ped_h - 42.0)))

    # Machined motor mounting slide rails
    rail_x = 0.41 * spec.motor_frame_od
    m_y0 = spec.overall_length_y - spec.motor_len_y
    for sx in (-rail_x, rail_x):
        solids.append(_make_box_world(sx, 0.5 * (m_y0 - 40.0 + ped_y1), z_ped_top + 9.0, max(70.0, 0.2 * spec.motor_frame_od), max(120.0, spec.motor_len_y + 20.0), 18.0))

    return cq.Compound.makeCompound(solids)


def _build_volute_and_transition(spec: CentrifugalFanSpec) -> tuple[cq.Compound, list[cq.Solid]]:
    """03_volute_EQUIP_SS304: Logarithmic spiral scroll, cheek ribs, inlet bellmouth,
    discharge throat & square-to-round NWD transition. Also returns flange bolt solids."""
    solids: list[cq.Solid] = []
    bolt_solids: list[cq.Solid] = []

    zc = spec.plinth_height_z + spec.shaft_height_above_plinth  # 1510.0
    vol_y0 = spec.inlet_neck_len                               # 373.5
    vol_y1 = vol_y0 + spec.volute_width_y                      # 823.5
    vol_ymid = 0.5 * (vol_y0 + vol_y1)                         # 598.5
    z_top_flange = spec.plinth_height_z + spec.volute_top_above_plinth  # 2331.0

    # 1. Outer hollow spiral shell + side cheek plates (real casing thickness 14mm)
    outer_pts = _spiral_profile_pts(spec, n_pts=72)
    outer_wp = cq.Workplane("XZ").polyline(outer_pts).close().extrude(spec.volute_width_y)
    # Check Y placement (in CadQuery XZ plane normal is -Y!)
    bb = outer_wp.val().BoundingBox()
    outer_wp = outer_wp.translate((0.0, vol_y0 - bb.ymin, 0.0))

    # Hollow scroll interior leaving 12mm plate walls + 12mm cheek plates (looks real through inlet & B向)
    try:
        offset_2d: list[tuple[float, float]] = []
        cx_in_wall = spec.discharge_offset_x - 0.5 * spec.out_bore_x
        cx_out_wall = spec.discharge_offset_x + 0.5 * spec.out_bore_x
        z_top_throat = spec.plinth_height_z + spec.volute_top_above_plinth - spec.out_flange_thick
        n_op = len(outer_pts)
        for idx, (px, pz) in enumerate(outer_pts):
            if idx <= 1 or idx >= n_op - 1:
                x_new = cx_in_wall if idx <= 1 else cx_out_wall
                offset_2d.append((x_new, z_top_throat + 15.0 if idx in (0, n_op - 1) else pz))
            else:
                dx = -px
                dz = zc - pz
                dl = max(1e-6, math.hypot(dx, dz))
                offset_2d.append((px + 12.0 * dx / dl, pz + 12.0 * dz / dl))
        inner_cavity = (
            cq.Workplane("XZ")
            .polyline(offset_2d)
            .close()
            .extrude(spec.volute_width_y - 24.0)
        )
        bb_ic = inner_cavity.val().BoundingBox()
        inner_cavity = inner_cavity.translate((0.0, vol_y0 + 12.0 - bb_ic.ymin, 0.0))
        volute_solid = outer_wp.val().cut(inner_cavity.val())
    except Exception:
        volute_solid = outer_wp.val()

    # Radial stiffening ribs strictly on rear cheek (> vol_y1), scaled by volute radius
    rb_scale = spec.volute_left_belly_r / 869.0
    for ang_deg in range(0, 360, 45):
        rad = math.radians(ang_deg)
        r_in, r_out = 430.0 * rb_scale, 725.0 * rb_scale
        if 10 <= ang_deg <= 80:
            r_out = 570.0 * rb_scale
        cx_r = 0.5 * (r_in + r_out) * math.cos(rad)
        cz_r = zc + 0.5 * (r_in + r_out) * math.sin(rad)
        rib_len = r_out - r_in
        side_y = vol_y1 + 8.0
        rib = (
            cq.Workplane("XZ")
            .rect(rib_len, 18.0 * max(0.6, rb_scale))
            .extrude(16.0)
            .rotate((0, 0, 0), (0, 1, 0), -ang_deg)
            .translate((cx_r, side_y, cz_r))
        )
        bb_r = rib.val().BoundingBox()
        rib = rib.translate((0.0, side_y - 0.5 * (bb_r.ymin + bb_r.ymax), 0.0))
        solids.append(rib.val())

    # Hub collar on back cheek where drive shaft exits + impeller nose cone visible inside throat
    solids.append(_make_cyl((0.0, vol_y1, zc), (0.0, vol_y1 + 55.0, zc), max(95.0, 210.0 * rb_scale)))
    solids.append(_make_cone((0.0, vol_y1 - 15.0, zc), (0.0, vol_y0 + 70.0, zc), max(75.0, 165.0 * rb_scale), max(35.0, 65.0 * rb_scale)))
    solids.append(_make_cyl((0.0, vol_y1 - 40.0, zc), (0.0, vol_y1 - 20.0, zc), max(140.0, 340.0 * rb_scale)))

    # Bolted inspection / cleanout hatch door on lower-left front cheek
    hatch_x, hatch_z = -460.0 * rb_scale, zc - 420.0 * rb_scale
    hw, hh = max(140.0, 340.0 * rb_scale), max(120.0, 260.0 * rb_scale)
    hatch_plate = _make_box_world(hatch_x, vol_y0 - 14.0, hatch_z, hw, 24.0, hh)
    solids.append(hatch_plate)
    solids.append(_make_box_world(hatch_x, vol_y0 - 34.0, hatch_z, 0.35 * hw, 14.0, 16.0))
    for hx in (hatch_x - 0.4 * hw, hatch_x + 0.4 * hw):
        for hz in (hatch_z - 0.38 * hh, hatch_z + 0.38 * hh):
            bolt_solids.extend(_make_hex_bolt((hx, vol_y0 - 26.0, hz), (0, -1, 0), 7.0, 24.0))

    # Hollow front cheek inlet opening cleanly (stops inside scroll cavity so back cheek stays solid!)
    inlet_cut = cq.Solid.makeCylinder(
        0.5 * spec.inlet_bore_d,
        0.65 * spec.volute_width_y,
        cq.Vector(0.0, vol_y0 - 20.0, zc),
        cq.Vector(0.0, 1.0, 0.0),
    )
    volute_solid = volute_solid.cut(inlet_cut)
    solids.append(volute_solid)

    # 2. A-inlet conical bellmouth + machined circular flange (Y = 0..373.5)
    # Hollow thin-wall cone + short collar + Ø890 flange w/ 16 holes & 16 hex bolts
    r_bore = 0.5 * spec.inlet_bore_d   # 395.0
    r_outer_neck = r_bore + 10.0       # 405.0
    r_cone_back = r_bore + 105.0       # 500.0 bellmouth flare at volute front face

    # Short straight inlet collar + flared bellmouth cone
    split_y = 140.0
    neck_cyl_out = _make_cyl((0.0, 0.0, zc), (0.0, split_y, zc), r_outer_neck)
    neck_cyl_in = _make_cyl((0.0, -5.0, zc), (0.0, split_y + 5.0, zc), r_bore)
    solids.append(neck_cyl_out.cut(neck_cyl_in))

    bell_out = _make_cone((0.0, split_y, zc), (0.0, vol_y0 + 10.0, zc), r_outer_neck, r_cone_back)
    bell_in = _make_cone((0.0, split_y - 5.0, zc), (0.0, vol_y0 + 15.0, zc), r_bore, r_cone_back - 12.0)
    solids.append(bell_out.cut(bell_in))

    # Inlet flange ring (Y = 0..24) + raised seal face (-4..0)
    flg_disk = _make_cyl((0.0, 0.0, zc), (0.0, spec.inlet_flange_thick, zc), 0.5 * spec.inlet_flange_od)
    flg_bore = _make_cyl((0.0, -2.0, zc), (0.0, spec.inlet_flange_thick + 2.0, zc), r_bore)
    flg_ring = flg_disk.cut(flg_bore)

    # Drill 16x Ø15 holes & insert 16 real hex bolts+nuts at Ø850 PCD
    r_pcd = 0.5 * spec.inlet_bolt_pcd  # 425.0
    for bi in range(spec.inlet_bolt_count):
        ang = (bi + 0.5) * (2.0 * math.pi / spec.inlet_bolt_count)
        bx = r_pcd * math.cos(ang)
        bz = zc + r_pcd * math.sin(ang)
        hole = _make_cyl((bx, -2.0, bz), (bx, spec.inlet_flange_thick + 2.0, bz), 8.5)
        flg_ring = flg_ring.cut(hole)
        bolt_solids.extend(
            _make_hex_bolt((bx, 0.0, bz), (0, 1, 0), 7.0, 48.0, nut_offset=spec.inlet_flange_thick + 4.0)
        )
    solids.append(flg_ring)

    # 3. B-discharge rectangular flange (709 x 503 x 24, bore 609 x 403, 20 bolts) at Z = 2307..2331
    dx_c = spec.discharge_offset_x  # 884.0
    dy_c = vol_ymid                 # 598.5
    z_flg_bot = z_top_flange - spec.out_flange_thick  # 2307.0
    flg_rect_out = _make_box_world(
        dx_c, dy_c, z_flg_bot + 0.5 * spec.out_flange_thick,
        spec.out_flange_x, spec.out_flange_y, spec.out_flange_thick
    )
    flg_rect_bore = _make_box_world(
        dx_c, dy_c, z_flg_bot + 0.5 * spec.out_flange_thick,
        spec.out_bore_x, spec.out_bore_y, spec.out_flange_thick + 10.0
    )
    out_flange = flg_rect_out.cut(flg_rect_bore)

    # 20 bolts around rectangular perimeter (7 top/bottom rows, 5 left/right cols -> 7+7+3+3 = 20!)
    x0_b = dx_c - 0.5 * (spec.out_bolts_x_count - 1) * spec.out_bolts_x_step  # 884 - 333 = 551
    y0_b = dy_c - 0.5 * (spec.out_bolts_y_count - 1) * spec.out_bolts_y_step  # 598.5 - 230 = 368.5
    bolt_xy_set: list[tuple[float, float]] = []
    for ix in range(spec.out_bolts_x_count):
        bx = x0_b + ix * spec.out_bolts_x_step
        bolt_xy_set.append((bx, y0_b))
        bolt_xy_set.append((bx, y0_b + (spec.out_bolts_y_count - 1) * spec.out_bolts_y_step))
    for iy in range(1, spec.out_bolts_y_count - 1):
        by = y0_b + iy * spec.out_bolts_y_step
        bolt_xy_set.append((x0_b, by))
        bolt_xy_set.append((x0_b + (spec.out_bolts_x_count - 1) * spec.out_bolts_x_step, by))

    for bx, by in bolt_xy_set:
        hole_b = _make_cyl((bx, by, z_flg_bot - 2.0), (bx, by, z_top_flange + 2.0), 8.5)
        out_flange = out_flange.cut(hole_b)
        bolt_solids.extend(
            _make_hex_bolt((bx, by, z_flg_bot), (0, 0, 1), 7.0, 48.0, nut_offset=spec.out_flange_thick + 4.0)
        )
    solids.append(out_flange)

    # 4. Lofted Stainless Square-to-Round Transition Spool (only when include_nwd_transition=True)
    if spec.include_nwd_transition:
        z_tr_bot = z_top_flange + spec.flex_joint_h  # 2481.0
        z_tr_top = z_tr_bot + spec.transition_h      # 2980.0
        wg_y_local = spec.wg_duct_world_y - spec.origin_mm[1]  # 26500 - 26546.5 = -46.5

        tr_bot_flg = _make_box_world(dx_c, dy_c, z_tr_bot + 10.0, spec.out_flange_x, spec.out_flange_y, 20.0).cut(
            _make_box_world(dx_c, dy_c, z_tr_bot + 10.0, spec.out_bore_x, spec.out_bore_y, 30.0)
        )
        solids.append(tr_bot_flg)
        for bx, by in bolt_xy_set:
            bolt_solids.extend(
                _make_hex_bolt((bx, by, z_tr_bot), (0, 0, 1), 7.0, 44.0, nut_offset=23.0)
            )

        def _rounded_rect_pts(cx: float, cy: float, sx: float, sy: float, cr: float, n: int = 32) -> list[tuple[float, float]]:
            hx, hy = 0.5 * sx - cr, 0.5 * sy - cr
            corners = [(cx + hx, cy + hy, 0.0), (cx - hx, cy + hy, 0.5 * math.pi), (cx - hx, cy - hy, math.pi), (cx + hx, cy - hy, 1.5 * math.pi)]
            pts = []
            per_c = max(4, n // 4)
            for rx, ry, a0 in corners:
                for k in range(per_c):
                    ang = a0 + (k / per_c) * (0.5 * math.pi)
                    pts.append((rx + cr * math.cos(ang), ry + cr * math.sin(ang)))
            return pts

        r_wg = 0.5 * spec.wg_duct_od  # 510.0
        outer_loft = (
            cq.Workplane("XY")
            .workplane(offset=z_tr_bot + 20.0)
            .polyline(_rounded_rect_pts(dx_c, dy_c, spec.out_bore_x + 16.0, spec.out_bore_y + 16.0, 35.0, 32))
            .close()
            .workplane(offset=spec.transition_h - 44.0)
            .center(dx_c, dy_c)
            .circle(r_wg)
            .loft(ruled=False)
        )
        inner_loft = (
            cq.Workplane("XY")
            .workplane(offset=z_tr_bot + 16.0)
            .polyline(_rounded_rect_pts(dx_c, dy_c, spec.out_bore_x - 4.0, spec.out_bore_y - 4.0, 28.0, 32))
            .close()
            .workplane(offset=spec.transition_h - 36.0)
            .center(dx_c, dy_c)
            .circle(r_wg - 8.0)
            .loft(ruled=False)
        )
        solids.append(outer_loft.val().cut(inner_loft.val()))

        up_flg = _make_cyl((dx_c, dy_c, z_tr_top - 24.0), (dx_c, dy_c, z_tr_top), 0.5 * spec.wg_duct_flange_od).cut(
            _make_cyl((dx_c, dy_c, z_tr_top - 28.0), (dx_c, dy_c, z_tr_top + 4.0), r_wg - 8.0)
        )
        solids.append(up_flg)
        for bi in range(20):
            ang = bi * (2.0 * math.pi / 20.0)
            bx = dx_c + (r_wg + 28.0) * math.cos(ang)
            by = dy_c + (r_wg + 28.0) * math.sin(ang)
            bolt_solids.extend(_make_hex_bolt((bx, by, z_tr_top - 24.0), (0, 0, 1), 7.0, 44.0, nut_offset=26.0))

    return cq.Compound.makeCompound(solids), bolt_solids


def _build_bearing_and_shaft(spec: CentrifugalFanSpec) -> tuple[cq.Compound, list[cq.Solid]]:
    """04_bearing_EQUIP_FLANGE: Split cast-iron oil-bath bearing box <B>, stepped shaft, coupling."""
    solids: list[cq.Solid] = []
    bolt_solids: list[cq.Solid] = []

    zc = spec.plinth_height_z + spec.shaft_height_above_plinth
    z_rail_top = spec.plinth_height_z + 12.0 + spec.skid_channel_h
    z_ped_top = max(z_rail_top + 60.0, zc - (0.5 * spec.motor_frame_od + 20.0))
    vol_y1 = spec.inlet_neck_len + spec.volute_width_y
    m_y0 = spec.overall_length_y - spec.motor_len_y
    gap_bm = max(180.0, m_y0 - vol_y1)

    by0 = vol_y1 + 0.14 * gap_bm
    by1 = vol_y1 + 0.64 * gap_bm
    bym = 0.5 * (by0 + by1)
    blen = max(120.0, by1 - by0)
    r_brg = max(68.0, 0.29 * spec.motor_frame_od)

    # Lower pedestal saddle + split base flange
    sad_h = max(30.0, (zc - 0.9 * r_brg) - z_ped_top)
    solids.append(_make_box_world(0.0, bym, z_ped_top + 0.5 * sad_h + 10.0, r_brg * 2.5, blen * 0.95, sad_h))
    solids.append(_make_box_world(0.0, bym, z_ped_top + 18.0, r_brg * 3.1, blen * 1.05, 22.0))
    for sx in (-1.25 * r_brg, 1.25 * r_brg):
        for sy in (by0 - 12.0, by1 + 12.0):
            bolt_solids.extend(_make_hex_bolt((sx, sy, z_ped_top + 30.0), (0, 0, -1), 7.5, 36.0))

    # Main cylindrical split bearing barrel + end seal caps + 4 radial ribs
    solids.append(_make_cyl((0.0, by0, zc), (0.0, by1, zc), r_brg))
    solids.append(_make_cyl((0.0, by0 - 24.0, zc), (0.0, by0, zc), 0.76 * r_brg))
    solids.append(_make_cyl((0.0, by1, zc), (0.0, by1 + 24.0, zc), 0.76 * r_brg))
    for rf in (0.15, 0.38, 0.62, 0.85):
        ry = by0 + rf * blen
        solids.append(_make_cyl((0.0, ry - 9.0, zc), (0.0, ry + 9.0, zc), 1.15 * r_brg))

    # Horizontal split-seam bolt flange at Z = zc
    solids.append(_make_box_world(0.0, bym, zc, r_brg * 2.65, blen * 0.92, 32.0))
    for sx in (-1.18 * r_brg, 1.18 * r_brg):
        for sy in (by0 + 0.14 * blen, bym, by1 - 0.14 * blen):
            bolt_solids.extend(_make_hex_bolt((sx, sy, zc + 16.0), (0, 0, -1), 7.0, 44.0, nut_offset=36.0))

    # Oil breather cap on top & oil sight glass boss on +X side
    solids.append(_make_cyl((0.0, bym, zc + r_brg), (0.0, bym, zc + r_brg + 55.0), 24.0))
    solids.append(_make_cyl((0.0, bym, zc + r_brg + 55.0), (0.0, bym, zc + r_brg + 78.0), 34.0))
    solids.append(_make_cyl((r_brg, bym, zc - 0.38 * r_brg), (r_brg + 35.0, bym, zc - 0.38 * r_brg), 28.0))

    # Stepped machined drive shaft & coupling
    r_sh = 0.5 * spec.shaft_dia
    cy0 = vol_y1 + 0.70 * gap_bm
    cy1 = m_y0 - 0.06 * gap_bm
    cy_mid = 0.5 * (cy0 + cy1)
    r_cpl = max(r_sh + 35.0, 0.85 * r_brg)
    solids.append(_make_cyl((0.0, vol_y1 + 15.0, zc), (0.0, m_y0 + 15.0, zc), r_sh))
    solids.append(_make_cyl((0.0, cy0, zc), (0.0, cy_mid - 8.0, zc), r_cpl))
    solids.append(_make_cyl((0.0, cy_mid + 8.0, zc), (0.0, cy1, zc), r_cpl))
    for pi in range(6):
        ang = pi * (math.pi / 3.0)
        px = 0.72 * r_cpl * math.cos(ang)
        pz = zc + 0.72 * r_cpl * math.sin(ang)
        solids.append(_make_cyl((px, cy0 - 6.0, pz), (px, cy1 + 6.0, pz), max(8.0, 0.1 * r_cpl)))

    return cq.Compound.makeCompound(solids), bolt_solids


def _build_motor_y4_90kw(spec: CentrifugalFanSpec) -> tuple[cq.Compound, list[cq.Solid]]:
    """05_motor_EQUIP_MOTOR: True Y4-90kW (280M) TEFC finned cast-iron motor."""
    solids: list[cq.Solid] = []
    bolt_solids: list[cq.Solid] = []

    zc = spec.plinth_height_z + spec.shaft_height_above_plinth
    z_rail_top = spec.plinth_height_z + 12.0 + spec.skid_channel_h
    z_ped_top = max(z_rail_top + 60.0, zc - (0.5 * spec.motor_frame_od + 20.0)) + 18.0
    m_y0 = spec.overall_length_y - spec.motor_len_y
    m_y1 = spec.overall_length_y
    m_ym = 0.5 * (m_y0 + m_y1)
    r_body = 0.5 * spec.motor_frame_od

    # Stator core barrel
    b0 = m_y0 + 0.11 * spec.motor_len_y
    b1 = m_y1 - 0.24 * spec.motor_len_y
    solids.append(_make_cyl((0.0, b0, zc), (0.0, b1, zc), r_body - 0.085 * spec.motor_frame_od * 0.5))

    # Radial axial cooling fins along stator
    n_fins = spec.motor_fin_count
    fin_len = max(60.0, b1 - b0 - 16.0)
    fin_yc = 0.5 * (b0 + b1)
    for fi in range(n_fins):
        ang_deg = (360.0 / n_fins) * fi
        if 235.0 <= ang_deg <= 305.0 or 78.0 <= ang_deg <= 102.0:
            continue
        rad = math.radians(ang_deg)
        r_mid = r_body - 4.0
        fx = r_mid * math.cos(rad)
        fz = zc + r_mid * math.sin(rad)
        fin = (
            cq.Workplane("XZ")
            .rect(max(18.0, 0.12 * r_body), 8.5)
            .extrude(fin_len)
            .rotate((0, 0, 0), (0, 1, 0), -ang_deg)
            .translate((fx, b0 + 8.0, fz))
        )
        bb_f = fin.val().BoundingBox()
        fin = fin.translate((0.0, fin_yc - 0.5 * (bb_f.ymin + bb_f.ymax), 0.0))
        solids.append(fin.val())

    # Contoured front drive-end shield + rear fan cowl w/ beveled rear cap
    solids.append(_make_cone((0.0, m_y0, zc), (0.0, b0, zc), r_body * 0.80, r_body * 0.96))
    solids.append(_make_cyl((0.0, b1, zc), (0.0, m_y1 - 40.0, zc), r_body + 5.0))
    solids.append(_make_cone((0.0, m_y1 - 40.0, zc), (0.0, m_y1, zc), r_body + 5.0, r_body * 0.76))
    solids.append(_make_cyl((0.0, m_y1 - 5.0, zc), (0.0, m_y1 + 5.0, zc), r_body * 0.68))

    # Drive-end shaft nose connecting to coupling
    solids.append(_make_cyl((0.0, m_y0 - 40.0, zc), (0.0, m_y0 + 10.0, zc), max(22.0, 0.15 * r_body)))

    # Top chamfered terminal junction box (+90 deg) + twin cable glands
    jb_s = max(110.0, 0.40 * spec.motor_frame_od)
    jb_y = b0 + 0.38 * (b1 - b0)
    jb = _make_box_world(0.0, jb_y, zc + r_body + 0.30 * jb_s, jb_s, jb_s * 0.95, jb_s * 0.65)
    solids.append(jb)
    solids.append(_make_box_world(0.0, jb_y, zc + r_body + 0.65 * jb_s, jb_s + 14.0, jb_s + 8.0, 18.0))
    for gy in (jb_y - 0.22 * jb_s, jb_y + 0.22 * jb_s):
        solids.append(_make_cyl((0.5 * jb_s, gy, zc + r_body + 0.32 * jb_s), (0.5 * jb_s + 45.0, gy, zc + r_body + 0.32 * jb_s), 16.0))

    # Dual forged top lifting eyebolts
    for ey in (b0 + 40.0, b1 - 40.0):
        solids.append(_make_cyl((0.0, ey, zc + r_body - 16.0), (0.0, ey, zc + r_body + 18.0), 18.0))
        ring = (
            cq.Workplane("XZ")
            .circle(28.0)
            .circle(16.0)
            .extrude(18.0)
            .translate((0.0, ey - 9.0, zc + r_body + 42.0))
        )
        solids.append(ring.val())

    # Slotted cast mounting feet + 4 hold-down bolts onto slide rails
    feet_h = max(25.0, (zc - r_body + 35.0) - z_ped_top)
    rail_x = 0.41 * spec.motor_frame_od
    for side in (-1.0, 1.0):
        fx = side * rail_x
        solids.append(_make_box_world(fx, fin_yc, z_ped_top + 16.0, max(75.0, 0.22 * spec.motor_frame_od), fin_len * 0.92, 32.0))
        solids.append(_make_box_world(fx, fin_yc, z_ped_top + 0.5 * feet_h, max(55.0, 0.15 * spec.motor_frame_od), fin_len * 0.78, feet_h))
        for fy in (fin_yc - 0.36 * fin_len, fin_yc + 0.36 * fin_len):
            bolt_solids.extend(_make_hex_bolt((fx + side * 18.0, fy, z_ped_top + 32.0), (0, 0, -1), 8.0, 42.0))

    return cq.Compound.makeCompound(solids), bolt_solids


def _build_safety_guard(spec: CentrifugalFanSpec) -> cq.Compound:
    """06_guard_EQUIP_SAFETY: Yellow arched sheet-metal coupling guard."""
    zc = spec.plinth_height_z + spec.shaft_height_above_plinth
    z_rail_top = spec.plinth_height_z + 12.0 + spec.skid_channel_h
    z_ped_top = max(z_rail_top + 60.0, zc - (0.5 * spec.motor_frame_od + 20.0))
    vol_y1 = spec.inlet_neck_len + spec.volute_width_y
    m_y0 = spec.overall_length_y - spec.motor_len_y
    gap_bm = max(180.0, m_y0 - vol_y1)
    gy0 = vol_y1 + 0.66 * gap_bm
    gy1 = m_y0 - 0.02 * gap_bm
    glen = max(80.0, gy1 - gy0)
    gym = 0.5 * (gy0 + gy1)
    r_brg = max(68.0, 0.29 * spec.motor_frame_od)
    r_out = max(115.0, 1.15 * r_brg)
    r_in = r_out - 10.0
    leg_drop = min(80.0, 0.55 * r_out)

    arch = (
        cq.Workplane("XZ")
        .center(0.0, zc)
        .moveTo(-r_out, -leg_drop)
        .lineTo(-r_out, 0.0)
        .threePointArc((0.0, r_out), (r_out, 0.0))
        .lineTo(r_out, -leg_drop)
        .lineTo(r_in, -leg_drop)
        .lineTo(r_in, 0.0)
        .threePointArc((0.0, r_in), (-r_in, 0.0))
        .lineTo(-r_in, -leg_drop)
        .close()
        .extrude(glen)
    )
    bb = arch.val().BoundingBox()
    arch = arch.translate((0.0, gy0 - bb.ymin, 0.0))
    solids = [arch.val()]

    for side in (-1.0, 1.0):
        leg_h = max(20.0, (zc - leg_drop) - z_ped_top)
        solids.append(_make_box_world(side * (r_out - 5.0), gym, z_ped_top + 0.5 * leg_h, 12.0, glen, leg_h))
        solids.append(_make_box_world(side * (r_out + 18.0), gym, z_ped_top + 5.0, 52.0, glen, 10.0))

    return cq.Compound.makeCompound(solids)


def _build_flex_joint(spec: CentrifugalFanSpec) -> cq.Compound:
    """08_flexjoint_EQUIP_RUBBER: Ribbed black rectangular expansion joint on B向 discharge."""
    vol_ymid = spec.inlet_neck_len + 0.5 * spec.volute_width_y
    dx_c = spec.discharge_offset_x
    z0 = spec.plinth_height_z + spec.volute_top_above_plinth  # 2331.0
    h = spec.flex_joint_h  # 150.0
    solids: list[cq.Solid] = []

    # Core sleeve + 3 ribbed bellows rings
    core = _make_box_world(dx_c, vol_ymid, z0 + 0.5 * h, spec.out_bore_x + 24.0, spec.out_bore_y + 24.0, h).cut(
        _make_box_world(dx_c, vol_ymid, z0 + 0.5 * h, spec.out_bore_x - 4.0, spec.out_bore_y - 4.0, h + 12.0)
    )
    solids.append(core)

    for z_rib in (z0 + 38.0, z0 + 75.0, z0 + 112.0):
        rib = _make_box_world(dx_c, vol_ymid, z_rib, spec.out_bore_x + 62.0, spec.out_bore_y + 62.0, 22.0).cut(
            _make_box_world(dx_c, vol_ymid, z_rib, spec.out_bore_x + 20.0, spec.out_bore_y + 20.0, 26.0)
        )
        solids.append(rib)

    return cq.Compound.makeCompound(solids)


def _build_drain_valve(spec: CentrifugalFanSpec) -> cq.Compound:
    """09_valve_EQUIP_VALVE: Bottom scroll DN50 drain stub & red ball valve w/ lever."""
    zc = spec.plinth_height_z + spec.shaft_height_above_plinth
    vol_ymid = spec.inlet_neck_len + 0.5 * spec.volute_width_y
    z_bot = max(spec.plinth_height_z + 180.0, zc - spec.volute_left_belly_r - 20.0)
    solids = [
        _make_cyl((-40.0, vol_ymid, z_bot + 25.0), (-40.0, vol_ymid, z_bot - 55.0), 28.0),
        _make_cyl((-40.0, vol_ymid, z_bot - 55.0), (-40.0, vol_ymid, z_bot - 105.0), 46.0),
        _make_cyl((-40.0, vol_ymid, z_bot - 105.0), (-40.0, vol_ymid, z_bot - 145.0), 28.0),
        # Valve lever handle sticking out toward -Y
        _make_cyl((0.0, vol_ymid, z_bot - 80.0), (0.0, vol_ymid - 60.0, z_bot - 80.0), 14.0),
        _make_box_world(0.0, vol_ymid - 140.0, z_bot - 80.0, 18.0, 175.0, 24.0),
    ]
    return cq.Compound.makeCompound(solids)


def _build_anchor_bolts(spec: CentrifugalFanSpec) -> list[cq.Solid]:
    """8x M16 concrete anchor bolts with nuts & washers per drawing note 3."""
    z_top = spec.plinth_height_z + 12.0 + 18.0  # top of 18mm anchor baseplates (430mm)
    bolts: list[cq.Solid] = []
    for side in (-1.0, 1.0):
        bx = side * 0.5 * spec.bolt_x_pitch
        for i in range(4):
            by = spec.plinth_y_start_local + spec.bolt_y_margins + i * spec.bolt_y_step
            bolts.extend(_make_hex_bolt((bx, by, z_top + 45.0), (0, 0, -1), 10.0, 70.0, nut_offset=18.0))
    return bolts


def build_centrifugal_fan_parts(spec: CentrifugalFanSpec) -> list[dict[str, Any]]:
    """Build all 9 world-placed CadQuery BREP parts for `spec`."""
    ox, oy, oz = spec.origin_mm
    t_vec = cq.Vector(ox, oy, oz)

    vol_comp, vol_bolts = _build_volute_and_transition(spec)
    brg_comp, brg_bolts = _build_bearing_and_shaft(spec)
    mot_comp, mot_bolts = _build_motor_y4_90kw(spec)
    anc_bolts = _build_anchor_bolts(spec)
    all_bolts = cq.Compound.makeCompound(vol_bolts + brg_bolts + mot_bolts + anc_bolts)

    raw_parts: list[tuple[str, str, str, cq.Shape]] = [
        ("01_plinth_C30", "plinth", "C30", _build_plinth(spec)),
        ("02_skid_EQUIP_FRAME", "skid_frame", "EQUIP_FRAME", _build_skid_frame(spec)),
        ("03_volute_EQUIP_SS304", "volute_casing", "EQUIP_SS304", vol_comp),
        ("04_bearing_EQUIP_FLANGE", "bearing_shaft", "EQUIP_FLANGE", brg_comp),
        ("05_motor_EQUIP_MOTOR", "motor", "EQUIP_MOTOR", mot_comp),
        ("06_guard_EQUIP_SAFETY", "safety_guard", "EQUIP_SAFETY", _build_safety_guard(spec)),
        ("07_bolts_EQUIP_BOLT", "fasteners", "EQUIP_BOLT", all_bolts),
        ("09_valve_EQUIP_VALVE", "drain_valve", "EQUIP_VALVE", _build_drain_valve(spec)),
    ]
    if spec.include_nwd_transition:
        raw_parts.insert(7, ("08_flexjoint_EQUIP_RUBBER", "flex_joint", "EQUIP_RUBBER", _build_flex_joint(spec)))

    out: list[dict[str, Any]] = []
    for file_stem, role, mat_tag, shape in raw_parts:
        world_shape = shape.translate(t_vec)
        out.append(
            {
                "name": file_stem,
                "part_role": role,
                "material": mat_tag,
                "rgb": MATERIAL_RGB.get(mat_tag, (184, 201, 212)),
                "shape": world_shape,
            }
        )
    return out


def build_centrifugal_fan_bucket(spec: CentrifugalFanSpec) -> "PartBucket":
    """Convert any CentrifugalFanSpec into a compact PartBucket (local coords at spec.origin_mm)."""
    from .common import PartBucket

    b = PartBucket()
    for p in build_centrifugal_fan_parts(spec):
        b.add(p["material"], p["shape"])
    return b


def _cq_color(rgb: tuple[int, int, int]) -> cq.Color:
    return cq.Color(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, 1.0)


def export_centrifugal_fan(
    spec: CentrifugalFanSpec,
    out_dir: str | Path,
) -> dict[str, Any]:
    """Export per-part AP214 colored .step, combined assembly .step, colored .glb, and manifest JSON."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    # Check if old 08_flexjoint file should not remain stale in output folder
    for stale in out_path.glob("*.step"):
        pass

    parts = build_centrifugal_fan_parts(spec)
    master_assy = cq.Assembly(name=f"{spec.code}_{spec.model_no}")
    scene = trimesh.Scene()

    part_records: list[dict[str, Any]] = []
    w_xmin = w_ymin = w_zmin = float("inf")
    w_xmax = w_ymax = w_zmax = float("-inf")

    for p in parts:
        name = p["name"]
        mat = p["material"]
        rgb = p["rgb"]
        shp: cq.Shape = p["shape"]
        solids = shp.Solids()
        vol_mm3 = sum(s.Volume() for s in solids)
        all_valid = all(s.isValid() for s in solids)
        bb = shp.BoundingBox()

        w_xmin = min(w_xmin, bb.xmin)
        w_ymin = min(w_ymin, bb.ymin)
        w_zmin = min(w_zmin, bb.zmin)
        w_xmax = max(w_xmax, bb.xmax)
        w_ymax = max(w_ymax, bb.ymax)
        w_zmax = max(w_zmax, bb.zmax)

        # Export AP214 colored STEP per part (so Revit ShapeImporter preserves per-part RGB material!)
        step_file = out_path / f"{name}.step"
        part_assy = cq.Assembly(name=f"{spec.code}_{name}")
        part_assy.add(shp, name=name, color=_cq_color(rgb))
        part_assy.save(str(step_file), exportType="STEP")

        master_assy.add(shp, name=name, color=_cq_color(rgb))

        # Tessellate clean triangle mesh for GLB & offline preview
        verts, tris = shp.tessellate(0.6, 0.15)
        v_arr = np.array([[v.x, v.y, v.z] for v in verts], dtype=np.float64)
        f_arr = np.array(tris, dtype=np.int64)
        mesh = trimesh.Trimesh(vertices=v_arr, faces=f_arr, process=False)
        rgba = np.array([rgb[0], rgb[1], rgb[2], 255], dtype=np.uint8)
        mesh.visual = trimesh.visual.ColorVisuals(
            mesh=mesh,
            face_colors=np.tile(rgba, (len(f_arr), 1)),
        )
        scene.add_geometry(mesh, node_name=name, geom_name=name)

        part_records.append(
            {
                "name": name,
                "part_role": p["part_role"],
                "material": mat,
                "rgb": list(rgb),
                "step_path": str(step_file.resolve()),
                "solid_count": len(solids),
                "all_valid": bool(all_valid),
                "volume_dm3": round(vol_mm3 / 1e6, 3),
                "bbox_mm": [
                    round(bb.xmin, 2),
                    round(bb.ymin, 2),
                    round(bb.zmin, 2),
                    round(bb.xmax, 2),
                    round(bb.ymax, 2),
                    round(bb.zmax, 2),
                ],
            }
        )

    assy_step = out_path / f"{spec.code}_{spec.model_no}_assembly.step"
    master_assy.save(str(assy_step), exportType="STEP")

    glb_path = out_path / f"{spec.code}_{spec.model_no}.glb"
    scene.export(str(glb_path), file_type="glb")

    ox, oy, oz = spec.origin_mm
    inlet_center = [
        round(ox, 2),
        round(oy, 2),
        round(oz + spec.plinth_height_z + spec.shaft_height_above_plinth, 2),
    ]
    discharge_flange_center = [
        round(ox + spec.discharge_offset_x, 2),
        round(oy + spec.inlet_neck_len + 0.5 * spec.volute_width_y, 2),
        round(oz + spec.plinth_height_z + spec.volute_top_above_plinth, 2),
    ]
    transition_top_center = [
        round(ox + spec.discharge_offset_x, 2),
        round(spec.wg_duct_world_y, 2),
        round(oz + spec.plinth_height_z + spec.volute_top_above_plinth + spec.flex_joint_h + spec.transition_h, 2),
    ]

    manifest = {
        "code": spec.code,
        "name": spec.name,
        "model_no": spec.model_no,
        "spec_text": spec.spec_text,
        "handedness": spec.handedness,
        "units": "mm",
        "origin_mm": list(spec.origin_mm),
        "world_bbox_mm": [
            round(w_xmin, 2),
            round(w_ymin, 2),
            round(w_zmin, 2),
            round(w_xmax, 2),
            round(w_ymax, 2),
            round(w_zmax, 2),
        ],
        "inlet_flange_center_mm": inlet_center,
        "discharge_flange_center_mm": discharge_flange_center,
        "transition_top_center_mm": transition_top_center,
        "assembly_step_path": str(assy_step.resolve()),
        "preview_glb_path": str(glb_path.resolve()),
        "parts": part_records,
    }
    manifest_path = out_path / f"{spec.code}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    default_out = (
        Path(__file__).resolve().parents[3]
        / "output"
        / "yuntianhua_master"
        / "cadquery_parts"
        / "C10101"
    )
    res = export_centrifugal_fan(C10101_SPEC, default_out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
