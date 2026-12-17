"""CadQuery SolidWorks-grade builders for Vessels, Reactors, Scrubbers, Dosing Skids & Axial Fans."""

from __future__ import annotations

import math

import cadquery as cq

from .common import (
    PartBucket,
    box_at,
    box_z,
    cone_pts,
    cyl_pts,
    dished_head,
    hex_bolt,
    rect_frustum,
    ring_pts,
)


def build_vertical_vessel(
    radius_mm: float,
    cyl_h_mm: float,
    z_skirt_bot_mm: float,
    plinth_h_mm: float,
    mat_tag: str = "EQUIP_SS304",
    embed_plate_size: float = 300.0,
    elevated_steel_frame_h: float = 0.0,
    manway_deg: float = 180.0,
    with_ladder_and_rail: bool = False,
) -> PartBucket:
    """Vertical pressure/storage tank with dished heads, manway, tubular legs & civil plinth or steel frame.
    Local origin: (X=0, Y=0, Z=0 at slab/ground datum).
    """
    b = PartBucket()
    head_h = max(240.0, radius_mm * 0.45)

    if elevated_steel_frame_h > 40.0:
        # Elevated (e.g., V10114 @ +92.4m over +86.4m floor): H-steel support frame from z=0 to z_frame_top
        z_bot = elevated_steel_frame_h
        b.add_steel_support_frame(0.0, 0.0, 0.0, z_bot, radius_mm * 1.9, radius_mm * 1.9, col_sz=180.0)
        z_head_seam = z_bot + head_h + 260.0
        for ang_d in (45.0, 135.0, 225.0, 315.0):
            rad = math.radians(ang_d)
            lx = (radius_mm * 0.85) * math.cos(rad)
            ly = (radius_mm * 0.85) * math.sin(rad)
            b.add("EQUIP_FRAME", box_z(lx, ly, z_bot, z_head_seam + 220.0, 130.0, 130.0, yaw_deg=ang_d))
    else:
        leg_r = radius_mm * 0.88
        if plinth_h_mm > 1.0:
            # Civil concrete plinth (+100mm for V10117/V10118 w/ MJ-2, +300mm for V10119 w/ MJ-1)
            embeds = [(leg_r * math.cos(math.radians(a)), leg_r * math.sin(math.radians(a)), embed_plate_size) for a in (45.0, 135.0, 225.0, 315.0)]
            b.add_concrete_plinth(0.0, 0.0, 0.0, radius_mm * 2.35, radius_mm * 2.35, plinth_h_mm, embed_pts=embeds)
            z_leg0 = plinth_h_mm + 12.0
        else:
            # Direct floor-bolted steel baseplates (e.g. V10114 @ +92.4m; ZERO concrete plinth/6m tower)
            for a in (45.0, 135.0, 225.0, 315.0):
                ex, ey = leg_r * math.cos(math.radians(a)), leg_r * math.sin(math.radians(a))
                b.add("EQUIP_FLANGE", box_z(ex, ey, 0.0, 20.0, embed_plate_size, embed_plate_size, yaw_deg=a))
                b.add("EQUIP_BOLT", hex_bolt(ex, ey, 20.0, r=9.0, h=20.0))
            z_leg0 = 20.0
        z_head_seam = max(z_skirt_bot_mm, z_leg0 + head_h + 220.0)
        for ang_d in (45.0, 135.0, 225.0, 315.0):
            rad = math.radians(ang_d)
            lx, ly = leg_r * math.cos(rad), leg_r * math.sin(rad)
            b.add("EQUIP_FRAME", cyl_pts((lx, ly, z_leg0), (lx, ly, z_head_seam + 380.0), max(65.0, radius_mm * 0.09)))
            b.add("EQUIP_FLANGE", box_at(lx, ly, z_head_seam + 240.0, 160.0, 160.0, 220.0, yaw_deg=ang_d))

    z_top_seam = z_head_seam + cyl_h_mm
    b.add(mat_tag, cyl_pts((0.0, 0.0, z_head_seam), (0.0, 0.0, z_top_seam), radius_mm))
    b.add(mat_tag, dished_head(0.0, 0.0, z_head_seam, radius_mm, head_h, up=False))
    b.add(mat_tag, dished_head(0.0, 0.0, z_top_seam, radius_mm, head_h, up=True))

    # Stiffening rings
    for zr in (z_head_seam + 40.0, z_top_seam - 40.0):
        b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, zr - 25.0), (0.0, 0.0, zr + 25.0), radius_mm + 35.0))

    # Bolted manway + Davit + safety relief tree + level gauge
    mr = math.radians(manway_deg)
    mx0, my0 = (radius_mm - 20.0) * math.cos(mr), (radius_mm - 20.0) * math.sin(mr)
    mx1, my1 = (radius_mm + 220.0) * math.cos(mr), (radius_mm + 220.0) * math.sin(mr)
    mz = z_head_seam + 0.35 * cyl_h_mm
    b.add_flanged_collar((mx0, my0, mz), (mx1, my1, mz), 230.0, n_bolts=12)
    b.add(mat_tag, cyl_pts((mx1, my1, mz), ((radius_mm + 240.0) * math.cos(mr), (radius_mm + 240.0) * math.sin(mr), mz), 270.0))

    # Top relief nozzle & lifting lugs
    z_apex = z_top_seam + head_h
    b.add_flanged_collar((0.0, 0.0, z_apex - 40.0), (0.0, 0.0, z_apex + 220.0), 110.0, n_bolts=8)
    for ang_d in (0.0, 180.0):
        rad = math.radians(ang_d)
        b.add("EQUIP_FLANGE", box_at((radius_mm * 0.72) * math.cos(rad), (radius_mm * 0.72) * math.sin(rad), z_top_seam + head_h * 0.55, 60.0, 200.0, 160.0, yaw_deg=ang_d + 90.0))

    # Nameplate + pressure gauge
    b.add("EQUIP_COPPER", cyl_pts((radius_mm, 0.0, z_top_seam - 350.0), (radius_mm + 160.0, 0.0, z_top_seam - 350.0), 22.0))
    b.add("EQUIP_CABINET", cyl_pts((radius_mm + 150.0, -65.0, z_top_seam - 260.0), (radius_mm + 150.0, 65.0, z_top_seam - 260.0), 75.0))

    if with_ladder_and_rail:
        # Safety-yellow top circular perimeter guardrail (H=1100mm above top seam) + entry gap @ ladder (-X / west aisle)
        r_rail = radius_mm + 45.0
        z_rail0 = z_top_seam
        gap_half = 18.0  # 36-deg entry opening centered around 180 deg (-X)
        n_posts = 12
        rail_angles = []
        for k in range(n_posts + 1):
            a = 180.0 + gap_half + (360.0 - 2.0 * gap_half) * (k / n_posts)
            rail_angles.append(a)
        for a in rail_angles:
            rad = math.radians(a)
            px, py = r_rail * math.cos(rad), r_rail * math.sin(rad)
            b.add("RAILING_STEEL", cyl_pts((px, py, z_rail0), (px, py, z_rail0 + 1100.0), 22.0))
            b.add("EQUIP_FRAME", cyl_pts((radius_mm * math.cos(rad), radius_mm * math.sin(rad), z_rail0), (px, py, z_rail0), 24.0))
        for i in range(len(rail_angles) - 1):
            a0, a1 = math.radians(rail_angles[i]), math.radians(rail_angles[i + 1])
            for zr in (z_rail0 + 550.0, z_rail0 + 1080.0):
                b.add("RAILING_STEEL", cyl_pts((r_rail * math.cos(a0), r_rail * math.sin(a0), zr), (r_rail * math.cos(a1), r_rail * math.sin(a1), zr), 20.0))
            b.add("RAILING_STEEL", box_at(0.5 * r_rail * (math.cos(a0) + math.cos(a1)), 0.5 * r_rail * (math.sin(a0) + math.sin(a1)), z_rail0 + 75.0, 20.0, r_rail * (a1 - a0), 120.0, yaw_deg=math.degrees(0.5 * (a0 + a1))))

        # Full-height safety-yellow caged vertical ladder on -X face (aisle side) up to top rail
        lx = -(radius_mm + 240.0)
        z_top_lad = z_rail0
        for sy_s in (-225.0, 225.0):
            b.add("RAILING_STEEL", cyl_pts((lx, sy_s, 0.0), (lx, sy_s, z_top_lad + 1100.0), 22.0))
        n_rungs = int(z_top_lad // 300.0)
        for rk in range(1, n_rungs + 1):
            zr = rk * 300.0
            b.add("RAILING_STEEL", cyl_pts((lx, -225.0, zr), (lx, 225.0, zr), 13.0))
        for zs in (900.0, 1900.0, 2900.0, z_top_lad - 150.0):
            for sy_s in (-225.0, 225.0):
                b.add("EQUIP_FRAME", cyl_pts((-(radius_mm - 10.0), sy_s, zs), (lx, sy_s, zs), 18.0))
        # Caged hoops (R=380, centered 170mm outside ladder rails) every 850mm from Z=2100 to Z=z_top_lad+1050
        z_c0 = 2100.0
        z_c1 = z_top_lad + 1050.0
        n_hoops = max(2, int((z_c1 - z_c0) // 850.0) + 1)
        cage_cx = lx - 170.0
        for hk in range(n_hoops):
            zh = z_c0 + hk * ((z_c1 - z_c0) / max(1, n_hoops - 1))
            b.add("RAILING_STEEL", ring_pts((cage_cx, 0.0, zh), (cage_cx, 0.0, zh + 28.0), 385.0, 355.0))
        for ang_c in (120.0, 150.0, 180.0, 210.0, 240.0):
            rc = math.radians(ang_c)
            bx_c = cage_cx + 370.0 * math.cos(rc)
            by_c = 370.0 * math.sin(rc)
            b.add("RAILING_STEEL", cyl_pts((bx_c, by_c, z_c0), (bx_c, by_c, z_c1), 13.0))
    return b


def build_horizontal_header() -> PartBucket:
    """V10113 Ø377x3400 steam header on twin concrete saddle piers + 5 top valved branches."""
    b = PartBucket()
    r = 188.5
    zc = 1092.0
    # Twin C30 concrete saddle bases + steel cradles
    for sy in (-1150.0, 1150.0):
        b.add_concrete_plinth(0.0, sy, 0.0, 560.0, 380.0, 180.0, n_bolts_xy=(2, 2))
        b.add("EQUIP_FRAME", box_z(0.0, sy, 180.0, zc - 0.5 * r, 420.0, 240.0))
        b.add("EQUIP_FLANGE", cyl_pts((0.0, sy - 110.0, zc), (0.0, sy + 110.0, zc), r + 24.0))

    b.add("EQUIP_CS_VESSEL", cyl_pts((0.0, -1700.0, zc), (0.0, 1700.0, zc), r))
    b.add("EQUIP_CS_VESSEL", cone_pts((0.0, -1700.0, zc), (0.0, -1840.0, zc), r, r * 0.45))
    b.add("EQUIP_CS_VESSEL", cone_pts((0.0, 1700.0, zc), (0.0, 1840.0, zc), r, r * 0.45))

    # 5 top DN100 branch valves w/ red handwheels
    for yb in (-1300.0, -650.0, 0.0, 650.0, 1300.0):
        b.add_flanged_collar((0.0, yb, zc + r - 10.0), (0.0, yb, zc + r + 210.0), 58.0, n_bolts=8)
        b.add("EQUIP_VALVE", cyl_pts((0.0, yb, zc + r + 210.0), (0.0, yb, zc + r + 350.0), 64.0))
        b.add("EQUIP_VALVE", ring_pts((0.0, yb, zc + r + 390.0), (0.0, yb, zc + r + 420.0), 125.0, 95.0))
    b.add("EQUIP_SAFETY", cyl_pts((0.0, -950.0, zc + r), (0.0, -950.0, zc + r + 460.0), 42.0))
    return b


def build_roof_water_tank() -> PartBucket:
    """TANK_ROOF_WATER: 4350x3466x4500 stamped-panel SUS304 tank on concrete strip plinths + H-skids."""
    b = PartBucket()
    # Twin longitudinal C30 strip curbs + 5 transverse I-beams (total support height = 400mm)
    for sx_c in (-1300.0, 0.0, 1300.0):
        b.add_concrete_plinth(sx_c, 0.0, 0.0, 420.0, 3600.0, 180.0, n_bolts_xy=(2, 4))
    for k in range(5):
        sy = -1400.0 + 700.0 * k
        b.add("EQUIP_FRAME", box_z(0.0, sy, 180.0, 380.0, 4450.0, 160.0))

    z0, z1 = 380.0, 4880.0
    b.add("EQUIP_SS304", box_z(0.0, 0.0, z0, z1, 4350.0, 3466.0))
    # Horizontal & vertical modular panel seam flanges
    for zh in (z0 + 1125.0, z0 + 2250.0, z0 + 3375.0, z1 - 35.0):
        b.add("EQUIP_FLANGE", box_at(0.0, 0.0, zh, 4430.0, 3546.0, 55.0))
    for vx in (-1100.0, 0.0, 1100.0):
        b.add("EQUIP_FLANGE", box_z(vx, 0.0, z0, z1, 55.0, 3530.0))
    for vy in (-860.0, 0.0, 860.0):
        b.add("EQUIP_FLANGE", box_z(0.0, vy, z0, z1, 4410.0, 55.0))

    # Top hatch, breather gooseneck, magnetic flap level gauge & caged ladder
    b.add_flanged_collar((-1350.0, 0.0, z1), (-1350.0, 0.0, z1 + 220.0), 280.0, n_bolts=12)
    b.add("EQUIP_SS304", cyl_pts((1350.0, 0.0, z1), (1350.0, 0.0, z1 + 520.0), 75.0))
    b.add("EQUIP_CABINET", box_z(-2250.0, 600.0, z0 + 300.0, z1 - 300.0, 90.0, 140.0))
    b.add_caged_ladder(-2300.0, -550.0, 0.0, z1, (-1.0, 0.0))
    return b


def build_tower_reactor(shell_d_mm: float, cyl_h_mm: float, top_above_slab_mm: float) -> PartBucket:
    """Tower mixing reactors R10101 / R10102 / R10103 per signed drawing 12_1_p1.
    Local origin: (0, 0, Z=0 at ear-support slab elevation: +111.5m / +107.0m / +102.5m).
    Hung cleanly inside tower slab opening via 4 welded floor-resting ear brackets (ZERO 4.5m steel tower!).
    """
    b = PartBucket()
    r = 0.5 * shell_d_mm
    head_h = max(320.0, r * 0.5)
    z_top = top_above_slab_mm
    z_bot = z_top - cyl_h_mm

    # Main stainless cylindrical shell + bolted flat top cover + bottom ellipsoidal dished head
    b.add("EQUIP_SS304", cyl_pts((0.0, 0.0, z_bot), (0.0, 0.0, z_top), r))
    b.add("EQUIP_SS304", dished_head(0.0, 0.0, z_bot, r, head_h, up=False))
    b.add("EQUIP_SS304", cyl_pts((0.0, 0.0, z_top), (0.0, 0.0, z_top + 48.0), r + 35.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, z_top - 40.0), (0.0, 0.0, z_top + 28.0), r + 85.0))
    for i in range(24):
        ang = i * (2.0 * math.pi / 24.0)
        bx, by = (r + 58.0) * math.cos(ang), (r + 58.0) * math.sin(ang)
        b.add("EQUIP_BOLT", hex_bolt(bx, by, z_top + 28.0, r=10.0, h=24.0))

    # External half-pipe steam heating coil rings (半圆管盘管) along shell & bottom head + vertical manifolds
    n_shell_coils = 10
    z_c0, z_c1 = z_bot + 100.0, -240.0
    for k in range(n_shell_coils):
        zc = z_c0 + k * ((z_c1 - z_c0) / max(1, n_shell_coils - 1))
        b.add("EQUIP_CS_VESSEL", ring_pts((0.0, 0.0, zc - 28.0), (0.0, 0.0, zc + 28.0), r + 48.0, r - 4.0))
    for frac in (0.28, 0.56, 0.80):
        zh = z_bot - frac * head_h
        rh = r * math.sqrt(max(0.05, 1.0 - frac * frac))
        b.add("EQUIP_CS_VESSEL", ring_pts((0.0, 0.0, zh - 24.0), (0.0, 0.0, zh + 24.0), rh + 42.0, max(20.0, rh - 6.0)))
    for ang_m in (15.0, 195.0):
        rm = math.radians(ang_m)
        mx, my = (r + 95.0) * math.cos(rm), (r + 95.0) * math.sin(rm)
        b.add("EQUIP_FLANGE", cyl_pts((mx, my, z_bot + 40.0), (mx, my, -160.0), 42.0))

    # 4 welded ear support brackets resting cleanly ON Z=0 concrete slab rim outside 2560..2760 square hole
    for ang_d in (0.0, 90.0, 180.0, 270.0):
        rad = math.radians(ang_d)
        ex, ey = (r + 220.0) * math.cos(rad), (r + 220.0) * math.sin(rad)
        b.add("EQUIP_FRAME", box_z(ex, ey, 0.0, 320.0, 480.0, 220.0, yaw_deg=ang_d))
        b.add("EQUIP_FLANGE", box_z(ex, ey, 0.0, 24.0, 520.0, 320.0, yaw_deg=ang_d))

    # Central lantern mounting stool + RF137-37kW vertical helical geared agitator on flat top cover
    z_cover = z_top + 48.0
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, z_cover), (0.0, 0.0, z_cover + 90.0), 340.0))
    b.add("EQUIP_FRAME", cone_pts((0.0, 0.0, z_cover + 90.0), (0.0, 0.0, z_cover + 560.0), 310.0, 210.0))
    b.add_gearbox(0.0, 0.0, z_cover + 760.0, 520.0, 520.0, 400.0)
    b.add_motor((0.0, 0.0, z_cover + 960.0), (0.0, 0.0, z_cover + 1680.0), od=420.0, fin_count=18)

    # Top DN400 hinged bolted manway, process nozzles & Ø159 bottom-side discharge elbow
    # Clean bolted top cleanout manway (+Y side, clear of all NWD nozzles & chutes) + bottom drain nozzles
    b.add_flanged_collar((0.0, r * 0.62, z_cover - 10.0), (0.0, r * 0.62, z_cover + 180.0), 180.0, n_bolts=12)
    b.add_flanged_collar((0.0, 0.0, z_bot - head_h + 20.0), (0.0, 0.0, z_bot - head_h - 240.0), 92.0, n_bolts=8)
    b.add_flanged_collar((r * 0.72, 0.0, z_bot - head_h * 0.55), (r + 360.0, 0.0, z_bot - head_h * 0.55), 80.0, n_bolts=8)
    return b


def build_frp_scrubber(with_stack: bool = False) -> PartBucket:
    """T10101A & T10101B DN1800 FRP Wet Scrubbers (restored 360-deg dual circular grated platforms + 250mm concrete plinth).
    Local origin: (0, 0, Z=0 directly on +116.0m slab).
    """
    b = PartBucket()
    r = 900.0
    z0, z1 = 250.0, 6850.0
    b.add_concrete_plinth(0.0, 0.0, 0.0, 2300.0, 2300.0, z0, n_bolts_xy=(4, 4))
    b.add("EQUIP_FRP", cyl_pts((0.0, 0.0, z0), (0.0, 0.0, z1), r))
    b.add("EQUIP_FRP", dished_head(0.0, 0.0, z1, r, 480.0, up=True))
    for zf in (z0 + 40.0, z0 + 2200.0, z0 + 4400.0, z1 - 30.0):
        b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, zf - 26.0), (0.0, 0.0, zf + 26.0), r + 50.0))

    # Side inlet/outlet flanged nozzles
    b.add_flanged_collar((-r, 0.0, z0 + 900.0), (-r - 280.0, 0.0, z0 + 900.0), 220.0, n_bolts=12)
    b.add_flanged_collar((r, 0.0, z0 + 1800.0), (r + 280.0, 0.0, z0 + 1800.0), 280.0, n_bolts=12)

    # Dual circular service platforms + yellow railings + ladder
    for zp in (z0 + 2500.0, z0 + 4800.0):
        b.add("EQUIP_FRAME", ring_pts((0.0, 0.0, zp - 60.0), (0.0, 0.0, zp), r + 760.0, r + 20.0))
        b.add("RAILING_STEEL", ring_pts((0.0, 0.0, zp + 550.0), (0.0, 0.0, zp + 595.0), r + 760.0, r + 715.0))
        b.add("RAILING_STEEL", ring_pts((0.0, 0.0, zp + 1080.0), (0.0, 0.0, zp + 1125.0), r + 760.0, r + 715.0))
        for i in range(8):
            ang = i * (2.0 * math.pi / 8.0)
            px = (r + 738.0) * math.cos(ang)
            py = (r + 738.0) * math.sin(ang)
            b.add("RAILING_STEEL", box_z(px, py, zp, zp + 1120.0, 36.0, 36.0))
    b.add_caged_ladder(r + 780.0, 0.0, 0.0, z0 + 4800.0, (1.0, 0.0))

    if with_stack:
        b.add("EQUIP_FRP", cyl_pts((0.0, 0.0, z1 + 440.0), (0.0, 0.0, z1 + 5240.0), 400.0))
        b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, z1 + 5180.0), (0.0, 0.0, z1 + 5240.0), 460.0))
    else:
        b.add_flanged_collar((0.0, 0.0, z1 + 440.0), (0.0, 0.0, z1 + 740.0), 360.0, n_bolts=12)
    return b


def build_dosing_skid(is_coating_oil: bool = False) -> PartBucket:
    """W10118A/B polyglutamic acid skid (2x) and M10121 coating oil skid (1x) w/ concrete curb."""
    b = PartBucket()
    if is_coating_oil:
        b.add_concrete_plinth(-300.0, 300.0, 0.0, 1880.0, 1560.0, 150.0, n_bolts_xy=(2, 2))
        b.add("EQUIP_FRAME", box_z(-300.0, 300.0, 150.0, 290.0, 1680.0, 1360.0))
        b.add("EQUIP_CS_VESSEL", cyl_pts((0.0, 0.0, 290.0), (0.0, 0.0, 1650.0), 530.0))
        b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, 1650.0), (0.0, 0.0, 1715.0), 565.0))
        b.add_motor((0.0, 0.0, 1715.0), (0.0, 0.0, 2120.0), od=240.0, fin_count=12)
        b.add("EQUIP_CABINET", box_z(-620.0, 650.0, 290.0, 1180.0, 520.0, 260.0))
        b.add("EQUIP_MOTOR", cyl_pts((-850.0, 250.0, 480.0), (-420.0, 250.0, 480.0), 130.0))
    else:
        b.add_concrete_plinth(0.0, 0.0, 0.0, 1080.0, 1240.0, 140.0, n_bolts_xy=(2, 2))
        b.add("EQUIP_FRAME", box_z(0.0, 0.0, 140.0, 280.0, 950.0, 1100.0))
        b.add("EQUIP_SS304", cyl_pts((0.0, -200.0, 280.0), (0.0, -200.0, 1520.0), 360.0))
        b.add("EQUIP_FLANGE", cyl_pts((0.0, -200.0, 1520.0), (0.0, -200.0, 1580.0), 385.0))
        b.add_motor((0.0, -200.0, 1580.0), (0.0, -200.0, 1960.0), od=210.0, fin_count=12)
        for sx in (-160.0, 160.0):
            b.add("EQUIP_MOTOR", cyl_pts((sx, 280.0, 280.0), (sx, 280.0, 660.0), 115.0))
        b.add("EQUIP_CABINET", box_z(-360.0, 280.0, 560.0, 1100.0, 150.0, 340.0))
    return b


def build_axial_fan_bt35() -> PartBucket:
    """BT35-8 Ø810x650 Ex-proof wall axial fan per signed drawing 20_25_p1.png (8x C10103A..H)."""
    b = PartBucket()
    b.add("EQUIP_SS304", ring_pts((-325.0, 0.0, 0.0), (325.0, 0.0, 0.0), 405.0, 385.0))
    for xf in (-305.0, 305.0):
        b.add("EQUIP_FLANGE", ring_pts((xf - 20.0, 0.0, 0.0), (xf + 20.0, 0.0, 0.0), 445.0, 385.0))
        for i in range(12):
            ang = i * (2.0 * math.pi / 12.0)
            b.add("EQUIP_BOLT", hex_bolt(xf + 16.0, 422.0 * math.cos(ang), 422.0 * math.sin(ang), r=6.0, h=14.0, axis=(1.0, 0.0, 0.0)))
    b.add_motor((-180.0, 0.0, 0.0), (180.0, 0.0, 0.0), od=250.0, fin_count=12)
    # 4 radial motor support struts + 4-blade pitched cast impeller
    for ang_d in (45.0, 135.0, 225.0, 315.0):
        rad = math.radians(ang_d)
        b.add("EQUIP_FRAME", cyl_pts((110.0, 115.0 * math.cos(rad), 115.0 * math.sin(rad)), (110.0, 385.0 * math.cos(rad), 385.0 * math.sin(rad)), 16.0))
    for i in range(4):
        ang_d = i * 90.0
        rad = math.radians(ang_d)
        by, bz = 245.0 * math.cos(rad), 245.0 * math.sin(rad)
        blade = cq.Workplane("XY").rect(18.0, 260.0).extrude(115.0).rotate((0, 0, 0), (0, 1, 0), 32.0).rotate((0, 0, 0), (1, 0, 0), ang_d)
        b.add("EQUIP_SS304", blade.val().translate(cq.Vector(-40.0, by, bz)))

    # Welded trapezoidal stainless mounting feet (600W, centerline @ 461.5mm above feet bottom) + Ex box
    b.add("EQUIP_FRAME", box_at(0.0, 0.0, -451.5, 580.0, 600.0, 20.0))
    for sy in (-240.0, 240.0):
        b.add("EQUIP_FRAME", box_at(0.0, sy, -380.0, 420.0, 40.0, 160.0))
    b.add("EQUIP_CABINET", box_at(0.0, 435.0, 0.0, 180.0, 110.0, 160.0))

    # 304 stainless wire protective mesh grilles on intake & exhaust faces
    for xg in (-320.0, 320.0):
        for rg in (140.0, 260.0, 375.0):
            b.add("EQUIP_SS304", ring_pts((xg - 5.0, 0.0, 0.0), (xg + 5.0, 0.0, 0.0), rg, rg - 10.0))
        b.add("EQUIP_SS304", cyl_pts((xg, -385.0, 0.0), (xg, 385.0, 0.0), 6.0))
        b.add("EQUIP_SS304", cyl_pts((xg, 0.0, -385.0), (xg, 0.0, 385.0), 6.0))
    return b
