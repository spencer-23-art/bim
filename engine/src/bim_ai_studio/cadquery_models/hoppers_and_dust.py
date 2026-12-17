"""CadQuery SolidWorks-grade builders for Non-Standard Hoppers & Pulse-Jet Bag Dust Collectors."""

from __future__ import annotations

import math

import cadquery as cq

from .common import PartBucket, box_at, box_z, cone_pts, cyl_pts, rect_frustum


def build_pit_hopper(
    body_h_mm: float,
    out_dx: float = 400.0,
    out_dy: float = 500.0,
    flg_dx: float = 505.0,
    flg_dy: float = 500.0,
    hood_y_dir: int = 1,
) -> PartBucket:
    """Pit feeding hopper V10101..V10112 (2150x2150 hollow bin + 1600 hollow cone + L100x100x8 rim + 100x100 grating).
    Per V10101~V10112 construction drawings (6 BOM items). ZERO above-ground hood/baffle above ±0.000m.
    Local origin: (0, 0, Z=0 at pit roof datum; cone extends down to -body_h_mm).
    """
    b = PartBucket()
    del hood_y_dir
    cone_h = 1600.0
    z_cone_top = -(body_h_mm - cone_h)
    wall_t = 14.0

    # Item 5: L100x100x8 perimeter angle rim at Z=0 (outer 2350x2350, inner opening 2150x2150) + downward flange lip
    for y_r in (-1125.0, 1125.0):
        b.add("EQUIP_FRAME", box_z(0.0, y_r, -8.0, 16.0, 2350.0, 100.0))
    for x_r in (-1125.0, 1125.0):
        b.add("EQUIP_FRAME", box_z(x_r, 0.0, -8.0, 16.0, 100.0, 2150.0))
    for y_w in (-1079.0, 1079.0):
        b.add("EQUIP_FRAME", box_z(0.0, y_w, -100.0, 8.0, 2166.0, 12.0))
    for x_w in (-1079.0, 1079.0):
        b.add("EQUIP_FRAME", box_z(x_w, 0.0, -100.0, 8.0, 12.0, 2150.0))

    # Item 6: Flush open-mesh 100x100 S30408 bar grating (篦子板) at Z=-18..+12mm + 2 under-grate support ribs
    for k in range(21):
        off = -1000.0 + k * 100.0
        b.add("STEEL_GRATING", box_z(0.0, off, -18.0, 12.0, 2130.0, 14.0))
        b.add("STEEL_GRATING", box_z(off, 0.0, -18.0, 12.0, 14.0, 2130.0))
    for y_rib in (-540.0, 540.0):
        b.add("EQUIP_FRAME", box_z(0.0, y_rib, -58.0, -3.0, 2130.0, 30.0))

    # Item 4: Hollow straight bin walls (2150x2150 outer, 14mm shell wall thickness, open inside below grating)
    wall_c = 1075.0 - 0.5 * wall_t
    for y_w in (-wall_c, wall_c):
        b.add("EQUIP_SS304", box_z(0.0, y_w, z_cone_top, -8.0, 2150.0, wall_t))
    for x_w in (-wall_c, wall_c):
        b.add("EQUIP_SS304", box_z(x_w, 0.0, z_cone_top, -8.0, wall_t, 2150.0 - 2.0 * wall_t))

    # Exterior 4-bar stiffener collars around outside of straight walls (never solid interior slabs!)
    for zb in (z_cone_top + 0.5 * abs(z_cone_top), z_cone_top):
        for y_s in (-1100.0, 1100.0):
            b.add("EQUIP_FLANGE", box_at(0.0, y_s, zb, 2244.0, 44.0, 48.0))
        for x_s in (-1100.0, 1100.0):
            b.add("EQUIP_FLANGE", box_at(x_s, 0.0, zb, 44.0, 2156.0, 48.0))

    # Item 3: Hollow tapered hopper cone (outer frustum cut by inner frustum) + exterior mid-cone ring
    outer_c = rect_frustum(0.0, 0.0, -body_h_mm, out_dx, out_dy, 0.0, 0.0, z_cone_top, 2150.0, 2150.0)
    inner_c = rect_frustum(
        0.0, 0.0, -body_h_mm - 20.0, max(120.0, out_dx - 32.0), max(120.0, out_dy - 32.0),
        0.0, 0.0, z_cone_top + 20.0, 2118.0, 2118.0,
    )
    hollow_c = outer_c.cut(inner_c)
    cone_solids = hollow_c.Solids() if hasattr(hollow_c, "Solids") and hollow_c.Solids() else [hollow_c]
    valid_cone = [s for s in cone_solids if s.isValid() and s.Volume() > 1e5]
    if valid_cone:
        for s in valid_cone:
            b.add("EQUIP_SS304", s)
    else:
        b.add("EQUIP_SS304", outer_c)

    mid_cx = 0.5 * (2150.0 + out_dx)
    mid_cy = 0.5 * (2150.0 + out_dy)
    zm = -body_h_mm + 800.0
    for sgn in (-1.0, 1.0):
        b.add("EQUIP_FLANGE", box_at(0.0, sgn * (0.5 * mid_cy + 22.0), zm, mid_cx + 88.0, 44.0, 46.0))
        b.add("EQUIP_FLANGE", box_at(sgn * (0.5 * mid_cx + 22.0), 0.0, zm, 44.0, mid_cy, 46.0))

    # Item 1: Bolted discharge flange & chute
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, -body_h_mm - 22.0, flg_dx, flg_dy, 45.0))
    b.add("EQUIP_SS304", box_z(0.0, 0.0, -body_h_mm - 230.0, -body_h_mm - 45.0, out_dx + 40.0, out_dy + 40.0))

    # Manhole + pneumatic vibrator (Item 2 lug)
    b.add_flanged_collar((-1050.0, 0.0, -650.0), (-1180.0, 0.0, -650.0), 185.0, n_bolts=8)
    b.add("EQUIP_HOIST", box_at(820.0, 0.0, -body_h_mm + 620.0, 200.0, 160.0, 120.0))
    return b


def build_return_hopper_v10116() -> PartBucket:
    """V10116 return bin (2500x2500x3708) supported on 4-column H180 braced steel frame w/ 200mm C30 foot wraps on Z=0."""
    b = PartBucket()
    # Ground steel support frame Z=0..4500 w/ 200mm concrete column-foot wraps per civil drawing
    b.add_steel_support_frame(0.0, 0.0, 0.0, 4500.0, 2570.0, 2500.0, col_sz=180.0, mid_tier_z=1600.0, diagonal_brace=True, ground_foot_wraps=True)
    # 8 ear brackets @ Z=4500
    for ex in (-1360.0, 1360.0):
        for sy in (-600.0, 600.0):
            b.add("EQUIP_FRAME", box_at(ex, sy, 4500.0, 260.0, 180.0, 260.0))
    for sx in (-600.0, 600.0):
        for ey in (-1360.0, 1360.0):
            b.add("EQUIP_FRAME", box_at(sx, ey, 4500.0, 180.0, 260.0, 260.0))

    # Body Z=3700..5500 + cone Z=2000..3700
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 3700.0, 5500.0, 2500.0, 2500.0))
    for z_ring in (3700.0, 4600.0, 5520.0):
        b.add("EQUIP_FRAME", box_at(0.0, 0.0, z_ring, 2716.0, 2716.0, 65.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, 2000.0, 700.0, 550.0, 0.0, 0.0, 3700.0, 2500.0, 2500.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, 1965.0, 800.0, 650.0, 65.0))
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 1600.0, 1935.0, 700.0, 550.0))
    # Twin front big-bag unloading chutes + top inlet/manway + caged ladder
    b.add_flanged_collar((0.0, -550.0, 3200.0), (0.0, -1080.0, 3440.0), 170.0, n_bolts=8)
    b.add_flanged_collar((0.0, -340.0, 2650.0), (0.0, -870.0, 2890.0), 170.0, n_bolts=8)
    b.add("EQUIP_SS304", box_z(0.0, 0.0, 5500.0, 5700.0, 500.0, 500.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, 5700.0, 600.0, 600.0, 45.0))
    b.add_flanged_collar((-750.0, 0.0, 5500.0), (-750.0, 0.0, 5690.0), 230.0, n_bolts=8)
    b.add_caged_ladder(-1385.0, 0.0, 0.0, 5600.0, (-1.0, 0.0))
    return b


def build_finished_hopper_v10115() -> PartBucket:
    """V10115A/B/C finished product bin (2600x2600x7208, 1 master reused 3x).
    Local origin: (0, 0, Z=0 at anchor z=15550mm; bin spans Z=-3500..+4050 relative to anchor).
    Note: hung on +18.3m framing via 8 ear brackets; frame support is already part of reused_frame.
    """
    b = PartBucket()
    # Relative to anchor Z=15550: body 350..3850 (15900..19400), cone -3150..350 (12400..15900), ears @ 3100 (18650)
    z_bot_cone, z_mid, z_top = -3150.0, 350.0, 3850.0
    for ex in (-1460.0, 1460.0):
        for sy in (-680.0, 680.0):
            b.add("EQUIP_FRAME", box_at(ex, sy, 3100.0, 285.0, 190.0, 280.0))
    for sx in (-680.0, 680.0):
        for ey in (-1460.0, 1460.0):
            b.add("EQUIP_FRAME", box_at(sx, ey, 3100.0, 190.0, 285.0, 280.0))

    b.add("EQUIP_SS304", box_z(0.0, 0.0, z_mid, z_top, 2600.0, 2600.0))
    for zr in (z_mid, z_mid + 500.0, z_mid + 1750.0, z_top - 20.0):
        b.add("EQUIP_FRAME", box_at(0.0, 0.0, zr, 2816.0, 2816.0, 65.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, z_bot_cone, 280.0, 680.0, 0.0, 0.0, z_mid, 2600.0, 2600.0))
    b.add("EQUIP_FRAME", box_at(0.0, 0.0, -650.0, 2100.0, 2240.0, 60.0))
    b.add("EQUIP_FRAME", box_at(0.0, 0.0, -1650.0, 1450.0, 1690.0, 60.0))
    b.add("EQUIP_FLANGE", box_at(0.0, 0.0, z_bot_cone - 35.0, 340.0, 740.0, 65.0))
    b.add("EQUIP_SS304", box_z(0.0, 0.0, z_bot_cone - 600.0, z_bot_cone - 35.0, 280.0, 680.0))

    # Top cover nozzles + bolted manway + level gauge
    b.add("EQUIP_SS304", box_z(800.0, 0.0, z_top, z_top + 200.0, 500.0, 500.0))
    b.add("EQUIP_FLANGE", box_at(800.0, 0.0, z_top + 185.0, 600.0, 600.0, 45.0))
    b.add_flanged_collar((-800.0, 0.0, z_top), (-800.0, 0.0, z_top + 190.0), 250.0, n_bolts=8)
    b.add_flanged_collar((0.0, -800.0, z_top), (0.0, -800.0, z_top + 210.0), 165.0, n_bolts=8)
    b.add("EQUIP_CABINET", box_at(-1340.0, 600.0, 1850.0, 140.0, 260.0, 320.0))
    return b


def build_bag_dust_collector(
    width_x: float,
    length_y: float,
    total_h_mm: float,
    n_bays: int,
    z_hopper_bot_mm: float,
    ground_foot_wraps: bool = False,
    screw_extend_y: float = 0.0,
    use_sloped_stair: bool = False,
    z_cab_bot_mm: float | None = None,
    n_pulse_valves_vis: int = 12,
    end_ports: tuple[tuple[str, float, float, float, float], ...] = (),
) -> PartBucket:
    """Pulse-jet baghouse KHHM72-10 / KHHM84-12 / KHHM72-6 per signed drawings 19_24_p1..p3.
    Local origin: (0, 0, Z=0 at ground/slab; 200mm SCJ concrete wraps only when ground_foot_wraps=True).
    Side casing faces (-X/+X) stay strictly flat within +-width_x/2; inlet/outlet rectangular
    flanged ports sit on +/-Y end walls matching HY202609G-GY10117 特殊管件图.
    """
    b = PartBucket()
    hx = 0.5 * width_x
    hy = 0.5 * length_y
    bay_len = length_y / max(1, n_bays)

    z_roof_top = total_h_mm - 1180.0
    z_cab_top = z_roof_top - 850.0
    z_cab_bot = z_cab_bot_mm if z_cab_bot_mm is not None else (z_hopper_bot_mm + 2400.0)
    z_screw = max(480.0, z_hopper_bot_mm - 340.0)

    # Braced steel portal legs along X=+-hx at bay boundaries (exact SCJ-1 / SCJ-2 layout)
    leg_ys = [-hy + i * bay_len for i in range(n_bays + 1)]
    for ly in leg_ys:
        for sx in (-hx + 95.0, hx - 95.0):
            if ground_foot_wraps:
                b.add_concrete_foot_wrap(sx, ly, 0.0, size=500.0, h=200.0)
            b.add("EQUIP_FRAME", box_z(sx, ly, 0.0, z_cab_bot, 190.0, 190.0))
            b.add("EQUIP_FLANGE", box_z(sx, ly, 0.0, 28.0, 340.0, 340.0))
        b.add("EQUIP_FRAME", box_at(0.0, ly, z_cab_bot - 95.0, width_x, 140.0, 190.0))
    for sx in (-hx + 95.0, hx - 95.0):
        b.add("EQUIP_FRAME", box_at(sx, 0.0, z_cab_bot - 95.0, 140.0, length_y, 190.0))
        if z_cab_bot > 3000.0:
            b.add("EQUIP_FRAME", box_at(sx, 0.0, 0.45 * z_cab_bot, 120.0, length_y, 140.0))
        # Diagonal portal braces in bays
        for i in range(n_bays):
            if i == 0 or i == n_bays - 1 or n_bays >= 3:
                y0, y1 = leg_ys[i], leg_ys[i + 1]
                z_br0 = 220.0 if ground_foot_wraps else 80.0
                b.add("EQUIP_FRAME", cyl_pts((sx, y0, z_br0), (sx, y1, z_cab_bot - 180.0), 40.0))
                b.add("EQUIP_FRAME", cyl_pts((sx, y1, z_br0), (sx, y0, z_cab_bot - 180.0), 40.0))

    # Main multi-bay filter casing (中箱体) + dense vertical stiffener ribs + dirty/clean inlet & outlet plenums
    b.add("EQUIP_CS_VESSEL", box_z(0.0, 0.0, z_cab_bot, z_cab_top, width_x, length_y))
    b.add("EQUIP_FRAME", box_at(0.0, 0.0, 0.5 * (z_cab_bot + z_cab_top), width_x + 140.0, length_y + 120.0, 90.0))
    n_ribs = n_bays * 2
    for k in range(n_ribs + 1):
        ry = -hy + k * (length_y / n_ribs)
        b.add("EQUIP_FRAME", box_z(0.0, ry, z_cab_bot, z_cab_top, width_x + 120.0, 75.0))
    # Rectangular end-wall inlet/outlet ports on +Y/-Y faces per 24-三台布袋确认 & GY10117 (keeps -X face 100% flat!)
    for end_s, px_off, pz_c, pw, ph in end_ports:
        ysgn = 1.0 if end_s.startswith("+") else -1.0
        y_wall = ysgn * hy
        b.add("EQUIP_CS_VESSEL", box_at(px_off, y_wall + ysgn * 90.0, pz_c, pw, 180.0, ph))
        b.add("EQUIP_FLANGE", box_at(px_off, y_wall + ysgn * 185.0, pz_c, pw + 110.0, 32.0, ph + 110.0))

    # Upper clean-air plenum (上箱体) + twin rows of hinged top access doors
    b.add("EQUIP_CS_VESSEL", box_z(0.0, 0.0, z_cab_top, z_roof_top, width_x + 80.0, length_y + 80.0))
    n_hatches = n_bays * 2
    h_step = length_y / n_hatches
    for hi in range(n_hatches):
        yh = -hy + (hi + 0.5) * h_step
        for xh in (-0.42 * hx, 0.42 * hx):
            b.add("EQUIP_SS304", box_at(xh, yh, z_roof_top + 38.0, 0.62 * hx, 0.74 * h_step, 72.0))
            b.add("EQUIP_FLANGE", box_at(xh, yh, z_roof_top + 12.0, 0.68 * hx, 0.80 * h_step, 28.0))

    # Compressed-air pulse manifold (气包) tucked inside top deck edge (-hx + 220) per 24-三台布袋确认 (ZERO -X protrusion)
    qb_x = -hx + 210.0
    qb_z = z_roof_top + 280.0
    b.add("EQUIP_CS_VESSEL", cyl_pts((qb_x, -hy + 160.0, qb_z), (qb_x, hy - 160.0, qb_z), 135.0))
    for k in range(n_bays + 1):
        b.add("EQUIP_FRAME", box_z(qb_x, leg_ys[k], z_roof_top, qb_z - 90.0, 120.0, 90.0))
    for pv in range(n_pulse_valves_vis):
        yp = -hy + 350.0 + (pv + 0.5) * ((length_y - 700.0) / max(1, n_pulse_valves_vis))
        b.add("EQUIP_VALVE", cyl_pts((qb_x, yp, z_roof_top - 40.0), (qb_x, yp, qb_z), 38.0))
        b.add("EQUIP_FLANGE", cyl_pts((qb_x, yp, z_roof_top - 10.0), (qb_x, yp, z_roof_top + 55.0), 56.0))

    # Bay pyramidal dust hoppers + cleanout doors + rotary airlock valves + common screw conveyor (螺运机)
    screw_y0 = -hy - 220.0
    screw_y1 = hy + 300.0 + screw_extend_y
    for i in range(n_bays):
        yc = -hy + (i + 0.5) * bay_len
        b.add("EQUIP_CS_VESSEL", rect_frustum(0.0, yc, z_hopper_bot_mm, 380.0, 380.0, 0.0, yc, z_cab_bot, width_x - 180.0, bay_len - 180.0))
        b.add("EQUIP_CABINET", box_at(-0.34 * width_x, yc, 0.5 * (z_hopper_bot_mm + z_cab_bot), 48.0, 440.0, 440.0))
        b.add("EQUIP_VALVE", cyl_pts((0.0, yc, z_hopper_bot_mm - 240.0), (0.0, yc, z_hopper_bot_mm), 185.0))
        b.add_motor((220.0, yc, z_hopper_bot_mm - 120.0), (540.0, yc, z_hopper_bot_mm - 120.0), od=140.0, fin_count=8)
        b.add("EQUIP_FRAME", box_z(0.0, yc, z_screw + 140.0, z_hopper_bot_mm - 240.0, 250.0, 250.0))

    b.add("EQUIP_CONVEYOR", cyl_pts((0.0, screw_y0, z_screw), (0.0, screw_y1, z_screw), 180.0))
    if screw_extend_y > 1000.0:
        # Steel support trestle piers under extended 19.2m screw tail (D10103)
        for ty in (hy + 2000.0, hy + 4200.0):
            if ty < screw_y1 - 200.0:
                b.add("EQUIP_FLANGE", box_z(0.0, ty, 0.0, 22.0, 480.0, 340.0))
                b.add("EQUIP_FRAME", box_z(0.0, ty, 22.0, z_screw - 120.0, 220.0, 140.0))
    b.add_gearbox(0.0, screw_y1 + 140.0, z_screw, 260.0, 280.0, 260.0)
    b.add_motor((0.0, screw_y1 + 280.0, z_screw), (0.0, screw_y1 + 780.0, z_screw), od=240.0, fin_count=12)

    # Roof 3-bar safety guardrail (护栏) + kickplates
    rx = hx + 75.0
    ry = hy + 75.0
    for zr_off, rad_r in ((120.0, 22.0), (620.0, 20.0), (1140.0, 24.0)):
        zr = z_roof_top + zr_off
        b.add("RAILING_STEEL", cyl_pts((-rx, -ry, zr), (rx, -ry, zr), rad_r))
        b.add("RAILING_STEEL", cyl_pts((-rx, ry, zr), (rx, ry, zr), rad_r))
        b.add("RAILING_STEEL", cyl_pts((-rx, -ry, zr), (-rx, ry, zr), rad_r))
        if not use_sloped_stair:
            b.add("RAILING_STEEL", cyl_pts((rx, -ry, zr), (rx, ry, zr), rad_r))
        else:
            # Leave +X gate open at top staircase entry (Y in [hy - 1100, hy - 200])
            b.add("RAILING_STEEL", cyl_pts((rx, -ry, zr), (rx, hy - 1100.0, zr), rad_r))
            b.add("RAILING_STEEL", cyl_pts((rx, hy - 200.0, zr), (rx, ry, zr), rad_r))
    for ly in leg_ys:
        for sx in (-rx, rx):
            b.add("RAILING_STEEL", box_z(sx, ly, z_roof_top, z_roof_top + 1160.0, 42.0, 42.0))

    if use_sloped_stair:
        # Continuous industrial sloped steel staircase along unobstructed +X side (D10101 per 19_24_p2)
        st_x = hx + 500.0
        st_w = 820.0
        y_bot, y_mid0, y_mid1, y_top = -hy + 700.0, -550.0, 550.0, hy - 950.0
        z_mid = 0.5 * z_roof_top
        # Cantilevered mid-landing + top entry landing seamlessly meeting roof deck
        b.add("EQUIP_FRAME", box_at(st_x, 0.0, z_mid - 40.0, st_w, 1180.0, 80.0))
        b.add("EQUIP_FRAME", box_at(st_x, hy - 550.0, z_roof_top - 40.0, st_w, 900.0, 80.0))
        for y_lnd, z_lnd in ((0.0, z_mid), (hy - 550.0, z_roof_top)):
            b.add("EQUIP_FRAME", cyl_pts((hx, y_lnd - 400.0, z_lnd - 1100.0), (st_x + 360.0, y_lnd - 400.0, z_lnd - 70.0), 48.0))
            b.add("EQUIP_FRAME", cyl_pts((hx, y_lnd + 400.0, z_lnd - 1100.0), (st_x + 360.0, y_lnd + 400.0, z_lnd - 70.0), 48.0))
        for lx_s in (st_x - 360.0, st_x + 360.0):
            b.add("EQUIP_FRAME", box_z(lx_s, y_bot, 0.0, 120.0, 120.0, 220.0))
            b.add("EQUIP_FLANGE", box_z(lx_s, y_bot, 0.0, 20.0, 220.0, 240.0))
        for fl_y0, fl_y1, fl_z0, fl_z1 in ((y_bot, y_mid0, 0.0, z_mid), (y_mid1, y_top, z_mid, z_roof_top)):
            for sx_st in (st_x - 390.0, st_x + 390.0):
                b.add("EQUIP_FRAME", cyl_pts((sx_st, fl_y0, fl_z0 + 40.0), (sx_st, fl_y1, fl_z1 + 40.0), 44.0))
                b.add("RAILING_STEEL", cyl_pts((sx_st, fl_y0, fl_z0 + 1060.0), (sx_st, fl_y1, fl_z1 + 1060.0), 22.0))
                b.add("RAILING_STEEL", cyl_pts((sx_st, fl_y0, fl_z0 + 540.0), (sx_st, fl_y1, fl_z1 + 540.0), 18.0))
                b.add("RAILING_STEEL", box_z(sx_st, fl_y0, fl_z0, fl_z0 + 1070.0, 38.0, 38.0))
                b.add("RAILING_STEEL", box_z(sx_st, fl_y1, fl_z1, fl_z1 + 1070.0, 38.0, 38.0))
            for st_i in range(13):
                tf = (st_i + 0.5) / 13.0
                b.add("EQUIP_FLANGE", box_at(st_x, fl_y0 + tf * (fl_y1 - fl_y0), fl_z0 + tf * (fl_z1 - fl_z0), st_w - 60.0, 240.0, 34.0))
        # Mid & top landing perimeter yellow safety handrails
        for zr_o in (540.0, 1060.0):
            b.add("RAILING_STEEL", cyl_pts((st_x + 390.0, y_mid0, z_mid + zr_o), (st_x + 390.0, y_mid1, z_mid + zr_o), 22.0))
            b.add("RAILING_STEEL", cyl_pts((st_x + 390.0, y_top, z_roof_top + zr_o), (st_x + 390.0, hy - 120.0, z_roof_top + zr_o), 22.0))
            b.add("RAILING_STEEL", cyl_pts((st_x - 390.0, hy - 120.0, z_roof_top + zr_o), (st_x + 390.0, hy - 120.0, z_roof_top + zr_o), 22.0))
    else:
        # Caged ladder at -Y end corner column (-hx + 280), completely clear of center screw conveyor (X=0)
        b.add_caged_ladder(-hx + 280.0, -hy - 220.0, 0.0, z_roof_top, (0.0, -1.0))
    return b
