"""CadQuery SolidWorks-grade builders for Rotary Drums, Trommels, Screens, Coolers, Crushers & Packaging."""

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


def build_rotary_drum(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    shell_r: float,
    tire_r: float,
    tire_w: float,
    gear_r: float,
    gear_w: float,
    roller_r: float,
    drive_side: float = -1.0,
    tire_fracs: tuple[float, float] = (0.24, 0.76),
    gear_frac: float = 0.35,
    end_collar_len: float = 0.0,
    splice_frac: float | None = None,
    has_screen_hood: bool = False,
) -> PartBucket:
    """Rotary Cooler (M10116 Ø2.4x28m) & Coating Drum (M10120 Ø2.2x10.5+1.5m) per DWG 20260710.
    Local origin: (0, 0, Z=0 at ground slab). Drum runs along Y from p0 (high feed end) to p1 (low discharge end).
    """
    b = PartBucket()
    v0, v1 = cq.Vector(*p0), cq.Vector(*p1)
    d = v1 - v0
    L = d.Length
    ax = d.normalized()

    # Main inclined cylindrical shell + external circumferential stiffening bands + optional bolted shell splice flange
    b.add("EQUIP_SS304", cyl_pts(p0, p1, shell_r))
    n_ribs = 12 if L > 15000.0 else 5
    for i in range(1, n_ribs):
        fc = i / n_ribs
        if any(abs(fc - tf) < 0.055 for tf in tire_fracs) or abs(fc - gear_frac) < 0.05:
            continue
        if splice_frac is not None and abs(fc - splice_frac) < 0.04:
            continue
        rc = v0 + d * fc
        ra, rb = rc - ax * 42.0, rc + ax * 42.0
        b.add("EQUIP_FLANGE", ring_pts((ra.x, ra.y, ra.z), (rb.x, rb.y, rb.z), shell_r + 58.0, shell_r - 5.0))

    if splice_frac is not None:
        sc = v0 + d * splice_frac
        sa_p, sb_p = sc - ax * 55.0, sc + ax * 55.0
        b.add("EQUIP_FLANGE", ring_pts((sa_p.x, sa_p.y, sa_p.z), (sb_p.x, sb_p.y, sb_p.z), shell_r + 125.0, shell_r - 5.0))
        for k in range(16):
            ang = k * (2.0 * math.pi / 16.0)
            bp = sc + cq.Vector(math.cos(ang), 0.0, math.sin(ang)) * (shell_r + 82.0)
            b.add("EQUIP_BOLT", hex_bolt(bp.x, bp.y, bp.z, r=9.0, h=135.0, axis=(ax.x, ax.y, ax.z)))

    # M10120 1500mm rotary screening extension at discharge end (stepped Ø1400/Ø1800 rotary screen rings) or flange hood
    hood_p1 = v1
    if end_collar_len > 100.0:
        ec_end = v1 + ax * end_collar_len
        scr_r = shell_r * 0.86
        b.add("EQUIP_FLANGE", ring_pts((v1.x, v1.y, v1.z), (v1.x + ax.x * 45.0, v1.y + ax.y * 45.0, v1.z + ax.z * 45.0), shell_r + 55.0, scr_r - 10.0))
        b.add("EQUIP_CS_VESSEL", ring_pts((v1.x, v1.y, v1.z), (ec_end.x, ec_end.y, ec_end.z), scr_r, scr_r - 45.0))
        for sr_f in (0.25, 0.50, 0.75, 0.96):
            rc_s = v1 + ax * (end_collar_len * sr_f)
            b.add("EQUIP_FLANGE", ring_pts((rc_s.x - ax.x * 24.0, rc_s.y - ax.y * 24.0, rc_s.z - ax.z * 24.0), (rc_s.x + ax.x * 24.0, rc_s.y + ax.y * 24.0, rc_s.z + ax.z * 24.0), scr_r + 40.0, scr_r - 20.0))
        hood_p1 = ec_end

    # Twin forged riding tires (轮带) w/ 12 mounting pad blocks, trunnion rollers, pillow blocks, thrust roller & C30 piers
    for idx_t, tf in enumerate(tire_fracs):
        tc = v0 + d * tf
        ta, tb = tc - ax * (0.5 * tire_w), tc + ax * (0.5 * tire_w)
        b.add("EQUIP_FLANGE", ring_pts((ta.x, ta.y, ta.z), (tb.x, tb.y, tb.z), tire_r, shell_r + 75.0))
        for k in range(12):
            ang = k * (2.0 * math.pi / 12.0)
            pm = tc + cq.Vector(math.cos(ang), 0.0, math.sin(ang)) * (shell_r + 42.0)
            b.add("EQUIP_FRAME", box_at(pm.x, pm.y, pm.z, 95.0, tire_w * 0.92, 95.0))

        # Twin trunnion rollers (托轮) + pillow-block bearings + bedplate + C30 concrete pier
        z_roller_ctr = tc.z - (tire_r + roller_r) * 0.72
        dx_r = (tire_r + roller_r) * 0.68
        z_pier_top = max(240.0, z_roller_ctr - roller_r - 220.0)
        pier_w = 2.0 * (dx_r + 580.0)
        pier_l = max(1350.0, tire_w * 3.0)
        embed_pts = [(ex, ey, 280.0) for ex in (-0.36 * pier_w, -0.14 * pier_w, 0.14 * pier_w, 0.36 * pier_w) for ey in (-0.32 * pier_l, 0.32 * pier_l)]
        b.add_concrete_plinth(tc.x, tc.y, 0.0, pier_w, pier_l, z_pier_top, embed_pts=embed_pts)
        b.add("EQUIP_FRAME", box_z(tc.x, tc.y, z_pier_top + 12.0, z_roller_ctr - roller_r + 10.0, 2.0 * (dx_r + 440.0), max(980.0, tire_w * 2.2)))
        for sx in (-dx_r, dx_r):
            r0 = cq.Vector(tc.x + sx, tc.y, z_roller_ctr) - ax * (0.58 * tire_w)
            r1 = cq.Vector(tc.x + sx, tc.y, z_roller_ctr) + ax * (0.58 * tire_w)
            b.add("EQUIP_FLANGE", cyl_pts((r0.x, r0.y, r0.z), (r1.x, r1.y, r1.z), roller_r))
            b.add("EQUIP_FRAME", cyl_pts((tc.x + sx, tc.y - tire_w * 1.05, z_roller_ctr), (tc.x + sx, tc.y + tire_w * 1.05, z_roller_ctr), 115.0))
            for sy_b in (-0.88 * tire_w, 0.88 * tire_w):
                b.add("EQUIP_FLANGE", box_z(tc.x + sx, tc.y + sy_b, z_roller_ctr - roller_r, z_roller_ctr + 160.0, 340.0, 240.0))
                b.add("EQUIP_BOLT", box_at(tc.x + sx + (1.0 if sx > 0 else -1.0) * 220.0, tc.y + sy_b, z_roller_ctr, 140.0, 60.0, 60.0))

        # Thrust wheel assembly (挡轮) on higher tire (idx_t == 0)
        if idx_t == 0:
            th_c = tb + ax * 85.0 - cq.Vector(0.0, 0.0, tire_r - 120.0)
            b.add("EQUIP_FLANGE", cyl_pts((th_c.x, th_c.y, th_c.z - 65.0), (th_c.x, th_c.y, th_c.z + 65.0), 220.0))
            b.add("EQUIP_FRAME", box_z(th_c.x, th_c.y, z_pier_top + 12.0, th_c.z - 65.0, 440.0, 440.0))

    # Girth gear (大齿轮) w/ spring mounting plates + gear pan
    gc = v0 + d * gear_frac
    ga, gb = gc - ax * (0.5 * gear_w), gc + ax * (0.5 * gear_w)
    b.add("EQUIP_CRUSHER", ring_pts((ga.x, ga.y, ga.z), (gb.x, gb.y, gb.z), gear_r, shell_r + 140.0))
    for k in range(12):
        ang = k * (2.0 * math.pi / 12.0)
        gp = gc + cq.Vector(math.cos(ang), 0.0, math.sin(ang)) * (shell_r + 80.0)
        b.add("EQUIP_FRAME", box_at(gp.x, gp.y, gp.z, 130.0, gear_w * 0.85, 130.0))
    b.add("EQUIP_FRAME", cyl_pts((ga.x, ga.y, ga.z), (gb.x, gb.y, gb.z), shell_r + 95.0))

    # Pinion + parallel ZLY/ZSY gearbox + Ex motor on dedicated C30 drive pier (exact DWG 14-bolt / 8-bolt pier)
    px = gc.x + drive_side * (gear_r + 225.0)
    pz = gc.z - 420.0
    p_dir_y = 1.0 if ax.y >= 0.0 else -1.0
    z_drv_pier = max(240.0, pz - 420.0)
    pier_cx = px + drive_side * 160.0
    pier_cy = gc.y + p_dir_y * 1050.0
    b.add_concrete_plinth(pier_cx, pier_cy, 0.0, 1450.0, 3200.0, z_drv_pier, n_bolts_xy=(2, 4))
    b.add("EQUIP_FRAME", box_z(pier_cx, pier_cy, z_drv_pier, pz - 260.0, 1180.0, 2950.0))

    b.add("EQUIP_CRUSHER", cyl_pts((px, gc.y - 0.55 * gear_w, pz), (px, gc.y + 0.55 * gear_w, pz), 264.0))
    for sy_p in (-0.95 * gear_w, 0.95 * gear_w):
        b.add("EQUIP_FLANGE", box_z(px, gc.y + sy_p, pz - 260.0, pz + 140.0, 340.0, 200.0))
    b.add("EQUIP_SAFETY", cyl_pts((px, gc.y + p_dir_y * 260.0, pz), (px, gc.y + p_dir_y * 580.0, pz), 155.0))
    gb_y = gc.y + p_dir_y * 1050.0
    b.add_gearbox(px + drive_side * 140.0, gb_y, pz, 780.0, 960.0, 580.0)
    mot_y0 = gb_y + p_dir_y * 640.0
    mot_y1 = mot_y0 + p_dir_y * (1020.0 if shell_r > 1150.0 else 800.0)
    mot_x = px + drive_side * 280.0
    b.add("EQUIP_SAFETY", cyl_pts((mot_x, gb_y + p_dir_y * 420.0, pz), (mot_x, mot_y0, pz), 130.0))
    b.add_motor((mot_x, mot_y0, pz), (mot_x, mot_y1, pz), od=(450.0 if shell_r > 1150.0 else 360.0), fin_count=16)

    # Stationary feed hood & discharge/screening hood
    # Feed hood at v0
    ex, ey, ez = v0.x, v0.y, v0.z
    hw, hl = shell_r * 2.28, 1180.0
    z_box_bot = max(420.0, ez - shell_r - 160.0)
    z_box_top = ez + shell_r + 380.0
    b.add_concrete_plinth(ex, ey, 0.0, hw + 280.0, hl + 220.0, 220.0, n_bolts_xy=(2, 2))
    for lx in (-0.42 * hw, 0.42 * hw):
        for ly in (-0.38 * hl, 0.38 * hl):
            b.add("EQUIP_FRAME", box_z(ex + lx, ey + ly, 220.0, z_box_bot, 170.0, 170.0))
    b.add("EQUIP_CS_VESSEL", box_z(ex, ey, z_box_bot, z_box_top, hw, hl))
    b.add("EQUIP_FLANGE", cyl_pts((ex, ey - 0.52 * hl, ez), (ex, ey + 0.52 * hl, ez), shell_r + 135.0))
    b.add("EQUIP_CABINET", box_at(ex + 0.5 * hw + 24.0, ey, ez, 48.0, 560.0, 720.0))
    b.add_flanged_collar((ex, ey, z_box_top - 20.0), (ex, ey, z_box_top + 320.0), 350.0, n_bolts=12)
    y_ch = ey + p_dir_y * (0.28 * hl)
    b.add("EQUIP_SS304", rect_frustum(ex, ey - p_dir_y * 220.0, ez + shell_r - 100.0, 580.0, 580.0, ex, y_ch, z_box_top + 480.0, 540.0, 540.0))
    b.add("EQUIP_FLANGE", box_at(ex, y_ch, z_box_top + 480.0, 640.0, 640.0, 42.0))

    # Discharge hood at p1 (with full enclosed rectangular screening box for M10120 per coater_ga.png)
    dx_e, dy_e, dz_e = (0.5 * (v1.x + hood_p1.x), 0.5 * (v1.y + hood_p1.y), 0.5 * (v1.z + hood_p1.z)) if has_screen_hood else (hood_p1.x, hood_p1.y, hood_p1.z)
    d_hl = max(1150.0, end_collar_len + 420.0) if has_screen_hood else 1150.0
    d_hw = shell_r * 2.38
    dz_bot = max(420.0, dz_e - shell_r - 180.0)
    dz_top = dz_e + shell_r + 360.0
    b.add_concrete_plinth(dx_e, dy_e, 0.0, d_hw + 260.0, d_hl + 220.0, 220.0, n_bolts_xy=(2, 2))
    for lx in (-0.42 * d_hw, 0.42 * d_hw):
        for ly in (-0.38 * d_hl, 0.38 * d_hl):
            b.add("EQUIP_FRAME", box_z(dx_e + lx, dy_e + ly, 220.0, dz_bot, 170.0, 170.0))
    b.add("EQUIP_CS_VESSEL", box_z(dx_e, dy_e, dz_bot, dz_top, d_hw, d_hl))
    b.add("EQUIP_CABINET", box_at(dx_e + 0.5 * d_hw + 24.0, dy_e, dz_e, 48.0, min(900.0, 0.6 * d_hl), 820.0))
    b.add("EQUIP_CABINET", box_at(dx_e - 0.5 * d_hw - 24.0, dy_e, dz_e, 48.0, min(900.0, 0.6 * d_hl), 820.0))
    b.add_flanged_collar((dx_e, dy_e, dz_top - 20.0), (dx_e, dy_e, dz_top + 280.0), 280.0, n_bolts=10)
    # Standard granule hopper chute (center) + oversize chute (far end for M10120)
    b.add("EQUIP_SS304", rect_frustum(dx_e, dy_e, 420.0, 600.0, 600.0, dx_e, dy_e, dz_bot, d_hw * 0.82, d_hl * 0.72))
    b.add("EQUIP_FLANGE", box_at(dx_e, dy_e, 420.0, 700.0, 700.0, 46.0))
    if has_screen_hood:
        y_oversize = dy_e + p_dir_y * (0.42 * d_hl + 180.0)
        b.add("EQUIP_SS304", rect_frustum(dx_e, y_oversize + p_dir_y * 120.0, 520.0, 380.0, 380.0, dx_e, y_oversize - p_dir_y * 160.0, dz_bot + 120.0, 480.0, 420.0))
        b.add("EQUIP_FLANGE", box_at(dx_e, y_oversize + p_dir_y * 120.0, 520.0, 460.0, 460.0, 36.0))
    return b


def build_enclosed_trommel(length_y: float, slope_deg: float, mirror_x: float = 1.0) -> PartBucket:
    """M10117 (7.45m) & M10118A/B (9.45m mirrored) enclosed rotary drum screens per 02_11_p1 & 02_11_p2.
    Local origin: (0, 0, Z=0 at anchor z_floor = +12.5m / +7.0m; ZERO concrete plinth).
    Strictly bounded within X in [-1500, +1500] (END-mounted drive!) so M10118A & M10118B keep 350mm clear gap.
    """
    b = PartBucket()
    frame_len = length_y - 700.0
    yc_f = -320.0
    y0_f = yc_f - 0.5 * frame_len
    y1_f = yc_f + 0.5 * frame_len
    n_bays = 4 if length_y < 8200.0 else 5

    # Flush steel column baseplates & heavy welded H200 perimeter box frame (Z=0..1740)
    col_ys = [y0_f + i * (frame_len / n_bays) for i in range(n_bays + 1)]
    for cy_c in col_ys:
        for sx in (-1410.0, 1410.0):
            b.add("EQUIP_FLANGE", box_z(sx, cy_c, 0.0, 24.0, 300.0, 300.0))
            b.add("EQUIP_FRAME", box_z(sx, cy_c, 24.0, 1740.0, 180.0, 180.0))
        b.add("EQUIP_FRAME", box_z(0.0, cy_c, 1600.0, 1740.0, 2980.0, 140.0))
    for sx in (-1410.0, 1410.0):
        b.add("EQUIP_FRAME", box_z(sx, yc_f, 24.0, 190.0, 180.0, frame_len))
        b.add("EQUIP_FRAME", box_z(sx, yc_f, 1600.0, 1740.0, 180.0, frame_len))

    # Full-length tapered V-shaped under-screen hopper (1460mm discharge slot) + 400mm coarse oversize chute
    fine_len = frame_len - 1400.0
    fine_yc = y0_f + 0.5 * (frame_len - 700.0)
    b.add("EQUIP_SS304", rect_frustum(0.0, fine_yc, 40.0, 1460.0, max(2400.0, fine_len - 380.0), 0.0, fine_yc, 1340.0, 2640.0, max(2800.0, fine_len)))
    b.add("EQUIP_FLANGE", box_at(0.0, fine_yc, 40.0, 1560.0, max(2480.0, fine_len - 300.0), 42.0))
    coarse_yc = y1_f - 320.0
    b.add("EQUIP_SS304", rect_frustum(0.0, coarse_yc, 40.0, 1460.0, 400.0, 0.0, coarse_yc, 1280.0, 2500.0, 620.0))
    b.add("EQUIP_FLANGE", box_at(0.0, coarse_yc, 40.0, 1560.0, 480.0, 42.0))

    # Visible inclined O2400 rotary screen drum (high @ -Y, low @ +Y, lowest point >= 280mm above Z=0)
    z_low = 1480.0
    z_high = z_low + (frame_len - 500.0) * math.tan(math.radians(slope_deg))
    d0 = (0.0, y0_f + 250.0, z_high)
    d1 = (0.0, y1_f - 250.0, z_low)
    vd0, vd1 = cq.Vector(*d0), cq.Vector(*d1)
    d_ax = (vd1 - vd0).normalized()
    b.add("EQUIP_SS304", cyl_pts(d0, d1, 1180.0))
    for tf in (0.18, 0.82):
        tc = vd0 + (vd1 - vd0) * tf
        ta, tb = tc - d_ax * 80.0, tc + d_ax * 80.0
        b.add("EQUIP_FLANGE", ring_pts((ta.x, ta.y, ta.z), (tb.x, tb.y, tb.z), 1255.0, 1160.0))
        for sx in (-940.0, 940.0):
            r_z = tc.z - 1020.0
            r0, r1 = cq.Vector(sx, tc.y, r_z) - d_ax * 95.0, cq.Vector(sx, tc.y, r_z) + d_ax * 95.0
            b.add("EQUIP_FLANGE", cyl_pts((r0.x, r0.y, r0.z), (r1.x, r1.y, r1.z), 210.0))
            b.add("EQUIP_FRAME", box_z(sx, tc.y, 190.0, r_z, 260.0, 420.0))

    # Removable bolted semi-octagonal upper dust hood (Z=1740..2938) w/ seam ribs & inspection doors
    hood_top_z = 2938.0
    b.add("EQUIP_SS304", box_z(0.0, yc_f, 1740.0, 2360.0, 2860.0, frame_len - 120.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, yc_f, 2360.0, 2860.0, frame_len - 120.0, 0.0, yc_f, hood_top_z, 1960.0, frame_len - 280.0))
    for cy_c in col_ys:
        b.add("EQUIP_FLANGE", box_z(0.0, cy_c, 1740.0, hood_top_z + 32.0, 2940.0, 48.0))
    for k in range(n_bays):
        yd = y0_f + (k + 0.5) * (frame_len / n_bays)
        for sx in (-1450.0, 1450.0):
            b.add("EQUIP_CABINET", box_at(sx, yd, 2040.0, 44.0, 920.0, 440.0))
    b.add_flanged_collar((0.0, yc_f + 400.0, hood_top_z - 20.0), (0.0, yc_f + 400.0, hood_top_z + 260.0), 230.0, n_bolts=12)

    # Asymmetric high-end (-Y) inclined feed chute (mirrors cleanly on M10118B)
    fx = -520.0 * mirror_x
    b.add("EQUIP_SS304", rect_frustum(fx, y0_f + 350.0, 2350.0, 620.0, 620.0, fx, y0_f - 120.0, 3180.0, 560.0, 560.0))
    b.add("EQUIP_FLANGE", box_at(fx, y0_f - 120.0, 3180.0, 660.0, 660.0, 44.0))

    # End-mounted (+Y) welded drive table + girth-gear/pinion + ZSY224/280 + 22/37kW motor (ALL strictly X in [-1460, +1460])
    drv_y0 = y1_f - 40.0
    drv_y1 = y1_f + 720.0
    drv_yc = 0.5 * (drv_y0 + drv_y1)
    for sx in (-1360.0, 1360.0):
        b.add("EQUIP_FLANGE", box_z(sx, drv_y1 - 80.0, 0.0, 24.0, 280.0, 280.0))
        b.add("EQUIP_FRAME", box_z(sx, drv_y1 - 80.0, 24.0, 1260.0, 160.0, 160.0))
    b.add("EQUIP_FRAME", box_z(0.0, drv_yc, 1140.0, 1280.0, 2880.0, 780.0))
    # Main output shaft + end driven gear + safety guard + offset ZSY gearbox & motor
    b.add("EQUIP_FLANGE", cyl_pts((0.0, y1_f - 250.0, z_low), (0.0, y1_f + 320.0, z_low), 115.0))
    b.add("EQUIP_CRUSHER", cyl_pts((0.0, y1_f + 220.0, z_low), (0.0, y1_f + 350.0, z_low), 460.0))
    gx = -480.0 * mirror_x
    b.add("EQUIP_SAFETY", box_at(0.5 * gx, y1_f + 285.0, z_low, abs(gx) + 920.0, 190.0, 960.0))
    b.add_gearbox(gx, y1_f + 460.0, 1540.0, 520.0, 580.0, 480.0)
    mx = -1120.0 * mirror_x
    b.add("EQUIP_SAFETY", cyl_pts((gx, y1_f + 460.0, 1540.0), (mx + 220.0 * mirror_x, y1_f + 460.0, 1540.0), 110.0))
    b.add_motor((mx + 240.0 * mirror_x, y1_f + 460.0, 1540.0), (mx, y1_f + 20.0, 1540.0), od=360.0, fin_count=16)
    return b


def build_vibrating_screen_lgps() -> PartBucket:
    """M10105..M10108 LGPS1530-1s (1 master reused 4x) per signed drawing 25_6_p1 & site photos.
    Local origin: (0, 0, Z=0 at DK_ROOF_WEST slab opening center).
    High feed end at -Y (faces L10101..04); screen slopes ~32 deg down toward +Y (coarse snout).
    """
    b = PartBucket()
    slope_deg = 32.0
    ang = math.radians(slope_deg)
    ca, sa = math.cos(ang), math.sin(ang)

    # Flush steel base pads straddling 2700x2700 hole (span 1442 X x 2780 Y; ZERO concrete plinth)
    for sx in (-721.0, 721.0):
        for sy in (-1390.0, 1390.0):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 24.0, 260.0, 260.0))
            b.add("EQUIP_BOLT", box_z(sx - 80.0, sy - 80.0, 24.0, 48.0, 24.0, 24.0))
            b.add("EQUIP_BOLT", box_z(sx + 80.0, sy + 80.0, 24.0, 48.0, 24.0, 24.0))

    # Trapezoidal structural side frame (tall rear legs @ Y=-1390, short front legs @ Y=+1390, longitudinal ties)
    for sx in (-721.0, 721.0):
        b.add("EQUIP_FRAME", box_z(sx, -1390.0, 24.0, 2280.0, 140.0, 140.0))
        b.add("EQUIP_FRAME", box_z(sx, 1390.0, 24.0, 720.0, 140.0, 140.0))
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 60.0, 180.0, 110.0, 2780.0))
        b.add("EQUIP_FRAME", cyl_pts((sx, -1350.0, 180.0), (sx, -450.0, 1450.0), 42.0))
        b.add("EQUIP_FRAME", cyl_pts((sx, 1350.0, 180.0), (sx, 550.0, 920.0), 42.0))
    for sy in (-1390.0, 1390.0):
        b.add("EQUIP_FRAME", box_z(0.0, sy, 60.0, 180.0, 1300.0, 120.0))
    b.add("EQUIP_FRAME", box_z(0.0, -1390.0, 2140.0, 2280.0, 1560.0, 130.0))

    # Sloped dark-grey enclosed screen body rotated -32 deg around X (high @ -Y, low @ +Y)
    # Pivot center at (0, 0, 1520) gives Z~2300 @ Y=-1250 and Z~740 @ Y=+1250
    pivot_z = 1520.0
    screen_len = 2900.0
    screen_w = 1612.0
    body_h = 560.0

    def _xform_sloped(s: cq.Shape) -> cq.Shape:
        return s.rotate(cq.Vector(0, 0, 0), cq.Vector(1, 0, 0), -slope_deg).translate(cq.Vector(0.0, 0.0, pivot_z))

    # Main enclosed side-framed screen box
    main_box = cq.Solid.makeBox(screen_w, screen_len, body_h).translate(
        cq.Vector(-0.5 * screen_w, -0.5 * screen_len, -0.5 * body_h)
    )
    b.add("EQUIP_FRAME", _xform_sloped(main_box))

    # Side perimeter stiffening flange ribs
    for sx_rim in (-0.5 * screen_w - 18.0, 0.5 * screen_w + 18.0):
        rim_top = cq.Solid.makeBox(36.0, screen_len + 40.0, 48.0).translate(
            cq.Vector(sx_rim - 18.0, -0.5 * screen_len - 20.0, 0.5 * body_h - 48.0)
        )
        rim_bot = cq.Solid.makeBox(36.0, screen_len + 40.0, 48.0).translate(
            cq.Vector(sx_rim - 18.0, -0.5 * screen_len - 20.0, -0.5 * body_h)
        )
        b.add("EQUIP_FLANGE", _xform_sloped(rim_top), _xform_sloped(rim_bot))

    # Two flat hinged ribbed top dust-cover panels + black grab handles (NO top vibrators!)
    panel_l = 1280.0
    for py_c in (-690.0, 690.0):
        panel = cq.Solid.makeBox(screen_w - 60.0, panel_l, 42.0).translate(
            cq.Vector(-0.5 * (screen_w - 60.0), py_c - 0.5 * panel_l, 0.5 * body_h)
        )
        b.add("EQUIP_FRAME", _xform_sloped(panel))
        for ry in (-420.0, -140.0, 140.0, 420.0):
            rib = cq.Solid.makeBox(screen_w - 100.0, 28.0, 26.0).translate(
                cq.Vector(-0.5 * (screen_w - 100.0), py_c + ry - 14.0, 0.5 * body_h + 42.0)
            )
            b.add("EQUIP_FLANGE", _xform_sloped(rib))
        for hx in (-520.0, 520.0):
            hdl = cq.Solid.makeBox(26.0, 110.0, 46.0).translate(
                cq.Vector(hx - 13.0, py_c + 0.5 * panel_l - 150.0, 0.5 * body_h + 42.0)
            )
            b.add("EQUIP_RUBBER", _xform_sloped(hdl))

    # 5 pairs of side-mounted red/orange angled vibrators + white circular bolted inspection ports
    for k in range(5):
        vy = -1040.0 + k * 520.0
        for sgn in (-1.0, 1.0):
            # Angled vibrator bracket & red/orange housing along side plate
            vib_brk = box_at(sgn * (0.5 * screen_w + 55.0), vy - 90.0, 20.0, 110.0, 180.0, 130.0)
            vib_cyl = (
                cq.Solid.makeCylinder(74.0, 210.0, cq.Vector(0, 0, -105.0), cq.Vector(0, 0, 1))
                .rotate(cq.Vector(0, 0, 0), cq.Vector(0, 1, 0), sgn * 72.0)
                .rotate(cq.Vector(0, 0, 0), cq.Vector(1, 0, 0), 25.0)
                .translate(cq.Vector(sgn * (0.5 * screen_w + 135.0), vy - 90.0, 10.0))
            )
            b.add("EQUIP_FRAME", _xform_sloped(vib_brk))
            b.add("EQUIP_VALVE", _xform_sloped(vib_cyl))

            # White circular inspection port ring & lid between vibrators
            port_y = vy + 180.0
            if port_y < 1260.0:
                p0 = (sgn * 0.5 * screen_w, port_y, 70.0)
                p1 = (sgn * (0.5 * screen_w + 38.0), port_y, 70.0)
                p2 = (sgn * (0.5 * screen_w + 56.0), port_y, 70.0)
                b.add("EQUIP_FLANGE", _xform_sloped(cyl_pts(p0, p1, 112.0)))
                b.add("EQUIP_CABINET", _xform_sloped(cyl_pts(p1, p2, 92.0)))

    # Upper triangular/trapezoidal steel feed hood @ high -Y end + corner vibrator
    b.add("EQUIP_FRAME", rect_frustum(0.0, -1180.0, 2260.0, screen_w, 720.0, 0.0, -1120.0, 2900.0, 560.0, 460.0))
    b.add("EQUIP_FLANGE", box_at(0.0, -1120.0, 2900.0, 620.0, 520.0, 42.0))
    b.add("EQUIP_VALVE", cyl_pts((-940.0, -1240.0, 2420.0), (-740.0, -1240.0, 2420.0), 75.0))

    # 45 deg brushed-stainless feed chute rising from screen top hood to L10101..04 head discharge (@ y=-2255, z=3780)
    b.add("EQUIP_SS304", rect_frustum(0.0, -1120.0, 2900.0, 520.0, 440.0, 0.0, -2255.0, 3780.0, 520.0, 440.0))
    b.add("EQUIP_FLANGE", box_at(0.0, -2255.0, 3780.0, 600.0, 520.0, 48.0))

    # Front trapezoidal coarse-discharge snout (+Y) w/ hinged inspection door, blue clamps & red latches
    b.add("EQUIP_FRAME", rect_frustum(0.0, 1520.0, 500.0, screen_w, 460.0, 0.0, 1550.0, -100.0, 480.0, 380.0))
    b.add("EQUIP_FRAME", box_z(0.0, 1620.0, 500.0, 1020.0, screen_w, 560.0))
    b.add("EQUIP_CABINET", box_at(0.0, 1915.0, 760.0, screen_w - 80.0, 40.0, 460.0))
    for sgn in (-1.0, 1.0):
        for bz in (630.0, 880.0):
            b.add("EQUIP_MOTOR", box_at(sgn * (0.5 * screen_w - 30.0), 1920.0, bz, 80.0, 95.0, 68.0))
        b.add("EQUIP_VALVE", box_at(sgn * (0.5 * screen_w + 35.0), 1780.0, 755.0, 65.0, 120.0, 85.0))

    # Integrated deep V-shaped under-screen fine hopper dropping cleanly inside DK_ROOF_WEST hole 12..15
    v_top_y = -0.25 * screen_len
    b.add("EQUIP_FRAME", rect_frustum(0.0, 120.0, -220.0, 720.0, 1180.0, 0.0, 0.0, 840.0, screen_w - 80.0, 2400.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 120.0, -220.0, 820.0, 1280.0, 45.0))
    return b


def build_gyratory_screen() -> PartBucket:
    """M10119 WFBS-H-2050 suspended planar gyratory screen per signed drawing 27_8_p1.png.
    Local origin: (0, 0, Z=0 at +7.0m slab; ZERO concrete plinth, 4 flush embed plates + overhead portal + wire ropes).
    """
    b = PartBucket()
    px, py, h_top = 1552.5, 3320.0, 1995.0

    # 4 corner flush embed plates (300x300x20) + 4 H180 steel portal columns + overhead suspension beams
    for sx in (-px, px):
        for sy in (-py, py):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 20.0, 300.0, 300.0))
            b.add("EQUIP_BOLT", hex_bolt(sx - 95.0, sy - 95.0, 20.0, r=9.0, h=18.0))
            b.add("EQUIP_BOLT", hex_bolt(sx + 95.0, sy + 95.0, 20.0, r=9.0, h=18.0))
            b.add("EQUIP_FRAME", box_z(sx, sy, 20.0, h_top, 180.0, 180.0))
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 1835.0, h_top, 150.0, 2.0 * py))
    for sy in (-py, py):
        b.add("EQUIP_FRAME", box_z(0.0, sy, 1835.0, 2011.0, 3355.0, 180.0))
        b.add("EQUIP_FRAME", box_z(0.0, sy, 110.0, 240.0, 2.0 * px - 180.0, 130.0))

    # Suspended 5-deg tilted SS304 screen box (2000W x 5000L x 520H), high @ -Y, low @ +Y
    tilt_deg = 5.0
    ang = math.radians(tilt_deg)
    pivot_z = 1180.0

    def _xform(s: cq.Shape) -> cq.Shape:
        return s.rotate(cq.Vector(0, 0, 0), cq.Vector(1, 0, 0), -tilt_deg).translate(cq.Vector(0.0, 0.0, pivot_z))

    box_w, box_l, box_h = 2000.0, 5000.0, 520.0
    body = cq.Solid.makeBox(box_w, box_l, box_h).translate(cq.Vector(-0.5 * box_w, -0.5 * box_l, -0.5 * box_h))
    b.add("EQUIP_SS304", _xform(body))
    for sz_rim in (0.5 * box_h - 32.0, -0.5 * box_h):
        rim = cq.Solid.makeBox(box_w + 140.0, box_l + 140.0, 36.0).translate(
            cq.Vector(-0.5 * (box_w + 140.0), -0.5 * (box_l + 140.0), sz_rim)
        )
        b.add("EQUIP_FLANGE", _xform(rim))

    # 6 bolted rectangular top inspection covers + black grab handles (2x3 grid)
    for cx_cov in (-460.0, 460.0):
        for cy_cov in (-1250.0, 0.0, 1250.0):
            cov = cq.Solid.makeBox(640.0, 1020.0, 34.0).translate(cq.Vector(cx_cov - 320.0, cy_cov - 510.0, 0.5 * box_h))
            hdl = cq.Solid.makeBox(120.0, 36.0, 38.0).translate(cq.Vector(cx_cov - 60.0, cy_cov - 18.0, 0.5 * box_h + 34.0))
            b.add("EQUIP_CABINET", _xform(cov))
            b.add("EQUIP_RUBBER", _xform(hdl))

    # 4 wire suspension ropes + turnbuckles hanging screen box corners from overhead portal beams
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            top_pt = (sx * 1240.0, sy * 2980.0, 1835.0)
            b.add("EQUIP_FLANGE", box_at(top_pt[0], top_pt[1], 1805.0, 140.0, 140.0, 90.0))
            box_y = sy * 2220.0
            box_z_w = pivot_z - box_y * math.sin(ang) + 220.0
            bot_pt = (sx * 1160.0, box_y, box_z_w)
            b.add("EQUIP_FRAME", box_at(sx * 1080.0, box_y, box_z_w - 40.0, 240.0, 180.0, 85.0))
            b.add("EQUIP_FLANGE", cyl_pts(bot_pt, top_pt, 18.0))
            mid_pt0 = (0.65 * bot_pt[0] + 0.35 * top_pt[0], 0.65 * bot_pt[1] + 0.35 * top_pt[1], 0.65 * bot_pt[2] + 0.35 * top_pt[2])
            mid_pt1 = (0.45 * bot_pt[0] + 0.55 * top_pt[0], 0.45 * bot_pt[1] + 0.55 * top_pt[1], 0.45 * bot_pt[2] + 0.55 * top_pt[2])
            b.add("EQUIP_SAFETY", cyl_pts(mid_pt0, mid_pt1, 36.0))

    # High-end O320 feed inlet w/ flexible sleeve + low-end dual O320/O300 outlets
    z_hi = pivot_z + 2100.0 * math.sin(ang) + 0.5 * box_h
    b.add("EQUIP_RUBBER", cyl_pts((0.0, -2100.0, z_hi), (0.0, -2100.0, z_hi + 160.0), 168.0))
    b.add_flanged_collar((0.0, -2100.0, z_hi + 150.0), (0.0, -2100.0, z_hi + 320.0), 160.0, n_bolts=8)

    z_lo1 = pivot_z - 1950.0 * math.sin(ang) - 0.5 * box_h
    z_lo2 = pivot_z - 2380.0 * math.sin(ang) - 0.5 * box_h
    b.add_flanged_collar((0.0, 1950.0, z_lo1 + 40.0), (0.0, 1950.0, max(160.0, z_lo1 - 440.0)), 160.0, n_bolts=8)
    b.add_flanged_collar((0.0, 2380.0, z_lo2 + 40.0), (0.0, 2380.0, max(160.0, z_lo2 - 440.0)), 150.0, n_bolts=8)

    # High-end rotary eccentric counterweight flywheel housing + belt guard + vertical 15kW Ex motor
    z_drv_top = pivot_z + 2050.0 * math.sin(ang) - 0.5 * box_h + 20.0
    z_drv_bot = max(280.0, z_drv_top - 520.0)
    b.add("EQUIP_CRUSHER", cyl_pts((0.0, -2050.0, z_drv_bot), (0.0, -2050.0, z_drv_top), 310.0))
    b.add("EQUIP_SAFETY", box_at(-420.0, -2050.0, z_drv_bot + 160.0, 960.0, 380.0, 160.0))
    b.add("EQUIP_FRAME", box_at(-460.0, -2050.0, z_drv_top - 40.0, 820.0, 420.0, 75.0))
    b.add_motor((-820.0, -2050.0, z_drv_top), (-820.0, -2050.0, z_drv_bot - 60.0), od=310.0, fin_count=14)
    return b


def build_bulk_flow_cooler() -> PartBucket:
    """E10101 B-C3138Z383 bulk-flow plate cooler per signed drawings 14_2_p1 & 17_22_p1 (Rev D).
    Local origin: (0, 0, Z=0 at +12.5m slab; 4-column frame Z=0..2440, 3 stacked plate banks Z=2440..11050, hood -> 12800).
    """
    b = PartBucket()
    # 4-column braced steel frame down to +12.5m slab + heavy top load-bearing girder (F1..F4 = 35t)
    b.add_steel_support_frame(0.0, 0.0, 0.0, 2440.0, 1960.0, 1620.0, col_sz=200.0, diagonal_brace=True)
    b.add("EQUIP_FRAME", box_at(0.0, 0.0, 2440.0, 2060.0, 1720.0, 160.0))

    # Bottom mass-flow discharge hopper (Z=1000..2440, B3 1098x547 outlet, B4 Ø159 feeder vent)
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, 1000.0, 1098.0, 547.0, 0.0, 0.0, 2440.0, 1436.0, 1018.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, 1000.0, 1238.0, 687.0, 55.0))
    b.add("EQUIP_VALVE", box_at(0.0, 420.0, 1280.0, 520.0, 260.0, 220.0))
    b.add_flanged_collar((0.0, -520.0, 1890.0), (0.0, -820.0, 1890.0), 80.0, n_bolts=8)

    # 3 bolted heat-exchanger plate-bank modules (2870mm each: 2440..5310, 5310..8180, 8180..11050)
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 2440.0, 11050.0, 1586.0, 1258.0))
    for cx_c in (-760.0, 760.0):
        for cy_c in (-600.0, 600.0):
            b.add("EQUIP_FRAME", box_z(cx_c, cy_c, 2440.0, 11050.0, 110.0, 110.0))
    for k in range(4):
        zf = 2440.0 + k * 2870.0
        b.add("EQUIP_FLANGE", box_at(0.0, 0.0, zf, 1760.0, 1430.0, 80.0))
    for m in range(3):
        zm0 = 2440.0 + m * 2870.0
        for g_off in (950.0, 1920.0):
            b.add("EQUIP_FRAME", box_at(0.0, 0.0, zm0 + g_off, 1660.0, 1340.0, 70.0))
        # Double-leaf inspection doors on +Y & -Y faces (Door Swing per 17_22_p1)
        for sy_d in (-648.0, 648.0):
            for dx_leaf in (-310.0, 310.0):
                b.add("EQUIP_CABINET", box_at(dx_leaf, sy_d, zm0 + 1435.0, 560.0, 42.0, 1780.0))
                b.add("EQUIP_VALVE", box_at(dx_leaf * 0.25, sy_d + (28.0 if sy_d > 0 else -28.0), zm0 + 1435.0, 45.0, 24.0, 110.0))

    # 3 tiers of 4-corner Limit Guide / Tie-Back Lugs (Z1, Z2, Z3)
    for zl in (4348.0, 7218.0, 9650.0):
        for sx in (-890.0, 890.0):
            for sy in (-710.0, 710.0):
                b.add("EQUIP_FLANGE", box_at(sx, sy, zl, 240.0, 180.0, 95.0))

    # Twin vertical DN100 cooling water manifolds (A3/B2) + A2 DN80 purge air + 3 per-bank branch headers
    for hy, is_in in ((-360.0, True), (360.0, False)):
        b.add("EQUIP_FLANGE", cyl_pts((-990.0, hy, 1850.0), (-990.0, hy, 10850.0), 60.0))
        b.add_flanged_collar((-990.0, hy, 2000.0 if is_in else 10700.0), (-1240.0, hy, 2000.0 if is_in else 10700.0), 57.0, n_bolts=8)
        for m in range(3):
            zb = 2820.0 + m * 2870.0 + (0.0 if is_in else 2100.0)
            b.add("EQUIP_FLANGE", cyl_pts((-990.0, hy, zb), (-790.0, hy, zb), 42.0))
            b.add("EQUIP_VALVE", box_at(-890.0, hy, zb, 75.0, 90.0, 95.0))
    b.add("EQUIP_SS304", cyl_pts((-990.0, 0.0, 2600.0), (-990.0, 0.0, 10800.0), 44.0))
    b.add_flanged_collar((-990.0, 0.0, 2600.0), (-1220.0, 0.0, 2600.0), 45.0, n_bolts=8)
    for z_t in (3900.0, 6800.0, 9600.0):
        b.add("EQUIP_FLANGE", cyl_pts((-990.0, 0.0, z_t), (-790.0, 0.0, z_t), 34.0))

    # Top pyramidal transition hood (Z=11050..12562) + A1 O406 Product In + B1 O325 Vent + C1 door + L1 probe
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, 11050.0, 1586.0, 1258.0, 0.0, 0.0, 12562.0, 520.0, 520.0))
    b.add_flanged_collar((0.0, 0.0, 12540.0), (0.0, 0.0, 12800.0), 203.0, n_bolts=12)
    b.add_flanged_collar((420.0, 0.0, 11750.0), (880.0, 0.0, 12050.0), 162.0, n_bolts=12)
    b.add_flanged_collar((-330.0, 0.0, 11950.0), (-330.0, 0.0, 12320.0), 44.0, n_bolts=4)
    b.add("EQUIP_CABINET", box_at(0.0, -520.0, 11720.0, 520.0, 42.0, 580.0))
    return b


def build_evap_cooler_t10102() -> PartBucket:
    """T10102 FHCS-3726C closed cooling tower per signed drawing 08_16_p1.jpeg.
    Local origin: (0, 0, Z=0 at +18.3m slab; 4100L x 2600W x 3900H + top fan guards to 4120).
    DN150 HG/T20592-2009 process nozzles A/B + 2.2kW spray pump on -X end facing P10102A/B.
    """
    b = PartBucket()
    # Two C30 concrete strip curbs (Y=+-1125) + steel channel base skid
    for sy in (-1125.0, 1125.0):
        b.add_concrete_plinth(175.0, sy, 0.0, 4160.0, 360.0, 200.0, n_bolts_xy=(4, 2))
    b.add("EQUIP_FRAME", box_z(175.0, 0.0, 200.0, 300.0, 4100.0, 2600.0))

    # Main box Z=300..3850 centered at X=+175 (width 3750 along X: [-1700, +2050]); -X bay [-2050, -1700] holds piping & pump
    bx = 175.0
    b.add("EQUIP_FRAME", box_z(bx, 0.0, 300.0, 920.0, 3750.0, 2600.0))
    # Louvered intake section Z=920..2050 (recessed dark core + 7 angled louver slats along Y=+-1300)
    b.add("EQUIP_RUBBER", box_z(bx, 0.0, 920.0, 2050.0, 3620.0, 2460.0))
    for k in range(7):
        zl = 1000.0 + k * 155.0
        for sy_l in (-1290.0, 1290.0):
            b.add("EQUIP_SS304", box_at(bx, sy_l, zl, 3550.0, 68.0, 42.0))
    for px_m in (-1640.0, -450.0, 800.0, 1990.0):
        b.add("EQUIP_FRAME", box_z(px_m, 0.0, 300.0, 3850.0, 120.0, 2640.0))

    # Upper heat-exchanger coil casing Z=2050..3850 + -X access door + e/f/g nozzles + 2.2kW spray pump & DN150 A/B manifold
    b.add("EQUIP_CS_VESSEL", box_z(bx, 0.0, 2050.0, 3850.0, 3750.0, 2600.0))
    b.add("EQUIP_CABINET", box_at(-1715.0, 560.0, 1650.0, 40.0, 640.0, 1180.0))
    # External 2.2kW spray circulation pump + vertical spray riser + DN150 RF nozzles A & B on -X piping end
    b.add("EQUIP_FRAME", box_z(-1920.0, -480.0, 200.0, 380.0, 460.0, 540.0))
    b.add_motor((-1880.0, -760.0, 540.0), (-1880.0, -340.0, 540.0), od=240.0, fin_count=12)
    b.add("EQUIP_SS304", cyl_pts((-1880.0, -280.0, 540.0), (-1880.0, -280.0, 3150.0), 65.0))
    b.add("EQUIP_SS304", cyl_pts((-1880.0, -280.0, 3150.0), (-1680.0, -280.0, 3150.0), 65.0))
    # Main coil A (inlet DN150 @ Z=1680) & B (outlet DN150 @ Z=3420) facing -X toward P10102A/B
    b.add_flanged_collar((-1680.0, -820.0, 1680.0), (-2080.0, -820.0, 1680.0), 84.0, n_bolts=8)
    b.add_flanged_collar((-1680.0, 820.0, 3420.0), (-2080.0, 820.0, 3420.0), 84.0, n_bolts=8)
    b.add("EQUIP_FLANGE", cyl_pts((-1920.0, -820.0, 1680.0), (-1920.0, -820.0, 3420.0), 84.0))
    b.add_flanged_collar((-1680.0, 1060.0, 520.0), (-1920.0, 1060.0, 520.0), 30.0, n_bolts=4)
    b.add_flanged_collar((-1680.0, 1060.0, 740.0), (-1920.0, 1060.0, 740.0), 30.0, n_bolts=4)

    # Twin top 5.5kW axial exhaust fans w/ FRP shrouds, blades & concentric wire safety grilles
    for fx in (-760.0, 1110.0):
        b.add("EQUIP_FRP", ring_pts((fx, 0.0, 3850.0), (fx, 0.0, 4090.0), 810.0, 755.0))
        b.add("EQUIP_SAFETY", ring_pts((fx, 0.0, 4090.0), (fx, 0.0, 4125.0), 835.0, 775.0))
        b.add("EQUIP_MOTOR", cyl_pts((fx, 0.0, 3620.0), (fx, 0.0, 4020.0), 175.0))
        for rg in (320.0, 540.0, 730.0):
            b.add("EQUIP_FLANGE", ring_pts((fx, 0.0, 4085.0), (fx, 0.0, 4105.0), rg + 12.0, rg - 12.0))
        b.add("EQUIP_FLANGE", box_at(fx, 0.0, 4095.0, 1520.0, 24.0, 22.0))
        b.add("EQUIP_FLANGE", box_at(fx, 0.0, 4095.0, 24.0, 1520.0, 22.0))
        for ba in (0.0, 90.0):
            b.add("EQUIP_SS304", box_at(fx, 0.0, 3920.0, 1340.0, 160.0, 28.0, yaw_deg=ba))
    b.add_caged_ladder(2125.0, 0.0, 0.0, 3850.0, (1.0, 0.0))
    return b


def build_twin_roll_crusher() -> PartBucket:
    """SGY-6080 twin-roll crusher (1 master reused 4x: M10101..M10104) per drawing 23_4_p1.
    Local origin: (0, 0, Z=0 directly ON DK_PLAT_M10101..04 @ -2200; ZERO concrete plinth).
    """
    b = PartBucket()
    # Welded channel steel skid (1862x876 crusher/gear + stepped motor tail -> X=-1960..+580)
    b.add("EQUIP_FLANGE", box_z(-690.0, 0.0, 0.0, 20.0, 2540.0, 876.0))
    for sy in (-388.0, 388.0):
        b.add("EQUIP_FRAME", box_z(-690.0, sy, 20.0, 160.0, 2540.0, 100.0))
    for kx in (-1880.0, -1160.0, -440.0, 0.0, 500.0):
        b.add("EQUIP_FRAME", box_z(kx, 0.0, 20.0, 160.0, 110.0, 820.0))

    # Main 840x750x500 twin-roll crusher casing centered under M10105..08 hole (X=0, Y=0)
    b.add("EQUIP_CRUSHER", box_z(0.0, 0.0, 160.0, 660.0, 840.0, 750.0))
    # Twin horizontal roll end-bearing housings & circular bolted end caps on Y=±375 faces
    for rx in (-195.0, 195.0):
        b.add("EQUIP_FLANGE", cyl_pts((rx, -435.0, 410.0), (rx, 435.0, 410.0), 165.0))
        b.add("EQUIP_BOLT", cyl_pts((rx, -455.0, 410.0), (rx, 455.0, 410.0), 92.0))
    # Tension spring adjuster rods on crusher side
    for sx in (-465.0, 465.0):
        b.add("EQUIP_SAFETY", cyl_pts((sx, -240.0, 410.0), (sx, 240.0, 410.0), 34.0))

    # Upper hollow flared feeding funnel (漏斗) rising from crusher throat (Z_local=660, 840x750)
    # up to EL ±0.000 pit slab 2700x2700mm opening (Z_local=2200), topped with heavy-duty open-mesh steel grating (钢格栅)
    outer_f = rect_frustum(0.0, 0.0, 660.0, 872.0, 782.0, 0.0, 0.0, 2175.0, 2660.0, 2660.0)
    inner_f = rect_frustum(0.0, 0.0, 650.0, 840.0, 750.0, 0.0, 0.0, 2185.0, 2628.0, 2628.0)
    hollow_hopper = outer_f.cut(inner_f)
    hopper_solids = hollow_hopper.Solids() if hasattr(hollow_hopper, "Solids") and hollow_hopper.Solids() else [hollow_hopper]
    valid_hopper = [s for s in hopper_solids if s.isValid() and s.Volume() > 1e5]
    if valid_hopper:
        for s in valid_hopper:
            b.add("EQUIP_SS304", s)
    else:
        # Clean 4-plate fallback if boolean cut fails
        for sx in (-1.0, 1.0):
            b.add("EQUIP_SS304", box_z(sx * 870.0, 0.0, 660.0, 2175.0, 18.0, 2200.0))
        for sy in (-1.0, 1.0):
            b.add("EQUIP_SS304", box_z(0.0, sy * 845.0, 660.0, 2175.0, 2200.0, 18.0))
    # Mid-height exterior angle stiffener collar at Z_local=1420 (stays outside hopper wall)
    for sx in (-910.0, 910.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 1395.0, 1445.0, 60.0, 1880.0))
    for sy in (-910.0, 910.0):
        b.add("EQUIP_FRAME", box_z(0.0, sy, 1395.0, 1445.0, 1760.0, 60.0))
    # Top hollow curb angle frame overlapping the 2700x2700 slab opening (outer 2820x2820, inner mouth 2620x2620)
    for sx in (-1360.0, 1360.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 2175.0, 2235.0, 100.0, 2820.0))
    for sy in (-1360.0, 1360.0):
        b.add("EQUIP_FRAME", box_z(0.0, sy, 2175.0, 2235.0, 2620.0, 100.0))
    # Inner grating seat angle ledges (2620 clear mouth -> 45mm inward lip)
    for sx in (-1290.0, 1290.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 2158.0, 2178.0, 50.0, 2620.0))
    for sy in (-1290.0, 1290.0):
        b.add("EQUIP_FRAME", box_z(0.0, sy, 2158.0, 2178.0, 2540.0, 50.0))
    # Open-mesh heavy-duty steel grating (21 Y bearing bars @120mm + 17 X cross bars @150mm + 2 under-ribs)
    for i in range(21):
        b.add("STEEL_GRATING", box_z(-1200.0 + 120.0 * i, 0.0, 2178.0, 2222.0, 12.0, 2610.0))
    for j in range(17):
        b.add("STEEL_GRATING", box_z(0.0, -1200.0 + 150.0 * j, 2190.0, 2220.0, 2610.0, 10.0))
    for rx in (-660.0, 660.0):
        b.add("EQUIP_FRAME", box_z(rx, 0.0, 2110.0, 2178.0, 36.0, 2610.0))

    # Lower inclined sheet-metal chute (铁皮斗) connecting crusher bottom discharge -> L10101..04 boot inlet (+Y local)
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, 160.0, 840.0, 720.0, 0.0, 120.0, -480.0, 640.0, 560.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 120.0, -480.0, 640.0, 560.0, 0.0, 1850.0, -2340.0, 520.0, 340.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 1850.0, -2340.0, 620.0, 420.0, 40.0))

    # Drive train in -X: low-speed coupling, ZSY180 ribbed horizontal gearbox, high-speed coupling, YE5-4-18.5kW Ex motor
    b.add("EQUIP_SAFETY", cyl_pts((-600.0, 160.0, 400.0), (-420.0, 160.0, 400.0), 118.0))
    b.add_gearbox(-820.0, 160.0, 400.0, 440.0, 380.0, 400.0)
    b.add("EQUIP_SAFETY", cyl_pts((-1180.0, 160.0, 400.0), (-1040.0, 160.0, 400.0), 102.0))
    b.add_motor((-1180.0, 160.0, 400.0), (-1860.0, 160.0, 400.0), od=360.0, fin_count=16)
    return b


def build_vertical_cage_crusher() -> PartBucket:
    """LP1000 vertical crusher (1 master reused 4x: M10109..M10112) per drawing 22_3_p1.
    Local origin: (0, 0, Z=0 directly ON DK_PLAT_M10109..12 @ -2800; ZERO concrete plinth).
    """
    b = PartBucket()
    # 4 flush baseplates & vertical frame columns (1600mm top beam; fits 1000x1200 DK_PLAT_M10109..12)
    for sx in (-410.0, 410.0):
        for sy in (-440.0, 440.0):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 18.0, 170.0, 170.0))
            b.add("EQUIP_FRAME", box_z(sx, sy, 18.0, 1600.0, 100.0, 100.0))
    # Lower collar & top perimeter support ring frame
    for sy in (-440.0, 440.0):
        b.add("EQUIP_FRAME", box_z(0.0, sy, 1480.0, 1600.0, 1060.0, 110.0))
        b.add("EQUIP_FRAME", box_z(0.0, sy, 20.0, 120.0, 820.0, 90.0))
    for sx in (-410.0, 410.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 1480.0, 1600.0, 110.0, 1060.0))

    # Vertical Ø1000 x 900mm cylindrical crushing drum (Z=0..900) + top/bottom bolted flange bands
    b.add("EQUIP_CRUSHER", cyl_pts((0.0, 0.0, 0.0), (0.0, 0.0, 900.0), 500.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, 0.0), (0.0, 0.0, 45.0), 555.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, 855.0), (0.0, 0.0, 900.0), 555.0))
    b.add("EQUIP_CABINET", box_at(0.0, -510.0, 450.0, 380.0, 40.0, 480.0))

    # 400mm conical discharge funnel extending DOWN (Z=-400..0) through platform center hole into L10105..08
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, -400.0), (0.0, 0.0, 0.0), 200.0, 500.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, -400.0), (0.0, 0.0, -355.0), 235.0))

    # Top eccentric 380x650 rectangular feed inlet hopper (Z=900..1180)
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, 900.0, 940.0, 940.0, 220.0, 0.0, 1180.0, 380.0, 650.0))
    b.add("EQUIP_FLANGE", box_at(220.0, 0.0, 1180.0, 460.0, 730.0, 38.0))

    # Top bearing pedestal + horizontal V-belt pulley guard + side-mounted vertical 4-45kW Ex motor
    b.add("EQUIP_FRAME", cyl_pts((0.0, 0.0, 900.0), (0.0, 0.0, 1620.0), 135.0))
    b.add("EQUIP_FRAME", box_z(-560.0, 0.0, 680.0, 1600.0, 480.0, 540.0))
    b.add("EQUIP_SAFETY", box_at(-240.0, 0.0, 1690.0, 980.0, 420.0, 190.0))
    b.add_motor((-560.0, 0.0, 1540.0), (-560.0, 0.0, 760.0), od=420.0, fin_count=16)
    return b


def build_emulsifier() -> PartBucket:
    """22kW Horizontal Emulsifier (A10107 / A10108A/B, 1 master reused 3x) per drawing 06_14_p1.
    Local origin: (0, 0, Z=0 at skid bottom; ZERO elevated steel tower!).
    """
    b = PartBucket()
    # Welded channel skid (1480 x 460 x 140mm)
    for sy in (-195.0, 195.0):
        b.add("EQUIP_FRAME", box_z(-120.0, sy, 0.0, 140.0, 1480.0, 80.0))
    for sx in (-820.0, -340.0, 140.0, 580.0):
        b.add("EQUIP_FRAME", box_z(sx, 0.0, 0.0, 140.0, 80.0, 460.0))
        for sy in (-250.0, 250.0):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 18.0, 100.0, 100.0))

    # Rear horizontal finned YBX5-180L-4 22kW motor + coupling guard + twin bearing pedestal + Ø410 shear chamber
    zc = 355.0
    b.add_motor((-160.0, 0.0, zc), (-820.0, 0.0, zc), od=350.0, fin_count=16)
    b.add("EQUIP_SAFETY", cyl_pts((-160.0, 0.0, zc), (40.0, 0.0, zc), 128.0))
    b.add("EQUIP_FRAME", box_z(160.0, 0.0, 140.0, zc + 120.0, 240.0, 260.0))
    b.add("EQUIP_FLANGE", cyl_pts((280.0, 0.0, zc), (320.0, 0.0, zc), 245.0))
    b.add("EQUIP_SS304", cyl_pts((320.0, 0.0, zc), (620.0, 0.0, zc), 205.0))

    # Process nozzles per 06_14_p1: a=front DN150 axial inlet, b=bottom DN150, c=top DN100 discharge
    b.add_flanged_collar((620.0, 0.0, zc), (780.0, 0.0, zc), 84.0, n_bolts=8)
    b.add_flanged_collar((470.0, 0.0, zc + 195.0), (470.0, 0.0, zc + 365.0), 57.0, n_bolts=8)
    b.add_flanged_collar((470.0, 0.0, zc - 195.0), (470.0, 0.0, zc - 325.0), 84.0, n_bolts=8)
    return b


def build_magnetic_separator() -> PartBucket:
    """700x700x600 SS30408 inline chute permanent magnetic separator (M10113..M10115) per 09_17_p1.
    Local origin: (0, 0, Z=0 at bottom flange; ZERO steel tower!).
    """
    b = PartBucket()
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 30.0, 570.0, 480.0, 480.0))
    b.add("EQUIP_FLANGE", box_z(0.0, 0.0, 0.0, 30.0, 700.0, 700.0))
    b.add("EQUIP_FLANGE", box_z(0.0, 0.0, 570.0, 600.0, 700.0, 700.0))
    # 20-Ø14 bolt pattern around top/bottom 700x700 flanges (6 per edge)
    pts = [-290.0 + i * 116.0 for i in range(6)]
    for zf in (26.0, 596.0):
        for p in pts:
            for sgn in (-290.0, 290.0):
                b.add("EQUIP_BOLT", box_at(p, sgn, zf, 22.0, 22.0, 22.0))
                if abs(p) < 285.0:
                    b.add("EQUIP_BOLT", box_at(sgn, p, zf, 22.0, 22.0, 22.0))
    # Hinged front magnet cleanout drawer door + side hinges + handle + red latches
    b.add("EQUIP_CRUSHER", box_at(0.0, -258.0, 300.0, 410.0, 56.0, 430.0))
    b.add("RAILING_STEEL", cyl_pts((-120.0, -305.0, 300.0), (120.0, -305.0, 300.0), 20.0))
    for hz in (170.0, 430.0):
        b.add("EQUIP_FLANGE", box_at(-220.0, -255.0, hz, 45.0, 45.0, 45.0))
        b.add("EQUIP_VALVE", box_at(225.0, -255.0, hz, 45.0, 55.0, 42.0))
    return b


def build_packaging_line() -> PartBucket:
    """CJD50 Auto-Packaging Servo Scale + Sewing Conveyor + Palletizer Line (1 master reused 3x: W10117A/B/C)."""
    b = PartBucket()
    sy_s = -1800.0
    ry_p = 6100.0
    # Flush steel baseplates under scale portal + belt conveyor (ZERO bogus concrete plinth)
    for sx in (-680.0, 680.0):
        for sy in (sy_s - 500.0, sy_s + 500.0):
            b.add("EQUIP_FLANGE", box_z(sx, sy, 0.0, 24.0, 240.0, 240.0))
    b.add_steel_support_frame(0.0, sy_s, 24.0, 2900.0, 1360.0, 1000.0, col_sz=110.0, diagonal_brace=False)
    b.add("EQUIP_SS304", box_z(0.0, sy_s, 800.0, 2120.0, 1340.0, 980.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, sy_s, 2120.0, 520.0, 520.0, 0.0, sy_s, 2880.0, 1180.0, 920.0))
    b.add("EQUIP_CABINET", box_z(720.0, sy_s, 580.0, 1730.0, 220.0, 680.0))

    # Bagging belt conveyor & sewing head
    for sx in (-460.0, 460.0):
        b.add("EQUIP_FRAME", box_z(sx, 1800.0, 0.0, 760.0, 90.0, 7000.0))
    b.add("EQUIP_CONVEYOR", box_z(0.0, 1800.0, 640.0, 800.0, 860.0, 7200.0))
    b.add("EQUIP_CRUSHER", box_z(560.0, 600.0, 0.0, 2100.0, 260.0, 420.0))
    b.add("EQUIP_CRUSHER", box_at(220.0, 600.0, 1650.0, 680.0, 360.0, 320.0))
    b.add("EQUIP_CS_VESSEL", box_at(0.0, 2400.0, 1120.0, 1080.0, 380.0, 760.0))

    # 4-axis palletizer robot & yellow safety cell fence
    b.add("EQUIP_FRAME", cyl_pts((-650.0, ry_p, 0.0), (-650.0, ry_p, 620.0), 340.0))
    b.add("EQUIP_HOIST", cyl_pts((-650.0, ry_p, 620.0), (-650.0, ry_p, 1180.0), 280.0))
    b.add("EQUIP_HOIST", box_at(-250.0, ry_p, 2100.0, 1180.0, 260.0, 260.0))
    b.add("EQUIP_FRAME", box_at(550.0, ry_p, 80.0, 1250.0, 1150.0, 160.0))
    b.add("EQUIP_CS_VESSEL", box_z(550.0, ry_p, 160.0, 1080.0, 1120.0, 1020.0))
    for fx_r in (-1120.0, 1240.0):
        for fy_r in (ry_p - 1150.0, ry_p + 1150.0):
            b.add("RAILING_STEEL", cyl_pts((fx_r, fy_r, 0.0), (fx_r, fy_r, 1250.0), 42.0))
        b.add("RAILING_STEEL", cyl_pts((fx_r, ry_p - 1150.0, 1220.0), (fx_r, ry_p + 1150.0, 1220.0), 32.0))
    return b
