"""CadQuery SolidWorks-grade builders for Elevators, Conveyors, Weigh Feeders, Pumps, Hoists & Tower Specials."""

from __future__ import annotations

import math

import cadquery as cq

from .common import (
    PartBucket,
    box_at,
    box_z,
    cone_pts,
    cyl_pts,
    hex_bolt,
    rect_frustum,
    ring_pts,
)


def build_raw_bucket_elevator_ne30() -> PartBucket:
    """NE30x10.5m Raw Bucket Elevator (1 master reused 4x: L10101..L10104) per drawing 28_9_p1 & site photos.
    Local origin: (0, 0, Z=0 at -5500 pit floor; ground slab is @ Z=5500).
    Trunk: 626 (X) x 1210 (Y) matching DK_ROOF_WEST 650x1400 floor holes; ZERO concrete plinth.
    Back (-Y) has cantilevered maintenance deck w/ twin 45-deg knee braces & yellow 3-bar handrail;
    Front (+Y) has 500x550 discharge spout mating M10105..08 45-deg stainless feed chute.
    """
    b = PartBucket()
    # Flush 8-200x200x12 embed plates & steel base collar on -5500 pit floor (ZERO plinth)
    for ex in (-350.0, 0.0, 350.0):
        for ey in (-620.0, 620.0):
            b.add("EQUIP_FLANGE", box_z(ex, ey, 0.0, 12.0, 200.0, 200.0))
            b.add("EQUIP_BOLT", box_z(ex, ey, 12.0, 34.0, 24.0, 24.0))
    for ey in (-210.0, 210.0):
        for ex in (-350.0, 350.0):
            b.add("EQUIP_FLANGE", box_z(ex, ey, 0.0, 12.0, 200.0, 200.0))

    # Boot housing (740 x 1320 x 1450mm) + screw take-up bearing blocks & lower feed hopper (-Y)
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 12.0, 1450.0, 740.0, 1320.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, 1450.0, 820.0, 1400.0, 52.0))
    for sx in (-410.0, 410.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 320.0, 720.0, 80.0, 380.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, -760.0, 420.0, 460.0, 240.0, 0.0, -680.0, 960.0, 560.0, 260.0))
    b.add("EQUIP_FLANGE", box_at(0.0, -790.0, 960.0, 620.0, 320.0, 36.0))

    # Main 626 (X) x 1210 (Y) brushed stainless trunk casing (Z=1450..9650) w/ 2000mm flange rings
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 1450.0, 9650.0, 626.0, 1210.0))
    for zf in (3450.0, 5450.0, 7450.0, 9450.0):
        b.add("EQUIP_FLANGE", box_at(0.0, 0.0, zf, 726.0, 1310.0, 46.0))
    # Above-ground bolted inspection door on side (-Y above Z=5500 floor)
    b.add("EQUIP_CABINET", box_at(0.0, -618.0, 6350.0, 420.0, 36.0, 780.0))

    # Head casing (Z=9650..11200, shaft @ Z=10500) + beveled peaked top hood + +Y 500x550 discharge spout
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 9650.0, 10680.0, 720.0, 1360.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, 10680.0, 720.0, 1360.0, 0.0, 0.0, 11200.0, 520.0, 1060.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, 9650.0, 810.0, 1450.0, 50.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 650.0, 9050.0, 520.0, 420.0, 0.0, 605.0, 9580.0, 520.0, 420.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 645.0, 9280.0, 580.0, 260.0, 520.0))

    # Cantilevered head maintenance platform sticking out -Y (2000 X x 2300 Y @ Z=8950..9020)
    b.add("EQUIP_FRAME", box_z(0.0, -1000.0, 8950.0, 9020.0, 2000.0, 2300.0))
    for sx in (-820.0, -360.0, 360.0, 820.0):
        b.add("EQUIP_FRAME", box_z(sx, -1000.0, 8820.0, 8950.0, 110.0, 2240.0))
        b.add("EQUIP_FRAME", cyl_pts((sx, -605.0, 7550.0), (sx, -2040.0, 8900.0), 58.0))
    b.add("EQUIP_FRAME", box_at(0.0, -605.0, 7550.0, 1780.0, 120.0, 120.0))

    # Bright yellow 3-bar safety handrail + 120mm kickplate around cantilevered platform
    # Kickplate
    b.add("RAILING_STEEL", box_z(0.0, -2130.0, 9020.0, 9140.0, 1980.0, 28.0))
    b.add("RAILING_STEEL", box_z(-980.0, -1000.0, 9020.0, 9140.0, 28.0, 2280.0))
    b.add("RAILING_STEEL", box_z(980.0, -1000.0, 9020.0, 9140.0, 28.0, 2280.0))
    # 3 horizontal rails (Z=9450, 9760, 10070)
    for zr in (9450.0, 9760.0, 10070.0):
        b.add("RAILING_STEEL", cyl_pts((-980.0, -2130.0, zr), (980.0, -2130.0, zr), 20.0))
        b.add("RAILING_STEEL", cyl_pts((-980.0, -2130.0, zr), (-980.0, 130.0, zr), 20.0))
        b.add("RAILING_STEEL", cyl_pts((980.0, -2130.0, zr), (980.0, 130.0, zr), 20.0))
        b.add("RAILING_STEEL", cyl_pts((-980.0, 130.0, zr), (-330.0, 130.0, zr), 20.0))
        b.add("RAILING_STEEL", cyl_pts((330.0, 130.0, zr), (980.0, 130.0, zr), 20.0))
    # Vertical posts
    for py in (-2130.0, -1370.0, -620.0, 130.0):
        for px in (-980.0, 980.0):
            b.add("RAILING_STEEL", box_z(px, py, 9020.0, 10090.0, 38.0, 38.0))
    for px in (-330.0, 330.0):
        b.add("RAILING_STEEL", box_z(px, -2130.0, 9020.0, 10090.0, 38.0, 38.0))
        b.add("RAILING_STEEL", box_z(px, 130.0, 9020.0, 10090.0, 38.0, 38.0))

    # Right-mounted (+X) 7.5kW head drive unit + signature circular red/orange belt pulley guard
    b.add("EQUIP_FRAME", box_z(580.0, -220.0, 9020.0, 9380.0, 440.0, 920.0))
    b.add_gearbox(520.0, 0.0, 9560.0, 320.0, 340.0, 320.0)
    b.add_motor((640.0, -190.0, 9560.0), (640.0, -760.0, 9560.0), od=250.0, fin_count=12)
    b.add("EQUIP_VALVE", cyl_pts((430.0, -220.0, 9950.0), (540.0, -220.0, 9950.0), 210.0))
    return b


def _add_elev_head_platform(
    b: PartBucket,
    z_plat: float,
    plat_w: float,
    plat_d: float,
    trunk_y: float,
    motor_side_x: float,
    with_railing: bool = True,
) -> None:
    """Cantilevered structural head deck + 45-deg knee braces + yellow 3-bar safety railing + kickplate."""
    py_ctr = -0.5 * plat_d + 0.5 * trunk_y + 180.0
    px_ctr = motor_side_x * 0.15 * plat_w
    b.add("EQUIP_FRAME", box_z(px_ctr, py_ctr, z_plat - 70.0, z_plat, plat_w, plat_d))
    for sx in (-0.42 * plat_w, 0.42 * plat_w):
        wx = px_ctr + sx
        b.add("EQUIP_FRAME", box_z(wx, py_ctr, z_plat - 190.0, z_plat - 70.0, 110.0, plat_d * 0.96))
        b.add("EQUIP_FRAME", cyl_pts((wx, -0.5 * trunk_y, z_plat - 1450.0), (wx, py_ctr - 0.46 * plat_d, z_plat - 120.0), 58.0))
    if with_railing:
        # Yellow 120mm kickplate + 3-bar handrail + vertical stanchions
        x0, x1 = px_ctr - 0.5 * plat_w + 25.0, px_ctr + 0.5 * plat_w - 25.0
        y0, y1 = py_ctr - 0.5 * plat_d + 25.0, py_ctr + 0.5 * plat_d - 25.0
        b.add("RAILING_STEEL", box_z(px_ctr, y0, z_plat, z_plat + 120.0, plat_w - 50.0, 28.0))
        b.add("RAILING_STEEL", box_z(x0, py_ctr, z_plat, z_plat + 120.0, 28.0, plat_d - 50.0))
        b.add("RAILING_STEEL", box_z(x1, py_ctr, z_plat, z_plat + 120.0, 28.0, plat_d - 50.0))
        for zr in (z_plat + 430.0, z_plat + 740.0, z_plat + 1050.0):
            b.add("RAILING_STEEL", cyl_pts((x0, y0, zr), (x1, y0, zr), 20.0))
            b.add("RAILING_STEEL", cyl_pts((x0, y0, zr), (x0, y1, zr), 20.0))
            b.add("RAILING_STEEL", cyl_pts((x1, y0, zr), (x1, y1, zr), 20.0))
            b.add("RAILING_STEEL", cyl_pts((x0, y1, zr), (x1, y1, zr), 20.0))
        for k in range(3):
            pk_y = y0 + k * ((y1 - y0) / 2.0)
            b.add("RAILING_STEEL", box_z(x0, pk_y, z_plat, z_plat + 1070.0, 38.0, 38.0))
            b.add("RAILING_STEEL", box_z(x1, pk_y, z_plat, z_plat + 1070.0, 38.0, 38.0))
        b.add("RAILING_STEEL", box_z(px_ctr, y0, z_plat, z_plat + 1070.0, 38.0, 38.0))


def build_tower_tgd_elevator(
    total_h_mm: float,
    trunk_x_mm: float,
    trunk_y_mm: float,
    motor_side_x: float = 1.0,
    main_kw: float = 30.0,
) -> PartBucket:
    """TGD315 / TGD400 High-Tower Dual-Leg Steel-Belt Elevator (L10115..17) per signed drawings 26_7_p1..p3.
    Local origin: (0, 0, Z=0 at -8500 pit floor; ZERO concrete boot pad!).
    Signature twin-leg split trunk + flared head w/ cantilevered platform + 30/37kW main & 2.2kW inching drives.
    """
    b = PartBucket()
    # 8-300x300x16 flush steel embed plates on -8.5m pit floor (ZERO concrete plinth)
    for ex in (-0.38 * trunk_x_mm, 0.38 * trunk_x_mm):
        for ey in (-0.42 * trunk_y_mm, -0.14 * trunk_y_mm, 0.14 * trunk_y_mm, 0.42 * trunk_y_mm):
            b.add("EQUIP_FLANGE", box_z(ex, ey, 0.0, 16.0, 300.0, 300.0))

    # Boot housing (Z=16..2400) + cleanout doors + heavy screw take-up bearing blocks + lower inlet flange
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 16.0, 2400.0, trunk_x_mm + 120.0, trunk_y_mm + 120.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, 2400.0, trunk_x_mm + 220.0, trunk_y_mm + 220.0, 56.0))
    b.add("EQUIP_CABINET", box_at(0.0, -0.5 * trunk_y_mm - 75.0, 1180.0, 0.55 * trunk_x_mm, 34.0, 680.0))
    for sx in (-0.5 * trunk_x_mm - 95.0, 0.5 * trunk_x_mm + 95.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 480.0, 1080.0, 90.0, 460.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.5 * trunk_y_mm + 240.0, 580.0, 580.0, 260.0, 0.0, 0.5 * trunk_y_mm + 160.0, 1180.0, 620.0, 280.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.5 * trunk_y_mm + 280.0, 1180.0, 680.0, 340.0, 36.0))

    # Signature TGD Twin-Leg Split Trunk (per signed 7.14 drawing: total_h_mm is 底至上轴 shaft_h)
    shaft_h = total_h_mm
    z_top = shaft_h + 740.0
    z_head0 = shaft_h - 1400.0
    leg_d = 0.36 * trunk_y_mm
    leg_off = 0.32 * trunk_y_mm
    for sy_l in (-leg_off, leg_off):
        b.add("EQUIP_SS304", box_z(0.0, sy_l, 2400.0, z_head0, trunk_x_mm, leg_d))
    n_bridges = max(8, min(28, int((z_head0 - 2400.0) // 4500.0)))
    for k in range(1, n_bridges + 1):
        zb = 2400.0 + k * ((z_head0 - 2400.0) / n_bridges)
        b.add("EQUIP_FLANGE", box_at(0.0, 0.0, zb, trunk_x_mm + 110.0, trunk_y_mm + 110.0, 52.0))

    # Flared head housing + peaked cover + front +Y 680x610 bolted discharge spout
    b.add("EQUIP_SS304", box_z(0.0, 0.0, z_head0, z_top - 480.0, trunk_x_mm + 240.0, trunk_y_mm + 220.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, z_top - 480.0, trunk_x_mm + 240.0, trunk_y_mm + 220.0, 0.0, 0.0, z_top, trunk_x_mm - 60.0, trunk_y_mm - 120.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.5 * trunk_y_mm + 240.0, z_head0 + 250.0, 620.0, 460.0, 0.0, 0.5 * trunk_y_mm + 140.0, z_head0 + 850.0, 620.0, 460.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.5 * trunk_y_mm + 260.0, z_head0 + 550.0, 680.0, 260.0, 610.0))

    # Cantilevered head drive platform + main 30/37kW gearmotor + red coupling guard + 2.2kW inching drive
    z_plat = shaft_h - 480.0
    plat_w = 2600.0
    plat_d = max(2900.0, trunk_y_mm + 1200.0)
    _add_elev_head_platform(b, z_plat, plat_w, plat_d, trunk_y_mm, motor_side_x, with_railing=False)
    dx_g = motor_side_x * (0.5 * trunk_x_mm + 380.0)
    z_drv = z_plat + 460.0
    b.add_gearbox(dx_g, 0.0, z_drv, 540.0, 520.0, 480.0)
    b.add("EQUIP_VALVE", cyl_pts((motor_side_x * (0.5 * trunk_x_mm + 120.0), 0.0, z_drv), (motor_side_x * (0.5 * trunk_x_mm + 210.0), 0.0, z_drv), 175.0))
    m_od = 390.0 if main_kw >= 35.0 else 350.0
    b.add_motor((dx_g + motor_side_x * 160.0, -320.0, z_drv), (dx_g + motor_side_x * 160.0, -1060.0, z_drv), od=m_od, fin_count=16)
    # 2.2kW auxiliary slow-inching motor
    b.add_motor((dx_g - motor_side_x * 60.0, 440.0, z_drv - 120.0), (dx_g - motor_side_x * 60.0, 900.0, z_drv - 120.0), od=190.0, fin_count=10)
    return b


def build_plant_ne_elevator(
    total_h_mm: float,
    trunk_x_mm: float,
    trunk_y_mm: float,
    motor_side_x: float = 1.0,
    plat_w_mm: float = 2400.0,
    plat_d_mm: float = 2830.0,
) -> PartBucket:
    """NE150 / NE100 / NE50 Plant Chain Bucket Elevator (L10121/22/23/27) per signed drawings 28_9_p5..p8.
    Local origin: (0, 0, Z=0 at pit/slab floor; ZERO concrete boot pad!).
    """
    b = PartBucket()
    # Flush 250x250x16 embed plates (ZERO concrete boot pad)
    for ex in (-0.42 * trunk_x_mm, 0.42 * trunk_x_mm):
        for ey in (-0.42 * trunk_y_mm, 0.0, 0.42 * trunk_y_mm):
            b.add("EQUIP_FLANGE", box_z(ex, ey, 0.0, 16.0, 240.0, 240.0))

    # Boot housing (Z=16..1850) + side cleanout door + take-up bearing blocks + bolted 600x500 inlet chute
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 16.0, 1850.0, trunk_x_mm + 150.0, trunk_y_mm + 160.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, 1850.0, trunk_x_mm + 240.0, trunk_y_mm + 240.0, 52.0))
    b.add("EQUIP_CABINET", box_at(0.0, -0.5 * trunk_y_mm - 88.0, 960.0, 0.56 * trunk_x_mm, 34.0, 620.0))
    for sx in (-0.5 * trunk_x_mm - 95.0, 0.5 * trunk_x_mm + 95.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 380.0, 920.0, 85.0, 420.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, -0.5 * trunk_y_mm - 260.0, 480.0, 500.0, 240.0, 0.0, -0.5 * trunk_y_mm - 160.0, 1080.0, 600.0, 260.0))
    b.add("EQUIP_FLANGE", box_at(0.0, -0.5 * trunk_y_mm - 280.0, 1080.0, 660.0, 320.0, 36.0))

    # Main 2000mm-flanged stainless trunk + lower side inspection hatch
    z_head0 = total_h_mm - 1900.0
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 1850.0, z_head0, trunk_x_mm, trunk_y_mm))
    n_ribs = max(4, min(20, int((z_head0 - 1850.0) // 2000.0)))
    for k in range(1, n_ribs):
        zr = 1850.0 + k * ((z_head0 - 1850.0) / n_ribs)
        b.add("EQUIP_FLANGE", box_at(0.0, 0.0, zr, trunk_x_mm + 110.0, trunk_y_mm + 110.0, 46.0))
    b.add("EQUIP_CABINET", box_at(0.0, -0.5 * trunk_y_mm - 18.0, min(6800.0, 2600.0), 0.5 * trunk_x_mm, 34.0, 740.0))

    # Head casing + peaked hood + front +Y bolted discharge spout flange
    b.add("EQUIP_SS304", box_z(0.0, 0.0, z_head0, total_h_mm - 520.0, trunk_x_mm + 200.0, trunk_y_mm + 180.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, total_h_mm - 520.0, trunk_x_mm + 200.0, trunk_y_mm + 180.0, 0.0, 0.0, total_h_mm, trunk_x_mm - 40.0, trunk_y_mm - 120.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, z_head0, trunk_x_mm + 270.0, trunk_y_mm + 250.0, 50.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.5 * trunk_y_mm + 180.0, z_head0 - 200.0, 560.0, 380.0, 0.0, 0.5 * trunk_y_mm + 100.0, z_head0 + 420.0, 560.0, 380.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.5 * trunk_y_mm + 220.0, z_head0 + 110.0, 640.0, 220.0, 580.0))

    # Cantilevered head drive deck + 45-deg knee braces + yellow 3-bar safety railing + gearmotor + red pulley guard
    z_plat = z_head0 - 300.0
    _add_elev_head_platform(b, z_plat, plat_w_mm, plat_d_mm, trunk_y_mm, motor_side_x)
    dx_g = motor_side_x * (0.5 * trunk_x_mm + 340.0)
    z_drv = z_plat + 440.0
    b.add_gearbox(dx_g, 0.0, z_drv, 460.0, 440.0, 420.0)
    b.add("EQUIP_VALVE", cyl_pts((motor_side_x * (0.5 * trunk_x_mm + 110.0), -80.0, z_drv + 160.0), (motor_side_x * (0.5 * trunk_x_mm + 210.0), -80.0, z_drv + 160.0), 210.0))
    m_od = 330.0 if total_h_mm > 20000.0 else 255.0
    b.add_motor((dx_g + motor_side_x * 120.0, -240.0, z_drv), (dx_g + motor_side_x * 120.0, -900.0, z_drv), od=m_od, fin_count=14)
    return b


def build_u_screw_wls400(chute_side: float = -1.0) -> PartBucket:
    """WLS400x5.0m SS304 U-trough screw conveyor (L10105..L10108) per signed drawing 24_5_p2 & pit fig.
    Local origin: (0, 0, Z=0 at screw centerline @ Z_world=-3450). Runs along +Y (-2250 inlet -> +2250 outlet).
    `chute_side` aligns the inclined steel drop chute directly into L10101..04 side boot.
    """
    b = PartBucket()
    r = 215.0
    y0, y1 = -2600.0, 2250.0
    trough_len = y1 - y0
    # True single-solid U-trough extruded along +Y from Y=y0 to Y=y1
    u_prof = (
        cq.Workplane("XZ")
        .workplane(offset=-y1)
        .moveTo(-r, 215.0)
        .lineTo(-r, 0.0)
        .threePointArc((0.0, -r), (r, 0.0))
        .lineTo(r, 215.0)
        .close()
        .extrude(trough_len)
        .val()
    )
    b.add("EQUIP_SS304", u_prof)
    # Bolted top flange rim (530W), segmented top covers (4x), end closure plates
    yc_t = 0.5 * (y0 + y1)
    b.add("EQUIP_FLANGE", box_z(0.0, yc_t, 200.0, 224.0, 530.0, trough_len))
    for k in range(4):
        cy = y0 + (k + 0.5) * (trough_len / 4.0)
        b.add("EQUIP_SS304", box_z(0.0, cy, 224.0, 248.0, 510.0, trough_len / 4.0 - 30.0))
        b.add("EQUIP_FLANGE", box_at(0.0, y0 + k * (trough_len / 4.0), 236.0, 540.0, 36.0, 42.0))
    for ye in (y0 - 12.0, y1 + 12.0):
        b.add("EQUIP_FLANGE", box_at(0.0, ye, 10.0, 530.0, 26.0, 460.0))

    # Tail top inlet @ Y=-2000 meeting M10109..12 discharge hopper (slightly offset toward +400 if needed)
    b.add("EQUIP_SS304", rect_frustum(0.0, -2000.0, 224.0, 420.0, 420.0, -chute_side * 380.0, -2000.0, 620.0, 560.0, 560.0))
    b.add("EQUIP_FLANGE", box_at(-chute_side * 380.0, -2000.0, 620.0, 640.0, 640.0, 32.0))
    # Head discharge chute dropping diagonally down into L10101..04 boot side (y=+1750, z=-1100 @ Z_world=-4550)
    b.add("EQUIP_SS304", rect_frustum(0.0, 1750.0, -170.0, 400.0, 500.0, chute_side * 960.0, 1750.0, -1100.0, 360.0, 460.0))
    b.add("EQUIP_FLANGE", box_at(chute_side * 960.0, 1750.0, -1100.0, 440.0, 540.0, 32.0))

    # 3 steel mounting hanger/saddle brackets
    for ys in (-1600.0, 0.0, 1300.0):
        b.add("EQUIP_FRAME", box_z(0.0, ys, -255.0, -195.0, 500.0, 200.0))
        b.add("EQUIP_FRAME", box_z(0.0, ys, -2050.0, -255.0, 110.0, 110.0))
        b.add("EQUIP_FLANGE", box_z(0.0, ys, -2050.0, -2030.0, 220.0, 220.0))

    # Axial 7.5kW gearmotor at +Y discharge end
    b.add("EQUIP_FLANGE", cyl_pts((0.0, y1 + 24.0, 0.0), (0.0, y1 + 95.0, 0.0), 110.0))
    b.add("EQUIP_FRAME", box_z(0.0, y1 + 190.0, -240.0, -100.0, 420.0, 360.0))
    b.add_gearbox(0.0, y1 + 220.0, 0.0, 280.0, 300.0, 280.0)
    b.add_motor((0.0, y1 + 370.0, 0.0), (0.0, y1 + 870.0, 0.0), od=250.0, fin_count=12)
    return b


def build_powder_screw_l10124() -> PartBucket:
    """L10124 Ø133x4.5m inclined stainless tube screw feeder per drawing 24_5_p1.
    Local origin: (0, 0, Z=0 at anchor @ Z_world=4900; ZERO ground legs).
    """
    b = PartBucket()
    p0 = (700.0, -1600.0, 700.0)
    p1 = (-850.0, 2200.0, -600.0)
    v0, v1 = cq.Vector(*p0), cq.Vector(*p1)
    d = v1 - v0
    ax = d.normalized()

    # Ø133 main SS304 tube + 3 bolted joint flange couplings
    b.add("EQUIP_SS304", cyl_pts(p0, p1, 68.0))
    for frac in (0.0, 0.35, 0.70, 1.0):
        fp = v0 + d * frac
        fa, fb = fp - ax * 16.0, fp + ax * 16.0
        b.add("EQUIP_FLANGE", cyl_pts((fa.x, fa.y, fa.z), (fb.x, fb.y, fb.z), 108.0))

    # 500x500 pyramidal stainless tail hopper above p0 + downward Ø150 outlet at p1
    b.add("EQUIP_SS304", rect_frustum(p0[0], p0[1], p0[2] + 40.0, 160.0, 160.0, p0[0], p0[1], p0[2] + 420.0, 500.0, 500.0))
    b.add("EQUIP_FLANGE", box_at(p0[0], p0[1], p0[2] + 420.0, 560.0, 560.0, 30.0))
    b.add("EQUIP_SS304", cyl_pts(p1, (p1[0], p1[1], p1[2] - 280.0), 76.0))
    b.add("EQUIP_FLANGE", cyl_pts((p1[0], p1[1], p1[2] - 280.0), (p1[0], p1[1], p1[2] - 252.0), 115.0))

    # Coaxial 1.5kW gearmotor mounted behind p0
    g_mid = v0 - ax * 200.0
    m0 = v0 - ax * 330.0
    m1 = v0 - ax * 740.0
    b.add("EQUIP_FRAME", cyl_pts((v0.x, v0.y, v0.z), (m0.x, m0.y, m0.z), 95.0))
    b.add_motor((m0.x, m0.y, m0.z), (m1.x, m1.y, m1.z), od=190.0, fin_count=10)
    return b


def _beam(p0: tuple[float, float, float], p1: tuple[float, float, float], w: float, h: float) -> cq.Solid:
    """Rectangular beam (width w horizontal-normal, height h) spanning p0 -> p1."""
    v0, v1 = cq.Vector(*p0), cq.Vector(*p1)
    d = v1 - v0
    L = max(10.0, d.Length)
    yaw = math.degrees(math.atan2(d.y, d.x))
    pitch = -math.degrees(math.asin(max(-0.999, min(0.999, d.z / L))))
    s = cq.Solid.makeBox(L, w, h).translate(cq.Vector(-0.5 * L, -0.5 * w, -0.5 * h))
    if abs(pitch) > 1e-4:
        s = s.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 1, 0), pitch)
    if abs(yaw) > 1e-4:
        s = s.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), yaw)
    return s.translate((v0 + v1) * 0.5)


def _add_scraper_details(
    b: PartBucket,
    L: float,
    W: float,
    H: float,
    drive_pos: str,
    pitch_deg: float,
    yaw_deg: float,
    mid: cq.Vector,
    feed_inlet_xs: tuple[float, ...] = (),
) -> None:
    """MS40 / MS63 scraper (晨光兴业 signed drawings): 2000mm bolted sections w/ side inspection windows,
    rounded head/tail sprocket housings, tail screw take-up, multi-point or tail top inlets, bottom outlet, DCY drive.
    Local frame: X along length (tail @ -L/2 -> head @ +L/2), Y width (+Y = left looking tail->head), Z up.
    """

    def T(s: cq.Shape) -> cq.Shape:
        if abs(pitch_deg) > 1e-4:
            s = s.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 1, 0), pitch_deg)
        if abs(yaw_deg) > 1e-4:
            s = s.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), yaw_deg)
        return s.translate(mid)

    hx = 0.5 * L
    hz = 0.5 * H
    hw = 0.5 * W
    heavy = W >= 600.0

    # Rounded head & tail sprocket housings
    for xe in (-hx, hx):
        b.add("EQUIP_CONVEYOR", T(cyl_pts((xe, -hw, 0.0), (xe, hw, 0.0), hz)))
        for sy in (-1.0, 1.0):
            # Bearing seats on both side walls
            b.add("EQUIP_FRAME", T(box_at(xe, sy * (hw + 40.0), 0.0, 240.0, 80.0, 240.0)))
            b.add("EQUIP_FLANGE", T(cyl_pts((xe, sy * hw, 0.0), (xe, sy * (hw + 110.0), 0.0), 65.0)))

    # Tail screw take-up frame (650 beyond tail center) + twin tension screws
    b.add("EQUIP_FRAME", T(box_at(-hx - 420.0, 0.0, 0.0, 300.0, W + 60.0, 0.55 * H)))
    for sy in (-1.0, 1.0):
        b.add("EQUIP_BOLT", T(cyl_pts((-hx - 650.0, sy * (hw + 40.0), 0.0), (-hx + 250.0, sy * (hw + 40.0), 0.0), 18.0)))
        b.add("EQUIP_FLANGE", T(box_at(-hx - 600.0, sy * (hw + 40.0), 0.0, 40.0, 100.0, 100.0)))

    # 2000mm bolted section joint flanges + side inspection windows (视窗) + top removable covers
    n_sec = max(1, int(round(L / 2000.0)))
    sec_len = L / n_sec
    for k in range(n_sec + 1):
        xk = -hx + k * sec_len
        b.add("EQUIP_FLANGE", T(box_at(xk, 0.0, 0.0, 30.0, W + 70.0, H + 50.0)))
    win_w = min(520.0, 0.32 * sec_len)
    win_h = 0.56 * H
    for k in range(n_sec):
        xc = -hx + (k + 0.5) * sec_len
        b.add("EQUIP_SS304", T(box_at(xc, 0.0, hz + 13.0, sec_len - 40.0, W + 40.0, 26.0)))
        for sy in (-1.0, 1.0):
            b.add("EQUIP_FLANGE", T(box_at(xc, sy * (hw + 9.0), 0.0, win_w + 50.0, 18.0, win_h + 50.0)))
            b.add("EQUIP_CABINET", T(box_at(xc, sy * (hw + 20.0), 0.0, win_w, 10.0, win_h)))
            b.add("EQUIP_FRAME", T(box_at(xc, sy * (hw + 27.0), 0.0, 22.0, 10.0, win_h)))
            b.add("EQUIP_FRAME", T(box_at(xc, sy * (hw + 27.0), 0.0, win_w, 10.0, 22.0)))
        if k % 2 == 1:
            b.add("EQUIP_CABINET", T(cyl_pts((xc + 0.3 * sec_len, 0.0, hz + 26.0), (xc + 0.3 * sec_len, 0.0, hz + 90.0), 68.0)))

    # Multi-point or single tail top feed inlet(s) + bottom head discharge outlet
    inlets = feed_inlet_xs if feed_inlet_xs else (-hx + 650.0,)
    for x_in in inlets:
        b.add("EQUIP_SS304", T(box_at(x_in, 0.0, hz + 65.0, 520.0, W - 20.0, 110.0)))
        b.add("EQUIP_FLANGE", T(box_at(x_in, 0.0, hz + 125.0, 620.0, W + 70.0, 24.0)))
    b.add("EQUIP_SS304", T(box_at(hx - 350.0, 0.0, -hz - 110.0, 580.0, W - 40.0, 220.0)))
    b.add("EQUIP_FLANGE", T(box_at(hx - 350.0, 0.0, -hz - 230.0, 680.0, W + 60.0, 24.0)))

    # Drive: DCY reducer on head shaft + 24A chain/coupling guard + YBX5 motor
    red_sz = (520.0, 360.0, 560.0) if heavy else (440.0, 320.0, 480.0)
    mot_od = 340.0 if heavy else 300.0
    if "top" in drive_pos:
        # 左上装 (per 01_10_p1..p5): top steel table + compact left-side vertical oval 24A-2 chain guard (half-W <= 350mm)
        zt = hz + 45.0
        b.add("EQUIP_FRAME", T(box_at(hx - 620.0, 0.0, zt, 1650.0, W + 120.0, 42.0)))
        rx_dcy = hx - 220.0
        zc_dcy = zt + 21.0 + 0.5 * red_sz[2]
        b.add("EQUIP_FRAME", T(box_at(rx_dcy, 0.0, zc_dcy, red_sz[0], red_sz[1], red_sz[2])))
        b.add("EQUIP_FLANGE", T(box_at(rx_dcy, 0.0, zt + 34.0, red_sz[0] + 50.0, red_sz[1] + 50.0, 26.0)))
        b.add("EQUIP_SAFETY", T(box_at(0.5 * (rx_dcy + hx), hw + 48.0, 0.5 * zc_dcy, 380.0, 82.0, zc_dcy + 140.0)))
        b.add("EQUIP_SAFETY", T(cyl_pts((rx_dcy, hw + 6.0, zc_dcy), (rx_dcy, hw + 92.0, zc_dcy), 175.0)))
        b.add("EQUIP_SAFETY", T(cyl_pts((hx, hw + 6.0, 0.0), (hx, hw + 92.0, 0.0), 175.0)))
        xm0 = rx_dcy - 0.5 * red_sz[0] - 110.0
        xm1 = xm0 - (680.0 if heavy else 580.0)
        zm = zt + 21.0 + 0.5 * mot_od
        b.add("EQUIP_SAFETY", T(cyl_pts((rx_dcy - 0.5 * red_sz[0], 0.0, zm), (xm0, 0.0, zm), 0.36 * mot_od)))
        b.add_motor(*(_txp(T, (xm0, 0.0, zm), (xm1, 0.0, zm))), od=mot_od, fin_count=14)
    else:
        # 右装: reducer + motor outboard on -Y side along head shaft axis
        ry = -(hw + 140.0 + 0.5 * red_sz[1])
        b.add("EQUIP_SAFETY", T(cyl_pts((hx, -hw - 110.0, 0.0), (hx, -hw - 150.0, 0.0), 110.0)))
        b.add("EQUIP_FRAME", T(box_at(hx, ry, 0.0, red_sz[0], red_sz[1], red_sz[2])))
        b.add("EQUIP_FLANGE", T(box_at(hx, ry, -0.5 * red_sz[2] - 15.0, red_sz[0] + 80.0, red_sz[1] + 60.0, 30.0)))
        y_m0 = ry - 0.5 * red_sz[1] - 60.0
        b.add("EQUIP_SAFETY", T(cyl_pts((hx, ry - 0.5 * red_sz[1], 0.0), (hx, y_m0, 0.0), 0.36 * mot_od)))
        b.add_motor(*(_txp(T, (hx, y_m0, 0.0), (hx, y_m0 - 620.0, 0.0))), od=mot_od, fin_count=14)
        b.add("EQUIP_FRAME", T(box_at(hx, 0.5 * (ry + y_m0 - 620.0), -hz - 20.0, 420.0, abs(y_m0 - 620.0 - ry) + red_sz[1], 40.0)))


def _txp(T, p0: tuple[float, float, float], p1: tuple[float, float, float]):
    """Transform two local points via the same pitch/yaw/translate as T (using a tiny probe vertex)."""
    out = []
    for p in (p0, p1):
        v = T(cq.Vertex.makeVertex(*p))
        out.append((v.X, v.Y, v.Z))
    return out[0], out[1]


def build_conveyor_run(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    width_mm: float,
    height_mm: float,
    kind: str = "scraper",
    z_floor_mm: float = 0.0,
    drive_pos: str = "top_left",
    mat_tag: str = "EQUIP_CONVEYOR",
    no_concrete_plinth: bool = False,
    feed_inlet_xs: tuple[float, ...] = (),
    leg_step_mm: float = 2500.0,
    leg_half_w_mm: float | None = None,
    head_cantilever_mm: float = 0.0,
    skip_leg_x_range: tuple[float, float] | None = None,
) -> PartBucket:
    """Straight or inclined Scraper (MS40/MS63), Belt (TD75), or U-Screw w/ real steel supports to `z_floor_mm`."""
    b = PartBucket()
    v0, v1 = cq.Vector(*p0), cq.Vector(*p1)
    d = v1 - v0
    L = max(300.0, d.Length)
    yaw_deg = math.degrees(math.atan2(d.y, d.x))
    pitch_deg = -math.degrees(math.asin(max(-0.99, min(0.99, d.z / L))))
    mid = (v0 + v1) * 0.5
    dir_xy = cq.Vector(d.x, d.y, 0.0)
    dir_xy = dir_xy.normalized() if dir_xy.Length > 1e-6 else cq.Vector(1, 0, 0)
    side_v = cq.Vector(-dir_xy.y, dir_xy.x, 0.0)

    if kind == "u_screw" or kind == "screw":
        r = 0.5 * width_mm
        b.add(mat_tag, cyl_pts(p0, p1, r))
        n_seg = max(2, min(14, int(L // 1600.0)))
        for k in range(n_seg + 1):
            sp = v0 + d * (k / n_seg)
            b.add("EQUIP_FLANGE", cyl_pts((sp.x, sp.y, sp.z), (sp.x + d.x / L * 40.0, sp.y + d.y / L * 40.0, sp.z + d.z / L * 40.0), r + 35.0))
        b.add_gearbox(v1.x, v1.y, v1.z, 260.0, 260.0, 240.0, yaw_deg=yaw_deg)
        m_end = v1 + d.normalized() * 480.0
        b.add_motor((v1.x + d.normalized().x * 130.0, v1.y + d.normalized().y * 130.0, v1.z + d.normalized().z * 130.0), (m_end.x, m_end.y, m_end.z), od=240.0, fin_count=12)
    else:
        body = cq.Solid.makeBox(L, width_mm, height_mm).translate(cq.Vector(-0.5 * L, -0.5 * width_mm, -0.5 * height_mm))
        if abs(pitch_deg) > 1e-4:
            body = body.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 1, 0), pitch_deg)
        if abs(yaw_deg) > 1e-4:
            body = body.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), yaw_deg)
        b.add(mat_tag, body.translate(mid))

        if kind == "belt":
            belt = cq.Solid.makeBox(L * 0.96, width_mm * 0.82, 48.0).translate(cq.Vector(-0.48 * L, -0.41 * width_mm, 0.5 * height_mm - 10.0))
            if abs(pitch_deg) > 1e-4:
                belt = belt.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 1, 0), pitch_deg)
            if abs(yaw_deg) > 1e-4:
                belt = belt.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), yaw_deg)
            b.add("EQUIP_RUBBER", belt.translate(mid))
        else:
            _add_scraper_details(b, L, width_mm, height_mm, drive_pos, pitch_deg, yaw_deg, mid, feed_inlet_xs=feed_inlet_xs)

        if kind == "belt":
            sgn = -1.0 if "left" in drive_pos else 1.0
            drv = v1 + side_v * (sgn * (0.5 * width_mm + 240.0)) + cq.Vector(0, 0, 0.35 * height_mm)
            b.add_gearbox(drv.x, drv.y, drv.z, 380.0, 380.0, 340.0, yaw_deg=yaw_deg)
            b.add("EQUIP_SAFETY", box_at(v1.x + side_v.x * sgn * (0.5 * width_mm + 85.0), v1.y + side_v.y * sgn * (0.5 * width_mm + 85.0), v1.z + 0.2 * height_mm, 520.0, 120.0, 380.0, yaw_deg=yaw_deg))
            m0 = drv + side_v * (sgn * 190.0)
            m1 = m0 + side_v * (sgn * 480.0)
            b.add_motor((m0.x, m0.y, m0.z), (m1.x, m1.y, m1.z), od=280.0, fin_count=14)

    # Support legs or flush steel saddle plates down to `z_floor_mm`
    min_pt_z = min(v0.z, v1.z) - 0.5 * height_mm
    max_pt_z = max(v0.z, v1.z) - 0.5 * height_mm
    horiz = math.hypot(d.x, d.y)
    half_w = leg_half_w_mm if leg_half_w_mm is not None else (0.5 * width_mm + (55.0 if no_concrete_plinth else 90.0))
    span_end_frac = max(0.55, 1.0 - max(0.0, head_cantilever_mm) / L) - 0.04
    if max_pt_z - z_floor_mm > 120.0 and not (no_concrete_plinth and max_pt_z - z_floor_mm <= 220.0):
        step = max(1200.0, leg_step_mm)
        n_bays = max(2, min(18, int((horiz * (span_end_frac - 0.04)) // step) + 1))
        ground_wraps = (abs(z_floor_mm) < 10.0) and (not no_concrete_plinth)
        for i in range(n_bays):
            f = 0.04 + (span_end_frac - 0.04) * (i / max(1, n_bays - 1))
            pt = v0 + d * f
            if skip_leg_x_range is not None and skip_leg_x_range[0] <= pt.x <= skip_leg_x_range[1]:
                continue
            z_top_leg = pt.z - 0.5 * height_mm
            if z_top_leg - z_floor_mm < 35.0:
                b.add("EQUIP_FLANGE", box_z(pt.x, pt.y, z_floor_mm, z_floor_mm + 12.0, 160.0, width_mm + 120.0, yaw_deg=yaw_deg))
                continue
            for sgn in (-1.0, 1.0):
                lx, ly = pt.x + sgn * half_w * side_v.x, pt.y + sgn * half_w * side_v.y
                if ground_wraps:
                    b.add_concrete_foot_wrap(lx, ly, z_floor_mm, size=320.0, h=min(180.0, z_top_leg - z_floor_mm))
                b.add("EQUIP_FLANGE", box_z(lx, ly, z_floor_mm, z_floor_mm + 12.0, 150.0, 150.0, yaw_deg=yaw_deg))
                b.add("EQUIP_FRAME", box_z(lx, ly, z_floor_mm + 12.0, z_top_leg, 100.0, 100.0, yaw_deg=yaw_deg))
            b.add("EQUIP_FRAME", box_at(pt.x, pt.y, z_top_leg - 45.0, 110.0, 2.0 * half_w + 100.0, 90.0, yaw_deg=yaw_deg))
    else:
        n_pads = max(2, min(10, int(L // 3000.0) + 1))
        for i in range(n_pads):
            f = 0.06 + 0.88 * (i / max(1, n_pads - 1))
            pt = v0 + d * f
            z_bot_t = pt.z - 0.5 * height_mm
            if no_concrete_plinth:
                for sgn in (-1.0, 1.0):
                    lx, ly = pt.x + sgn * half_w * side_v.x, pt.y + sgn * half_w * side_v.y
                    b.add("EQUIP_FLANGE", box_z(lx, ly, z_floor_mm, z_floor_mm + 12.0, 150.0, 150.0, yaw_deg=yaw_deg))
                    if z_bot_t - z_floor_mm > 24.0:
                        b.add("EQUIP_FRAME", box_z(lx, ly, z_floor_mm + 12.0, z_bot_t, 95.0, 95.0, yaw_deg=yaw_deg))
                if z_bot_t - z_floor_mm > 24.0:
                    b.add("EQUIP_FRAME", box_at(pt.x, pt.y, z_bot_t - 40.0, 110.0, 2.0 * half_w + 100.0, 80.0, yaw_deg=yaw_deg))
            else:
                b.add_concrete_plinth(pt.x, pt.y, z_floor_mm, 360.0, width_mm + 260.0, max(60.0, z_bot_t - z_floor_mm), yaw_deg=yaw_deg)

    return b


def build_quick_release_feeder() -> PartBucket:
    """500 Quick-Release Rotary Feeder (1 master reused 3x: L10112..L10114) per signed drawing 07_15_p1.
    Local origin: (0, 0, Z=0 directly on -5500 pit floor; ZERO concrete plinth).
    """
    b = PartBucket()
    # Twin horizontal 2620 x 640mm steel slide-rail channels + 4 crossbars directly on Z=0
    for sx in (-260.0, 260.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 0.0, 110.0, 120.0, 2620.0))
    for sy in (-1260.0, -420.0, 420.0, 1260.0):
        b.add("EQUIP_FRAME", box_z(0.0, sy, 0.0, 90.0, 640.0, 100.0))
        for sx in (-340.0, 340.0):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 18.0, 100.0, 110.0))

    # Wheeled movable carriage riding on slide rails (Y=-450..+1150, Z=110..230)
    b.add("EQUIP_FRAME", box_z(0.0, 350.0, 140.0, 230.0, 620.0, 1600.0))
    for wx in (-260.0, 260.0):
        for wy in (-320.0, 350.0, 1020.0):
            b.add("EQUIP_FLANGE", cyl_pts((wx - 28.0, wy, 130.0), (wx + 28.0, wy, 130.0), 55.0))

    # Front Ø500 x 600mm brushed stainless rotary feeder barrel @ Y=-720, Z=520 + 500x500 top/bottom flanges
    b.add("EQUIP_SS304", cyl_pts((0.0, -1020.0, 520.0), (0.0, -420.0, 520.0), 250.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, -1060.0, 520.0), (0.0, -1020.0, 520.0), 285.0))
    b.add("EQUIP_SS304", box_z(0.0, -720.0, 740.0, 820.0, 500.0, 500.0))
    b.add("EQUIP_FLANGE", box_at(0.0, -720.0, 820.0, 600.0, 600.0, 32.0))
    b.add("EQUIP_SS304", box_z(0.0, -720.0, 210.0, 300.0, 500.0, 500.0))
    b.add("EQUIP_FLANGE", box_at(0.0, -720.0, 210.0, 600.0, 600.0, 32.0))
    # Feeder side mounting brackets onto front rail section
    for sx in (-260.0, 260.0):
        b.add("EQUIP_FRAME", box_z(sx, -720.0, 110.0, 480.0, 110.0, 480.0))

    # Rear quick-pull packing gland housing + bearing pedestal + GR89 gearbox + YBX4-5.5kW Ex motor
    b.add("EQUIP_FLANGE", cyl_pts((0.0, -420.0, 520.0), (0.0, -160.0, 520.0), 175.0))
    b.add("EQUIP_FRAME", box_z(0.0, -40.0, 230.0, 640.0, 280.0, 220.0))
    b.add("EQUIP_SAFETY", cyl_pts((0.0, 60.0, 520.0), (0.0, 180.0, 520.0), 105.0))
    b.add_gearbox(0.0, 340.0, 520.0, 300.0, 330.0, 310.0)
    b.add_motor((0.0, 505.0, 520.0), (0.0, 1020.0, 520.0), od=260.0, fin_count=12)
    return b


def build_weigh_feeder(
    io_len_mm: float,
    upper_bw_mm: float = 650.0,
    lower_bw_mm: float = 800.0,
    motor_s: int = 1,
) -> PartBucket:
    """Stacked Double-Belt Weigh Feeder (杰西贝尔双带计量秤 W10101..W10112) per layout_p03 E1..E4 & equipment schedule.
    Local origin: (0, 0, Z=0 directly ON DK_PLAT_W101xx under silo discharge center).
    Flows along +Y out to Y=io_len_mm directly over target mixing scraper L10109/10/11.
    Lower belt strictly stays within Z_local in [-290, +160] and starts in front of DK_PLAT edge (Y>=1040).
    """
    b = PartBucket()
    hx_u = 0.5 * upper_bw_mm + 115.0
    hx_l = 0.5 * lower_bw_mm + 115.0

    # 1. Tier 1: Upper Pre-Feeder Belt sitting cleanly ON DK_PLAT_W101xx (Y in [-540, +1150], Z in [0, +1160])
    for sx in (-hx_u, hx_u):
        for sy in (-420.0, 840.0):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 18.0, 180.0, 180.0))
            b.add("EQUIP_FRAME", box_z(sx, sy, 18.0, 420.0, 95.0, 95.0))
        b.add("EQUIP_CONVEYOR", box_z(sx, 280.0, 420.0, 565.0, 85.0, 1660.0))
    for sy in (-420.0, 220.0, 840.0):
        b.add("EQUIP_FRAME", box_at(0.0, sy, 480.0, 2.0 * hx_u, 75.0, 85.0))
    # Upper pulleys, corrugated-sidewall belt & enclosed brushed SS304 dust housing
    for py_u in (-420.0, 980.0):
        b.add("EQUIP_FLANGE", cyl_pts((-0.5 * upper_bw_mm - 50.0, py_u, 495.0), (0.5 * upper_bw_mm + 50.0, py_u, 495.0), 100.0))
    b.add("EQUIP_RUBBER", box_at(0.0, 280.0, 585.0, upper_bw_mm, 1480.0, 28.0))
    for sx in (-0.5 * upper_bw_mm + 25.0, 0.5 * upper_bw_mm - 25.0):
        b.add("EQUIP_RUBBER", box_at(sx, 280.0, 635.0, 24.0, 1460.0, 85.0))
        for ck in range(10):
            yc = -380.0 + ck * 145.0
            b.add("EQUIP_RUBBER", box_at(sx * 0.94, yc, 635.0, 40.0, 24.0, 80.0))
    b.add("EQUIP_SS304", box_z(0.0, 280.0, 565.0, 840.0, upper_bw_mm + 120.0, 1620.0))
    b.add("EQUIP_CABINET", box_at(-motor_s * (0.5 * upper_bw_mm + 75.0), 340.0, 705.0, 32.0, 520.0, 220.0))

    # Top silo-mating transition hopper (Z=840..1155) + manual slide-gate frame & red handwheel
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, 840.0, upper_bw_mm + 20.0, 720.0, 0.0, 0.0, 1145.0, 450.0, 510.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, 1152.0, 530.0, 590.0, 26.0))
    b.add("EQUIP_FRAME", box_at(0.0, 0.0, 990.0, 620.0, 640.0, 55.0))
    b.add("EQUIP_VALVE", ring_pts((motor_s * 420.0, 0.0, 990.0), (motor_s * 450.0, 0.0, 990.0), 110.0, 82.0))

    # Upper 1.5kW hollow-shaft gearmotor
    b.add_gearbox(motor_s * (0.5 * upper_bw_mm + 170.0), 980.0, 495.0, 175.0, 200.0, 210.0)
    b.add_motor((motor_s * (0.5 * upper_bw_mm + 255.0), 980.0, 495.0), (motor_s * (0.5 * upper_bw_mm + 610.0), 980.0, 495.0), od=180.0, fin_count=10)

    # 2. Mid vertical stainless transfer chute dropping cleanly in front of DK_PLAT edge (Y=980..1160)
    b.add("EQUIP_SS304", rect_frustum(0.0, 1010.0, 120.0, upper_bw_mm + 80.0, 460.0, 0.0, 980.0, 565.0, upper_bw_mm + 120.0, 440.0))

    # 3. Cantilevered twin steel suspension girders ON DK_PLAT (Y=+240..io_len+180, Z=+15..+145) carrying lower weigh belt
    beam_len = io_len_mm - 20.0
    beam_yc = 240.0 + 0.5 * beam_len
    for sx in (-hx_l, hx_l):
        b.add("EQUIP_FRAME", box_z(sx, beam_yc, 15.0, 145.0, 100.0, beam_len))
    for yb in (1060.0, 0.5 * (1060.0 + io_len_mm), io_len_mm + 120.0):
        b.add("EQUIP_FRAME", box_at(0.0, yb, 80.0, 2.0 * hx_l + 90.0, 95.0, 125.0))
        for sx in (-hx_l, hx_l):
            b.add("EQUIP_FRAME", box_z(sx, yb, -265.0, 15.0, 85.0, 95.0))

    # 4. Tier 2: Lower Cantilevered Weigh-Bridge Belt (Y in [960, io_len+220], strictly Z in [-290, +160] in front of DK_PLAT)
    y_l0, y_l1 = 1040.0, io_len_mm
    l_span = max(800.0, y_l1 - y_l0)
    yc_l = 0.5 * (y_l0 + y_l1)
    for sx in (-hx_l, hx_l):
        b.add("EQUIP_CONVEYOR", box_z(sx, yc_l, -280.0, -155.0, 85.0, l_span + 340.0))
    for py_l in (y_l0, y_l1):
        b.add("EQUIP_FLANGE", cyl_pts((-0.5 * lower_bw_mm - 55.0, py_l, -205.0), (0.5 * lower_bw_mm + 55.0, py_l, -205.0), 82.0))
    # Tail speed encoder & multi-station weigh idlers + highlighted yellow precision load-cell weighbridge
    b.add("EQUIP_VALVE", cyl_pts((-0.5 * lower_bw_mm - 140.0, y_l0, -205.0), (-0.5 * lower_bw_mm - 55.0, y_l0, -205.0), 60.0))
    n_id = max(4, int(l_span // 420.0))
    for k in range(n_id):
        yi = y_l0 + 180.0 + k * ((l_span - 360.0) / max(1, n_id - 1))
        is_wb = abs(yi - yc_l) < 0.22 * l_span
        b.add("EQUIP_SAFETY" if is_wb else "EQUIP_FLANGE", cyl_pts((-0.5 * lower_bw_mm - 20.0, yi, -170.0), (0.5 * lower_bw_mm + 20.0, yi, -170.0), 28.0))
    b.add("EQUIP_SAFETY", box_at(0.0, yc_l, -225.0, 2.0 * hx_l + 60.0, min(680.0, 0.36 * l_span), 78.0))
    b.add("EQUIP_CABINET", box_at(-motor_s * (hx_l + 95.0), yc_l, -85.0, 140.0, 420.0, 340.0))

    # Lower B=800/650 corrugated-sidewall weigh belt + full-length brushed SS304 enclosed dust hood
    b.add("EQUIP_RUBBER", box_at(0.0, yc_l, -130.0, lower_bw_mm, l_span + 120.0, 26.0))
    for sx in (-0.5 * lower_bw_mm + 25.0, 0.5 * lower_bw_mm - 25.0):
        b.add("EQUIP_RUBBER", box_at(sx, yc_l, -80.0, 24.0, l_span + 80.0, 78.0))
        for ck in range(max(6, int(l_span // 180.0))):
            yc_c = y_l0 + 60.0 + ck * ((l_span - 120.0) / max(1, int(l_span // 180.0) - 1))
            b.add("EQUIP_RUBBER", box_at(sx * 0.94, yc_c, -80.0, 40.0, 24.0, 74.0))
    b.add("EQUIP_SS304", box_z(0.0, yc_l, -155.0, 130.0, lower_bw_mm + 110.0, l_span + 260.0))
    for dk in range(max(2, int(l_span // 1100.0))):
        yd = y_l0 + (dk + 0.5) * (l_span / max(2, int(l_span // 1100.0)))
        b.add("EQUIP_CABINET", box_at(-motor_s * (0.5 * lower_bw_mm + 70.0), yd, -15.0, 30.0, 560.0, 210.0))

    # Lower 1.5kW gearmotor + head discharge spout flange at Y=io_len_mm (Z_bot=-295)
    b.add_gearbox(motor_s * (0.5 * lower_bw_mm + 175.0), y_l1, -205.0, 175.0, 200.0, 210.0)
    b.add_motor((motor_s * (0.5 * lower_bw_mm + 260.0), y_l1, -205.0), (motor_s * (0.5 * lower_bw_mm + 610.0), y_l1, -205.0), od=180.0, fin_count=10)
    b.add("EQUIP_SS304", rect_frustum(0.0, io_len_mm, -285.0, 460.0, 460.0, 0.0, io_len_mm, 130.0, lower_bw_mm + 110.0, 520.0))
    b.add("EQUIP_FLANGE", box_at(0.0, io_len_mm, -285.0, 540.0, 540.0, 22.0))
    return b


def build_return_weigh_belt_w10114() -> PartBucket:
    """DEL0830T4-R Return Weigh Belt Scale (W10114) per signed drawing 16_21_p1.jpeg.
    Local origin: (0, 0, Z=0 at slab; 3000mm drum centers, 3370mm overall, B=800 corrugated belt, 12# channel frame).
    """
    b = PartBucket()
    # 12# channel 4-column portal frame (2220mm longitudinal span Y=-1110..+1110, X=±518; ZERO plinth)
    for sx in (-518.0, 518.0):
        for sy in (-1110.0, 1110.0):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 20.0, 200.0, 200.0))
            b.add("EQUIP_FRAME", box_z(sx, sy, 20.0, 720.0, 90.0, 110.0))
        b.add("EQUIP_CONVEYOR", box_z(sx, 0.0, 660.0, 840.0, 90.0, 3370.0))
    for sy in (-1110.0, 0.0, 1110.0):
        b.add("EQUIP_FRAME", box_at(0.0, sy, 680.0, 1036.0, 90.0, 110.0))

    # 11 weigh idler roller stations + mid highlighted yellow load-cell weighbridge carriage
    for k in range(11):
        yi = -1300.0 + k * 260.0
        tag = "EQUIP_SAFETY" if k in (4, 5, 6) else "EQUIP_FLANGE"
        b.add(tag, cyl_pts((-430.0, yi, 790.0), (430.0, yi, 790.0), 34.0))
    b.add("EQUIP_SAFETY", box_at(0.0, 0.0, 720.0, 1090.0, 620.0, 95.0))

    # Crowned head (+1500) & tail (-1500) pulleys + tail speed sensor wheel
    for yp in (-1500.0, 1500.0):
        b.add("EQUIP_FLANGE", cyl_pts((-490.0, yp, 760.0), (490.0, yp, 760.0), 120.0))
    b.add("EQUIP_VALVE", cyl_pts((-560.0, -1500.0, 760.0), (-490.0, -1500.0, 760.0), 75.0))

    # B=800 corrugated-sidewall belt (flat base + wavy vertical side cleats along X=±385)
    b.add("EQUIP_RUBBER", box_at(0.0, 0.0, 850.0, 800.0, 3040.0, 32.0))
    for sx in (-385.0, 385.0):
        b.add("EQUIP_RUBBER", box_at(sx, 0.0, 900.0, 28.0, 3000.0, 95.0))
        for k in range(18):
            yc = -1420.0 + k * 165.0
            b.add("EQUIP_RUBBER", box_at(sx * 0.96, yc, 900.0, 46.0, 26.0, 92.0))

    # Tail flanged feed hopper (500x500 inner / 600x555 bolted flange @ Z=1380) + front manual gate handwheel
    b.add("EQUIP_SS304", rect_frustum(0.0, -1050.0, 920.0, 740.0, 860.0, 0.0, -1050.0, 1380.0, 500.0, 500.0))
    b.add("EQUIP_FLANGE", box_at(0.0, -1050.0, 1380.0, 600.0, 555.0, 30.0))
    b.add("EQUIP_VALVE", ring_pts((0.0, -610.0, 1140.0), (0.0, -580.0, 1140.0), 110.0, 82.0))

    # Sloped stainless head discharge hood (机头罩) + right-side hollow-shaft gearmotor + junction cabinet
    b.add("EQUIP_SS304", rect_frustum(0.0, 1520.0, 620.0, 920.0, 620.0, 0.0, 1460.0, 1360.0, 860.0, 420.0))
    b.add("EQUIP_SS304", box_z(0.0, 1560.0, 460.0, 620.0, 840.0, 480.0))
    b.add_gearbox(620.0, 1500.0, 760.0, 220.0, 260.0, 260.0)
    b.add_motor((740.0, 1500.0, 760.0), (1180.0, 1500.0, 760.0), od=230.0, fin_count=12)
    b.add("EQUIP_CABINET", box_at(-615.0, 0.0, 760.0, 160.0, 440.0, 420.0))
    return b


def build_product_weigh_belt_w10115() -> PartBucket:
    """WT-10115 Finished Product Weigh Belt Scale per signed drawing 16_21_p2.jpeg.
    Local origin: (0, 0, Z=0 at +12.5m slab; 7500mm centers, 8438mm overall, B=1000 35-deg troughed, dual bridges).
    """
    b = PartBucket()
    # 4 pairs of portal legs spaced per drawing (Y=-3600, -2600, +400, +3400; 1000+3000+3000) + stringers
    leg_ys = (-3600.0, -2600.0, 400.0, 3400.0)
    for sy in leg_ys:
        for sx in (-560.0, 560.0):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 20.0, 220.0, 220.0))
            b.add("EQUIP_FRAME", box_z(sx, sy, 20.0, 660.0, 110.0, 110.0))
        b.add("EQUIP_FRAME", box_at(0.0, sy, 520.0, 1290.0, 100.0, 100.0))
    for sx in (-560.0, 560.0):
        b.add("EQUIP_CONVEYOR", box_z(sx, 50.0, 620.0, 810.0, 105.0, 7900.0))

    # 9 troughing 35-deg 3-roll idler stations + belt along Y=-3400..+3400
    for k in range(9):
        yi = -3350.0 + k * 840.0
        b.add("EQUIP_FLANGE", cyl_pts((-210.0, yi, 760.0), (210.0, yi, 760.0), 42.0))
        for sgn in (-1.0, 1.0):
            p0 = (sgn * 215.0, yi, 760.0)
            p1 = (sgn * 485.0, yi, 760.0 + 270.0 * math.tan(math.radians(35.0)))
            b.add("EQUIP_FLANGE", cyl_pts(p0, p1, 42.0))
            b.add("EQUIP_FRAME", box_at(sgn * 510.0, yi, 840.0, 65.0, 80.0, 180.0))
    # Troughed black belt center + angled wing bands
    b.add("EQUIP_RUBBER", box_at(0.0, 0.0, 815.0, 460.0, 7480.0, 34.0))
    for sgn in (-1.0, 1.0):
        wing = cq.Solid.makeBox(300.0, 7460.0, 32.0).translate(cq.Vector(-150.0, -3730.0, 0.0)).rotate(
            cq.Vector(0, 0, 0), cq.Vector(0, 1, 0), -sgn * 35.0
        ).translate(cq.Vector(sgn * 350.0, 0.0, 895.0))
        b.add("EQUIP_RUBBER", wing)

    # 2 dedicated Weighbridge Assemblies (两组称重装置 @ Y=-1100 & +1300)
    for wy in (-1100.0, 1300.0):
        b.add("EQUIP_SAFETY", box_at(0.0, wy, 710.0, 1340.0, 520.0, 110.0))
        for sx in (-660.0, 660.0):
            b.add("EQUIP_SAFETY", box_at(sx, wy, 860.0, 120.0, 380.0, 180.0))

    # Head (+3750) & tail (-3750) pulleys + return rollers + tail skirt hood + head discharge hood + 4kW motor
    for yp in (-3750.0, 3750.0):
        b.add("EQUIP_FLANGE", cyl_pts((-610.0, yp, 770.0), (610.0, yp, 770.0), 160.0))
    b.add("EQUIP_SS304", box_z(0.0, -3200.0, 920.0, 1340.0, 860.0, 1100.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 3920.0, 520.0, 1180.0, 820.0, 0.0, 3850.0, 1480.0, 1080.0, 640.0))
    b.add_gearbox(-740.0, 3750.0, 770.0, 240.0, 280.0, 280.0)
    b.add_motor((-870.0, 3750.0, 770.0), (-1320.0, 3750.0, 770.0), od=240.0, fin_count=12)
    b.add("EQUIP_CABINET", box_at(-700.0, 200.0, 860.0, 180.0, 460.0, 540.0))
    return b


def build_liw_w10113() -> PartBucket:
    """WT-10113A/B Micro-Element Loss-in-Weight Feeder mounted ON relocated +1.6m DK_PLAT_W10113 steel deck.
    Local origin: (0, 0, Z=0 at EL±0.000; NO built-in 4-leg stand — supported at Z=+1580mm by external steel platform!).
    """
    b = PartBucket()
    zf = 0.0

    # 3 FL-SBH-M2 load-cell sensor brackets & bolted mounting ring resting on +1580mm platform cutout edge
    for ang_d in (0.0, 120.0, 240.0):
        rad = math.radians(ang_d)
        lx, ly = 590.0 * math.cos(rad), 590.0 * math.sin(rad)
        b.add("EQUIP_SAFETY", box_at(lx, ly, zf + 1620.0, 220.0, 150.0, 100.0, yaw_deg=ang_d))
        b.add("EQUIP_FRAME", box_at(lx * 1.02, ly * 1.02, zf + 1570.0, 240.0, 180.0, 40.0, yaw_deg=ang_d))

    # Lower Ø1000 x 1100 stainless weigh bin suspended cleanly below +1580mm platform cutout
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, zf + 260.0), (0.0, 0.0, zf + 860.0), 140.0, 500.0))
    b.add("EQUIP_SS304", cyl_pts((0.0, 0.0, zf + 860.0), (0.0, 0.0, zf + 1440.0), 500.0))
    b.add("EQUIP_FLANGE", ring_pts((0.0, 0.0, zf + 1550.0), (0.0, 0.0, zf + 1600.0), 620.0, 480.0))
    b.add("EQUIP_VALVE", box_at(-520.0, 0.0, zf + 680.0, 140.0, 120.0, 140.0))

    # DN250 pneumatic wafer butterfly valve + actuator + flexible rubber sleeve (Z=zf+1400..1720)
    b.add("EQUIP_RUBBER", cyl_pts((0.0, 0.0, zf + 1400.0), (0.0, 0.0, zf + 1490.0), 155.0))
    b.add("EQUIP_VALVE", cyl_pts((0.0, 0.0, zf + 1490.0), (0.0, 0.0, zf + 1660.0), 175.0))
    b.add("EQUIP_VALVE", cyl_pts((175.0, 0.0, zf + 1575.0), (360.0, 0.0, zf + 1575.0), 48.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, zf + 1660.0), (0.0, 0.0, zf + 1720.0), 195.0))

    # Upper Ø1000 x 1440 supply bin (原料仓) + conical lid + DN400x400 inlet + Ø159 breather + 3 GT36 knockers
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, zf + 1720.0), (0.0, 0.0, zf + 2260.0), 140.0, 500.0))
    b.add("EQUIP_SS304", cyl_pts((0.0, 0.0, zf + 2260.0), (0.0, 0.0, zf + 3060.0), 500.0))
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, zf + 3060.0), (0.0, 0.0, zf + 3320.0), 500.0, 220.0))
    b.add("EQUIP_SS304", box_z(0.0, 0.0, zf + 3280.0, zf + 3440.0, 400.0, 400.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, zf + 3450.0, 500.0, 500.0, 30.0))
    # Ø159mm breather collar (气槽孔) on -X side facing away from opposite weigher, flush top at Z=3450
    b.add_flanged_collar((-280.0, 0.0, zf + 3080.0), (-280.0, 0.0, zf + 3450.0), 79.5, n_bolts=8)
    for ang_d in (45.0, 165.0, 285.0):
        rad = math.radians(ang_d)
        b.add("EQUIP_VALVE", box_at(515.0 * math.cos(rad), 515.0 * math.sin(rad), zf + 2240.0, 120.0, 110.0, 140.0, yaw_deg=ang_d))

    # Bottom Ø146 x 1500mm variable-speed screw + downward 300x114 spout + GR59-1.1kW gearmotor
    zs = zf + 165.0
    b.add("EQUIP_SS304", cyl_pts((-240.0, 0.0, zs), (760.0, 0.0, zs), 73.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, zs + 60.0), (0.0, 0.0, zf + 260.0), 140.0))
    b.add("EQUIP_SS304", box_z(700.0, 0.0, zf + 22.0, zs, 160.0, 320.0))
    b.add("EQUIP_FLANGE", box_at(700.0, 0.0, zf + 22.0, 230.0, 390.0, 24.0))
    b.add_gearbox(-380.0, 0.0, zs, 260.0, 240.0, 280.0)
    b.add_motor((-510.0, 0.0, zs), (-860.0, 0.0, zs), od=195.0, fin_count=10)
    return b


def build_liw_w10116() -> PartBucket:
    """WT-10116 Anti-caking Powder Loss-in-Weight Feeder (JC-LWD-200) per signed drawing 15_20_p3.png.
    Local origin: (0, 0, Z=0 directly on +7.0m slab; ZERO concrete plinth).
    """
    b = PartBucket()
    # Flush steel baseplates & compact 1060x1060 4-column frame to +7.0m slab
    for sx in (-480.0, 480.0):
        for sy in (-480.0, 480.0):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 20.0, 190.0, 190.0))
            b.add("EQUIP_FRAME", box_z(sx, sy, 20.0, 1480.0, 90.0, 90.0))
    for sy in (-480.0, 480.0):
        b.add("EQUIP_FRAME", box_at(0.0, sy, 1440.0, 1050.0, 90.0, 90.0))
    for sx in (-480.0, 480.0):
        b.add("EQUIP_FRAME", box_at(sx, 0.0, 1440.0, 90.0, 1050.0, 90.0))

    # Bottom JC-LWD-200 compact dosing screw (Ø133 x 700mm @ Z=180) + 1.5kW gearmotor + lower steep conical weigh hopper
    b.add("EQUIP_SS304", cyl_pts((-240.0, 0.0, 180.0), (500.0, 0.0, 180.0), 68.0))
    b.add("EQUIP_SS304", cyl_pts((460.0, 0.0, 20.0), (460.0, 0.0, 180.0), 75.0))
    b.add("EQUIP_FLANGE", cyl_pts((460.0, 0.0, 20.0), (460.0, 0.0, 46.0), 115.0))
    b.add_motor((-240.0, 0.0, 180.0), (-640.0, 0.0, 180.0), od=195.0, fin_count=10)
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, 240.0), (0.0, 0.0, 1120.0), 95.0, 320.0))
    for ang_d in (0.0, 120.0, 240.0):
        rad = math.radians(ang_d)
        b.add("EQUIP_SAFETY", box_at(430.0 * math.cos(rad), 430.0 * math.sin(rad), 960.0, 160.0, 120.0, 120.0, yaw_deg=ang_d))

    # DN150 pneumatic butterfly valve + flexible bellows (Z=1120..1340)
    b.add("EQUIP_RUBBER", cyl_pts((0.0, 0.0, 1120.0), (0.0, 0.0, 1200.0), 105.0))
    b.add("EQUIP_VALVE", cyl_pts((0.0, 0.0, 1200.0), (0.0, 0.0, 1340.0), 125.0))

    # Upper Ø1000 x 1440 (1m³) supply bin + conical lid + DN400x400 inlet + Ø159 breather + 3 GT36 knockers
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, 1340.0), (0.0, 0.0, 1780.0), 105.0, 500.0))
    b.add("EQUIP_SS304", cyl_pts((0.0, 0.0, 1780.0), (0.0, 0.0, 2660.0), 500.0))
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, 2660.0), (0.0, 0.0, 2940.0), 500.0, 220.0))
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 2900.0, 3060.0, 400.0, 400.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, 3070.0, 500.0, 500.0, 30.0))
    b.add_flanged_collar((280.0, 210.0, 2680.0), (280.0, 210.0, 3020.0), 80.0, n_bolts=8)
    for ang_d in (45.0, 165.0, 285.0):
        rad = math.radians(ang_d)
        b.add("EQUIP_VALVE", box_at(515.0 * math.cos(rad), 515.0 * math.sin(rad), 1860.0, 120.0, 110.0, 140.0, yaw_deg=ang_d))
    return b


def build_centrifugal_pump(length_mm: float = 1200.0, width_mm: float = 400.0, plinth_h: float = 150.0) -> PartBucket:
    """Horizontal centrifugal process pump on chamfered C30 concrete plinth (P10101..P10103)."""
    b = PartBucket()
    b.add_concrete_plinth(0.0, 0.0, 0.0, length_mm + 240.0, width_mm + 240.0, plinth_h, n_bolts_xy=(2, 2))
    z0 = plinth_h
    b.add("EQUIP_FRAME", box_z(0.0, 0.0, z0, z0 + 110.0, length_mm, width_mm))
    r_vol = min(195.0, width_mm * 0.48)
    zc = z0 + 110.0 + r_vol * 0.92
    x_pump = -0.30 * length_mm
    b.add("EQUIP_SS304", cyl_pts((x_pump - 75.0, 0.0, zc), (x_pump + 75.0, 0.0, zc), r_vol))
    b.add_flanged_collar((x_pump, 0.0, zc + r_vol * 0.4), (x_pump, 0.0, zc + r_vol + 160.0), r_vol * 0.42, n_bolts=8)
    b.add_flanged_collar((x_pump - 75.0, 0.0, zc), (x_pump - 250.0, 0.0, zc), r_vol * 0.48, n_bolts=8)
    b.add("EQUIP_SAFETY", cyl_pts((x_pump + 85.0, 0.0, zc), (x_pump + 240.0, 0.0, zc), r_vol * 0.52))
    b.add_motor((x_pump + 240.0, 0.0, zc), (0.45 * length_mm, 0.0, zc), od=r_vol * 1.45, fin_count=14)
    return b


def build_hoist_trolley_only() -> PartBucket:
    """2t electric hoist trolley + drum + hook without fake monorail (A10101..A10104).
    Local Z=0 sits on bottom flange of structural I36a / GCL2 beam (EL 6.500m / 6.860m).
    """
    b = PartBucket()
    # Trolley cheek plates straddling I-beam bottom flange (Z=0..+85mm)
    for sx in (-105.0, 105.0):
        b.add("EQUIP_FRAME", box_at(sx, 0.0, 55.0, 24.0, 480.0, 150.0))
        for wy in (-160.0, 160.0):
            b.add("EQUIP_FLANGE", cyl_pts((sx - 18.0, wy, 48.0), (sx + 18.0, wy, 48.0), 52.0))
    b.add("EQUIP_FRAME", box_at(0.0, 0.0, -70.0, 340.0, 500.0, 110.0))
    b.add("EQUIP_HOIST", cyl_pts((0.0, -280.0, -280.0), (0.0, 240.0, -280.0), 185.0))
    b.add_motor((0.0, 240.0, -280.0), (0.0, 580.0, -280.0), od=260.0, fin_count=10)
    b.add("EQUIP_FLANGE", cyl_pts((-55.0, -40.0, -820.0), (-55.0, -40.0, -420.0), 22.0))
    b.add("EQUIP_FLANGE", cyl_pts((55.0, -40.0, -820.0), (55.0, -40.0, -420.0), 22.0))
    b.add("RAILING_STEEL", box_at(0.0, -40.0, -940.0, 190.0, 220.0, 230.0))
    return b


def build_hoist_monorail() -> PartBucket:
    """2t electric hoist + overhead I-beam monorail (A10105 in reused frame)."""
    b = PartBucket()
    for zp in (130.0, -130.0):
        b.add("EQUIP_FRAME", box_at(0.0, 0.0, zp, 240.0, 5200.0, 38.0))
    b.add("EQUIP_FRAME", box_at(0.0, 0.0, 0.0, 38.0, 5200.0, 222.0))
    b.add("EQUIP_FRAME", box_at(0.0, 0.0, -220.0, 420.0, 600.0, 150.0))
    b.add("EQUIP_HOIST", cyl_pts((0.0, -340.0, -440.0), (0.0, 260.0, -440.0), 190.0))
    b.add_motor((0.0, 260.0, -440.0), (0.0, 640.0, -440.0), od=280.0, fin_count=12)
    b.add("EQUIP_FLANGE", cyl_pts((-60.0, -60.0, -980.0), (-60.0, -60.0, -580.0), 26.0))
    b.add("EQUIP_FLANGE", cyl_pts((60.0, -60.0, -980.0), (60.0, -60.0, -580.0), 26.0))
    b.add("RAILING_STEEL", box_at(0.0, -60.0, -1100.0, 210.0, 240.0, 250.0))
    return b


def build_roof_winch_a10106() -> PartBucket:
    """A10106 15t high-tower roof winch on 220mm concrete plinth."""
    b = PartBucket()
    b.add_concrete_plinth(0.0, 0.0, 0.0, 2900.0, 1750.0, 220.0, n_bolts_xy=(3, 2))
    b.add("EQUIP_FRAME", box_z(0.0, 0.0, 220.0, 540.0, 2400.0, 1520.0))
    for bx in (-820.0, 440.0):
        b.add("EQUIP_FRAME", box_z(bx, 0.0, 540.0, 1260.0, 180.0, 520.0))
    b.add("EQUIP_HOIST", cyl_pts((-720.0, 0.0, 980.0), (340.0, 0.0, 980.0), 390.0))
    b.add("EQUIP_FLANGE", cyl_pts((-720.0, 0.0, 980.0), (-660.0, 0.0, 980.0), 510.0))
    b.add("EQUIP_FLANGE", cyl_pts((280.0, 0.0, 980.0), (340.0, 0.0, 980.0), 510.0))
    b.add_gearbox(660.0, 0.0, 920.0, 420.0, 580.0, 620.0)
    b.add("EQUIP_SAFETY", cyl_pts((870.0, 0.0, 960.0), (980.0, 0.0, 960.0), 165.0))
    b.add_motor((980.0, 0.0, 960.0), (1540.0, 0.0, 960.0), od=420.0, fin_count=16)
    return b


def build_prilling_granulator_a10109() -> PartBucket:
    """A10109 CD-GT9/ZKL-20 switchable prilling granulator at +98.0m tower center per signed drawing 10_18_p1.png.
    Local origin: (0, 0, Z=0 at +98.0m slab). ZERO 120mm concrete plinth; 6-200x200x20 embed plates straddling 800x800 hole!
    """
    b = PartBucket()
    # 6 flush 200x200x20 embed plates (X=-792.5, +332.5, +1457.5; Y=±750 -> 2250x1500 base) & heavy H-beam frame
    for ex in (-792.5, 332.5, 1457.5):
        for ey in (-750.0, 750.0):
            b.add("EQUIP_FLANGE", box_z(ex, ey, 0.0, 20.0, 200.0, 200.0))
            b.add("EQUIP_BOLT", box_z(ex, ey, 20.0, 44.0, 26.0, 26.0))
    for sy in (-750.0, 750.0):
        b.add("EQUIP_FRAME", box_z(332.5, sy, 20.0, 220.0, 2350.0, 180.0))
    for kx in (-792.5, 480.0, 1457.5):
        b.add("EQUIP_FRAME", box_z(kx, 0.0, 20.0, 220.0, 180.0, 1500.0))
    # 800x800 hole rim curb plate around (0, 0)
    for hy in (-460.0, 460.0):
        b.add("EQUIP_FLANGE", box_z(0.0, hy, 20.0, 90.0, 920.0, 90.0))
    for hx in (-460.0, 460.0):
        b.add("EQUIP_FLANGE", box_z(hx, 0.0, 20.0, 90.0, 90.0, 830.0))

    # Vertical rotary switchover column @ X=+665 + slewing turret + cantilevered twin-head rotary boom
    b.add("EQUIP_FLANGE", cyl_pts((665.0, 0.0, 220.0), (665.0, 0.0, 320.0), 320.0))
    b.add("EQUIP_FRAME", cyl_pts((665.0, 0.0, 220.0), (665.0, 0.0, 2480.0), 180.0))
    b.add("EQUIP_FLANGE", cyl_pts((665.0, 0.0, 1980.0), (665.0, 0.0, 2100.0), 290.0))
    b.add("EQUIP_FRAME", box_z(665.0, 0.0, 2080.0, 2360.0, 1920.0, 480.0))

    # Active spinning priller (X=0, Y=0) dropping perforated basket cleanly through 800x800 hole + standby head @ X=+1330
    b.add("EQUIP_SS304", cyl_pts((0.0, 0.0, 150.0), (0.0, 0.0, 1950.0), 460.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, 150.0), (0.0, 0.0, 220.0), 540.0))
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, -1350.0), (0.0, 0.0, 150.0), 280.0, 450.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, 1950.0), (0.0, 0.0, 2080.0), 340.0))
    b.add_flanged_collar((0.0, -450.0, 1450.0), (0.0, -780.0, 1650.0), 110.0, n_bolts=8)
    b.add_motor((0.0, 0.0, 2360.0), (0.0, 0.0, 3080.0), od=360.0, fin_count=16)

    b.add("EQUIP_FLANGE", box_z(1330.0, 0.0, 220.0, 280.0, 880.0, 880.0))
    b.add("EQUIP_SS304", cyl_pts((1330.0, 0.0, 380.0), (1330.0, 0.0, 1950.0), 420.0))
    b.add("EQUIP_SS304", cone_pts((1330.0, 0.0, 280.0), (1330.0, 0.0, 380.0), 250.0, 420.0))
    b.add_motor((1330.0, 0.0, 2360.0), (1330.0, 0.0, 3040.0), od=330.0, fin_count=14)
    return b


def build_double_scraper_a10110() -> PartBucket:
    """A10110 Ø20m double-layer rotary scraper per signed drawing 05_13_p1.png (三门峡昊博).
    Local origin: (0, 0, Z=0 at ZLT_TRAY_5.1 = +5100mm; ZERO column to Z=0 & ZERO plinth!).
    Lower Ø15.8m rail arms @ Z=+220..+1240; upper Ø19.5m 20-deg swept arms @ Z=+2080..+2580 above +7.0m tray.
    """
    b = PartBucket()
    # Under-tray central slewing housing clamped cleanly onto bottom of ZLT_HOPPER_CURB (Z_world=+3640 => Z_local=-1460) per Fig 3!
    b.add("EQUIP_FRAME", cyl_pts((0.0, 0.0, -1500.0), (0.0, 0.0, 240.0), 260.0))
    # Upper bolted collar clamping concrete curb bottom at Z=-1460 & ribbed slewing ring (Z=-1460..-1930)
    b.add("EQUIP_FLANGE", ring_pts((0.0, 0.0, -1515.0), (0.0, 0.0, -1455.0), 1080.0, 720.0))
    b.add("EQUIP_FLANGE", ring_pts((0.0, 0.0, -1930.0), (0.0, 0.0, -1870.0), 1080.0, 720.0))
    b.add("EQUIP_FRAME", ring_pts((0.0, 0.0, -1870.0), (0.0, 0.0, -1515.0), 960.0, 740.0))
    for k in range(16):
        ang = k * (2.0 * math.pi / 16.0)
        ca, sa = math.cos(ang), math.sin(ang)
        b.add("EQUIP_FRAME", box_at(990.0 * ca, 990.0 * sa, -1692.0, 110.0, 36.0, 355.0, yaw_deg=math.degrees(ang)))
        b.add("EQUIP_BOLT", hex_bolt(1020.0 * ca, 1020.0 * sa, -1465.0, r=10.0, h=28.0))
    # Yellow round hatch on slewing housing exterior + tapered stainless conical funnel (Z=-1930..-2620)
    b.add("EQUIP_SAFETY", cyl_pts((935.0, 0.0, -1690.0), (1010.0, 0.0, -1690.0), 145.0))
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, -2620.0), (0.0, 0.0, -1930.0), 360.0, 740.0))
    b.add("EQUIP_FLANGE", ring_pts((0.0, 0.0, -2640.0), (0.0, 0.0, -2590.0), 420.0, 340.0))

    # Heavy cantilevered drive bracket + bolted baseplate + vertical actuator along ang=30 deg (clears R=3500 columns @ 0 & 60 deg)
    br_ang = math.radians(30.0)
    bx_u, by_u = math.cos(br_ang), math.sin(br_ang)
    tx_u, ty_u = -by_u, bx_u

    def _br_pt(r_dist: float, s_off: float, z_pos: float) -> tuple[float, float, float]:
        return (r_dist * bx_u + s_off * tx_u, r_dist * by_u + s_off * ty_u, z_pos)

    # Bottom heavy steel baseplate (R=1050..2750, W=1260, Z=-2560..-2490) + anchor bolts
    b.add("EQUIP_FRAME", box_at(1900.0 * bx_u, 1900.0 * by_u, -2525.0, 1700.0, 1260.0, 70.0, yaw_deg=30.0))
    for rx_r in (1180.0, 1520.0, 1860.0, 2200.0, 2540.0):
        for sy_b in (-540.0, 540.0):
            px_b, py_b, _ = _br_pt(rx_r, sy_b, 0.0)
            b.add("EQUIP_BOLT", hex_bolt(px_b, py_b, -2610.0, r=12.0, h=50.0))
            b.add("EQUIP_FRAME", box_at(*_br_pt(rx_r, sy_b * 0.88, -2420.0), 40.0, 160.0, 140.0, yaw_deg=30.0))
    # Twin sloped steel side webs + top inclined flange + vertical rear diaphragm + actuator & hydraulic box
    for sy_w in (-460.0, 460.0):
        b.add("EQUIP_FRAME", _beam(_br_pt(920.0, sy_w, -1680.0), _br_pt(2580.0, sy_w, -2060.0), 70.0, 160.0))
        b.add("EQUIP_FRAME", box_at(*_br_pt(1080.0, sy_w, -2080.0), 340.0, 65.0, 820.0, yaw_deg=30.0))
        b.add("EQUIP_FRAME", box_at(*_br_pt(2440.0, sy_w, -2280.0), 280.0, 65.0, 420.0, yaw_deg=30.0))
    b.add("EQUIP_FRAME", _beam(_br_pt(920.0, 0.0, -1680.0), _br_pt(2580.0, 0.0, -2060.0), 960.0, 50.0))
    b.add("EQUIP_RUBBER", cyl_pts(_br_pt(1380.0, 0.0, -2490.0), _br_pt(1380.0, 0.0, -1820.0), 175.0))
    b.add("EQUIP_SAFETY", box_at(*_br_pt(1960.0, 0.0, -2310.0), 420.0, 320.0, 340.0, yaw_deg=30.0))

    # Central rotating braced turret frame (Z=+240..+2550) & Ø2400 conical stainless cap (Z=+2550..+3500)
    for sx in (-620.0, 620.0):
        for sy in (-620.0, 620.0):
            b.add("EQUIP_FRAME", box_z(sx, sy, 240.0, 2550.0, 140.0, 140.0))
    for zt in (1350.0, 2500.0):
        for sy in (-620.0, 620.0):
            b.add("EQUIP_FRAME", box_at(0.0, sy, zt, 1240.0, 110.0, 120.0))
        for sx in (-620.0, 620.0):
            b.add("EQUIP_FRAME", box_at(sx, 0.0, zt, 110.0, 1240.0, 120.0))
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, 2550.0), (0.0, 0.0, 3500.0), 1200.0, 60.0))

    # Ø15800 circular track rail ring on +5.1m tray outer shelf (R=7900)
    b.add("EQUIP_FLANGE", ring_pts((0.0, 0.0, 50.0), (0.0, 0.0, 150.0), 7960.0, 7840.0))

    # Lower double-arm radial scraper truss (R=800..7900 along ±X, 5° upward slope Z_bot=+220..+840)
    def _z_low(r_dist: float) -> float:
        return 220.0 + (r_dist - 800.0) * math.tan(math.radians(5.0))

    for sgn in (-1.0, 1.0):
        # Twin upper & lower main truss chords + Warren web struts + 14 pitched spiral scraper blades
        r_in, r_out = 800.0, 7900.0
        for sy_c in (-180.0, 180.0):
            b.add("EQUIP_FRAME", _beam((sgn * r_in, sy_c, _z_low(r_in)), (sgn * r_out, sy_c, _z_low(r_out)), 80.0, 95.0))
            b.add("EQUIP_FRAME", _beam((sgn * r_in, sy_c, _z_low(r_in) + 420.0), (sgn * r_out, sy_c, _z_low(r_out) + 420.0), 80.0, 95.0))
        n_diag = 7
        for j in range(n_diag):
            ra = r_in + j * ((r_out - r_in) / n_diag)
            rb = r_in + (j + 1) * ((r_out - r_in) / n_diag)
            b.add("EQUIP_FRAME", cyl_pts((sgn * ra, 0.0, _z_low(ra)), (sgn * rb, 0.0, _z_low(rb) + 420.0), 34.0))
        for k in range(14):
            rk = 1200.0 + k * 465.0
            zk = _z_low(rk) - 105.0
            b.add("EQUIP_SS304", box_at(sgn * rk, 0.0, zk, 260.0, 65.0, 150.0, yaw_deg=28.0))

        # Outer peripheral bogie rail truck @ R=7900 + twin flanged rail wheels + 7.5kW motor + wheel guards
        zt_b = _z_low(r_out)
        bx = sgn * r_out
        b.add("EQUIP_FRAME", box_at(bx, 0.0, zt_b + 60.0, 820.0, 1120.0, 320.0))
        b.add("EQUIP_SAFETY", box_at(bx, 0.0, zt_b - 60.0, 860.0, 1180.0, 120.0))
        for wy in (-420.0, 420.0):
            b.add("EQUIP_FLANGE", cyl_pts((bx - 190.0, wy, zt_b - 180.0), (bx + 190.0, wy, zt_b - 180.0), 150.0))
        b.add_motor((bx + sgn * 180.0, 420.0, zt_b + 140.0), (bx + sgn * 180.0, 940.0, zt_b + 140.0), od=240.0, fin_count=12)

        # Intermediate vertical portal mast @ Ø12000 (R=6000) + 5.5kW spiral drive + inclined stay rods
        r_m = 6000.0
        zm_base = _z_low(r_m) + 380.0
        zm_top = 2900.0
        for sy_m in (-280.0, 280.0):
            b.add("EQUIP_FRAME", box_z(sgn * r_m, sy_m, zm_base, zm_top, 140.0, 140.0))
        b.add("EQUIP_FRAME", box_at(sgn * r_m, 0.0, zm_top - 60.0, 200.0, 720.0, 140.0))
        b.add_motor((sgn * r_m, -320.0, zm_top - 480.0), (sgn * r_m, -840.0, zm_top - 480.0), od=215.0, fin_count=10)

        # Upper double-arm cantilevered truss (R=6000..9750, swept +20° in XY plan, Z=+2080..+2450 above +7.0m tray)
        ang_u = math.radians(20.0 if sgn > 0 else 200.0)
        ux, uy = math.cos(ang_u), math.sin(ang_u)
        tx, ty = -uy, ux
        r_u0, r_u1 = 5950.0, 9750.0
        zu0, zu1 = 2080.0, 2410.0
        for sy_u in (-140.0, 140.0):
            p0_b = (r_u0 * ux + sy_u * tx, r_u0 * uy + sy_u * ty, zu0)
            p1_b = (r_u1 * ux + sy_u * tx, r_u1 * uy + sy_u * ty, zu1)
            b.add("EQUIP_FRAME", _beam(p0_b, p1_b, 75.0, 90.0))
            b.add("EQUIP_FRAME", _beam((p0_b[0], p0_b[1], zu0 + 340.0), (p1_b[0], p1_b[1], zu1 + 340.0), 75.0, 90.0))
        # Stay rods: apex -> mast top -> outer upper arm tip
        b.add("EQUIP_FRAME", cyl_pts((0.0, 0.0, 3100.0), (sgn * r_m, 0.0, zm_top), 36.0))
        b.add("EQUIP_FRAME", cyl_pts((sgn * r_m, 0.0, zm_top), (r_u1 * ux, r_u1 * uy, zu1 + 340.0), 34.0))
        # 10 pitched stainless spiral blades along upper arm + outer 15° edge scraper shoe
        for k in range(10):
            rk = r_u0 + 250.0 + k * 340.0
            zk = zu0 + (rk - r_u0) * ((zu1 - zu0) / (r_u1 - r_u0)) - 95.0
            b.add("EQUIP_SS304", box_at(rk * ux, rk * uy, zk, 260.0, 65.0, 140.0, yaw_deg=math.degrees(ang_u) + 28.0))
        b.add("EQUIP_CRUSHER", box_at(r_u1 * ux, r_u1 * uy, zu1 + 80.0, 320.0, 240.0, 260.0, yaw_deg=math.degrees(ang_u) + 15.0))
    return b


def build_passenger_elevator_a10111() -> PartBucket:
    """A10111 1000kg 2.5m/s tower passenger elevator (西继迅达 S5000) per signed drawings 11_19_p1/p2.
    Local origin: (0, 0, Z=0 at shaft base; ZERO 150mm concrete plinth).
    """
    b = PartBucket()
    # Flush steel rail baseplates + twin yellow oil buffers at Z=0..520 (ZERO plinth)
    for rx in (-850.0, 850.0):
        b.add("EQUIP_FLANGE", box_z(rx, 0.0, 0.0, 20.0, 260.0, 260.0))
        b.add("EQUIP_FRAME", box_z(rx, 0.0, 20.0, 121900.0, 120.0, 120.0))
    for cx in (-608.0, 608.0):
        b.add("EQUIP_FLANGE", box_z(cx, 880.0, 0.0, 20.0, 220.0, 220.0))
        b.add("EQUIP_FRAME", box_z(cx, 880.0, 20.0, 121900.0, 100.0, 100.0))
    for bx in (-360.0, 360.0):
        b.add("EQUIP_SAFETY", cyl_pts((bx, 0.0, 0.0), (bx, 0.0, 520.0), 95.0))

    # Mid-shaft counterweight frame w/ stacked cast-iron weight blocks (1216 x 200 x 2600 @ Z=42000)
    b.add("EQUIP_FRAME", box_z(0.0, 880.0, 42000.0, 44600.0, 1216.0, 180.0))
    b.add("EQUIP_FLANGE", box_z(0.0, 880.0, 42200.0, 44200.0, 1080.0, 210.0))

    # Brushed stainless cabin (1600W x 1500D x 2400H @ Z=560..2960) + 900x2100 center doors + sling + roof handrail
    b.add("EQUIP_FRAME", box_z(0.0, 0.0, 440.0, 560.0, 1680.0, 1540.0))
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 560.0, 2960.0, 1600.0, 1500.0))
    b.add("EQUIP_CABINET", box_at(0.0, -760.0, 1610.0, 900.0, 32.0, 2100.0))
    b.add("EQUIP_FRAME", box_at(0.0, -765.0, 1610.0, 18.0, 24.0, 2100.0))
    b.add("EQUIP_FLANGE", box_at(0.0, -760.0, 2760.0, 1520.0, 80.0, 200.0))
    b.add("EQUIP_FRAME", box_z(0.0, 0.0, 2960.0, 3140.0, 1740.0, 260.0))
    for rx in (-720.0, 720.0):
        b.add("RAILING_STEEL", cyl_pts((rx, -680.0, 3980.0), (rx, 680.0, 3980.0), 22.0))
        for py in (-680.0, 680.0):
            b.add("RAILING_STEEL", box_z(rx, py, 2960.0, 3980.0, 38.0, 38.0))
    b.add("RAILING_STEEL", cyl_pts((-720.0, 680.0, 3980.0), (720.0, 680.0, 3980.0), 22.0))

    # +121.9m Machine Room (Z=121900..124200): traction bed, Ø720 sheave, brake, 18.8kW motor, hoist ropes, governor, cabinet
    b.add("EQUIP_FRAME", box_z(0.0, 0.0, 121900.0, 122140.0, 1640.0, 1720.0))
    b.add("EQUIP_FLANGE", cyl_pts((-550.0, 0.0, 122620.0), (-330.0, 0.0, 122620.0), 360.0))
    b.add("EQUIP_VALVE", cyl_pts((-330.0, 0.0, 122620.0), (-180.0, 0.0, 122620.0), 260.0))
    b.add_gearbox(-10.0, 0.0, 122560.0, 440.0, 500.0, 520.0)
    b.add_motor((230.0, 0.0, 122560.0), (810.0, 0.0, 122560.0), od=420.0, fin_count=16)
    for rx in (-60.0, 60.0):
        b.add("EQUIP_FLANGE", cyl_pts((rx, 0.0, 3120.0), (rx, 0.0, 122620.0), 16.0))
    b.add("EQUIP_SAFETY", cyl_pts((-720.0, -520.0, 122140.0), (-720.0, -520.0, 122720.0), 140.0))
    b.add("EQUIP_CABINET", box_z(0.0, 720.0, 122140.0, 123620.0, 820.0, 300.0))
    return b


def build_caged_ladder(height_mm: float) -> PartBucket:
    """15J401 Exterior Steel Caged Ladder (WT3c-14.4 / WT2a-4.80); local origin Z=0 at base, facing +X outward from wall."""
    b = PartBucket()
    for sx in (0.0,):
        for sy in (-225.0, 225.0):
            b.add("RAILING_STEEL", cyl_pts((sx, sy, 0.0), (sx, sy, height_mm + 1100.0), 22.0))
    n_rungs = max(3, int(height_mm // 300.0))
    for k in range(1, n_rungs + 1):
        zr = min(height_mm, k * 300.0)
        b.add("RAILING_STEEL", cyl_pts((0.0, -225.0, zr), (0.0, 225.0, zr), 13.0))
    # Wall standoffs every 2100mm back toward -X wall
    n_br = max(2, int(height_mm // 2100.0) + 1)
    for k in range(n_br):
        zb = 400.0 + k * ((height_mm - 500.0) / max(1, n_br - 1))
        for sy in (-225.0, 225.0):
            b.add("EQUIP_FRAME", cyl_pts((-240.0, sy, zb), (0.0, sy, zb), 18.0))
    # Safety cage hoops above 2100mm
    z_c0 = min(2100.0, 0.45 * height_mm)
    z_c1 = height_mm + 1050.0
    if z_c1 - z_c0 > 500.0:
        n_hoops = max(2, int((z_c1 - z_c0) // 850.0) + 1)
        cage_cx = 170.0
        for hk in range(n_hoops):
            zh = z_c0 + hk * ((z_c1 - z_c0) / max(1, n_hoops - 1))
            b.add("RAILING_STEEL", ring_pts((cage_cx, 0.0, zh), (cage_cx, 0.0, zh + 28.0), 385.0, 355.0))
        for ang_c in (-60.0, -30.0, 0.0, 30.0, 60.0):
            rc = math.radians(ang_c)
            bx_c = cage_cx + 370.0 * math.cos(rc)
            by_c = 370.0 * math.sin(rc)
            b.add("RAILING_STEEL", cyl_pts((bx_c, by_c, z_c0), (bx_c, by_c, z_c1), 13.0))
    # Top walk-through gooseneck return rails onto roof (-X)
    for sy in (-225.0, 225.0):
        b.add("RAILING_STEEL", cyl_pts((0.0, sy, height_mm + 1100.0), (-650.0, sy, height_mm + 1100.0), 22.0))
        b.add("RAILING_STEEL", cyl_pts((-650.0, sy, height_mm + 1100.0), (-650.0, sy, height_mm), 22.0))
    return b
