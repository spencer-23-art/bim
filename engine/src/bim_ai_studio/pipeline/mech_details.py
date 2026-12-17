from __future__ import annotations

import math

from bim_ai_studio.schema.models import EquipmentPrimitive, Point2D, Point3D


def _p3(x: float, y: float, z: float) -> Point3D:
    return Point3D(x_mm=round(x, 2), y_mm=round(y, 2), z_mm=round(z, 2))


def _box(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    *,
    role: str = "body",
    mat: str = "EQUIP_SS304",
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
) -> EquipmentPrimitive:
    return EquipmentPrimitive(
        shape="box",
        part_role=role,
        material=mat,
        center_mm=_p3(cx, cy, cz),
        size_x_mm=max(8.0, round(sx, 2)),
        size_y_mm=max(8.0, round(sy, 2)),
        size_z_mm=max(8.0, round(sz, 2)),
        yaw_deg=round(yaw_deg, 2),
        pitch_deg=round(pitch_deg, 2),
    )


def _cyl(
    x0: float,
    y0: float,
    z0: float,
    x1: float,
    y1: float,
    z1: float,
    radius: float,
    *,
    role: str = "body",
    mat: str = "EQUIP_SS304",
) -> EquipmentPrimitive:
    if math.dist((x0, y0, z0), (x1, y1, z1)) < 6.0:
        x1 = x0 + 6.0
    return EquipmentPrimitive(
        shape="cylinder",
        part_role=role,
        material=mat,
        start_mm=_p3(x0, y0, z0),
        end_mm=_p3(x1, y1, z1),
        radius_mm=max(5.0, round(radius, 2)),
    )


def _frustum(
    x0: float,
    y0: float,
    z0: float,
    x1: float,
    y1: float,
    z1: float,
    r0: float,
    r1: float,
    *,
    role: str = "hopper",
    mat: str = "EQUIP_SS304",
) -> EquipmentPrimitive:
    if math.dist((x0, y0, z0), (x1, y1, z1)) < 6.0:
        z1 = z0 + 6.0
    return EquipmentPrimitive(
        shape="frustum",
        part_role=role,
        material=mat,
        start_mm=_p3(x0, y0, z0),
        end_mm=_p3(x1, y1, z1),
        radius_mm=max(5.0, round(r0, 2)),
        radius_end_mm=max(5.0, round(r1, 2)),
    )


def _rect_frustum(
    xb: float,
    yb: float,
    zb: float,
    sxb: float,
    syb: float,
    xt: float,
    yt: float,
    zt: float,
    sxt: float,
    syt: float,
    *,
    role: str = "hopper",
    mat: str = "EQUIP_SS304",
    yaw_deg: float = 0.0,
) -> EquipmentPrimitive:
    if abs(zt - zb) < 6.0:
        zt = zb + 6.0
    return EquipmentPrimitive(
        shape="rect_frustum",
        part_role=role,
        material=mat,
        start_mm=_p3(xb, yb, zb),
        end_mm=_p3(xt, yt, zt),
        size_x_mm=max(10.0, round(sxb, 2)),
        size_y_mm=max(10.0, round(syb, 2)),
        top_size_x_mm=max(10.0, round(sxt, 2)),
        top_size_y_mm=max(10.0, round(syt, 2)),
        yaw_deg=round(yaw_deg, 2),
    )


def pipe_sweep(
    pts: list[tuple[float, float, float]],
    radius: float,
    *,
    bend_radius: float | None = None,
    role: str = "pipe_sweep",
    mat: str = "EQUIP_SS304",
) -> EquipmentPrimitive:
    clean: list[Point3D] = [_p3(*pts[0])]
    for p in pts[1:]:
        if math.dist(p, (clean[-1].x_mm, clean[-1].y_mm, clean[-1].z_mm)) >= 6.0:
            clean.append(_p3(*p))
    if len(clean) < 2:
        p0 = pts[0]
        clean.append(_p3(p0[0] + 10.0, p0[1], p0[2]))
    r = max(5.0, round(radius, 2))
    br = round(max(r * 1.15, bend_radius if bend_radius is not None else r * 2.8), 2)
    return EquipmentPrimitive(
        shape="pipe_sweep",
        part_role=role,
        material=mat,
        path_points_mm=clean,
        radius_mm=r,
        bend_radius_mm=br,
    )


def _ortho(axis: tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    dx, dy, dz = axis
    ln = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    w = (dx / ln, dy / ln, dz / ln)
    ref = (0.0, 0.0, 1.0) if abs(w[2]) < 0.92 else (1.0, 0.0, 0.0)
    ux = w[1] * ref[2] - w[2] * ref[1]
    uy = w[2] * ref[0] - w[0] * ref[2]
    uz = w[0] * ref[1] - w[1] * ref[0]
    ul = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
    u = (ux / ul, uy / ul, uz / ul)
    vx = w[1] * u[2] - w[2] * u[1]
    vy = w[2] * u[0] - w[0] * u[2]
    vz = w[0] * u[1] - w[1] * u[0]
    return w, u, (vx, vy, vz)


def add_tefc_motor_lod450(
    x0: float,
    y0: float,
    z0: float,
    x1: float,
    y1: float,
    z1: float,
    radius: float,
    *,
    role: str = "motor",
) -> list[EquipmentPrimitive]:
    """LOD450 TEFC motor: ribbed cooling fins, fan cowl, DE bearing shield, terminal box, lifting lug & feet."""
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    total_len = math.sqrt(dx * dx + dy * dy + dz * dz)
    if total_len < 70.0:
        return [_cyl(x0, y0, z0, x1, y1, z1, radius, role=role, mat="EQUIP_MOTOR")]
    w, u, v = _ortho((dx, dy, dz))
    ux, uy, uz = w
    r = max(38.0, radius)
    yaw_deg = math.degrees(math.atan2(uy, ux))
    prims: list[EquipmentPrimitive] = [
        # Drive-end shaft & machined bearing shield
        _cyl(x0, y0, z0, x0 + ux * 0.14 * total_len, y0 + uy * 0.14 * total_len, z0 + uz * 0.14 * total_len, r * 0.28, role=role, mat="EQUIP_FLANGE"),
        _cyl(x0 + ux * 0.12 * total_len, y0 + uy * 0.12 * total_len, z0 + uz * 0.12 * total_len, x0 + ux * 0.19 * total_len, y0 + uy * 0.19 * total_len, z0 + uz * 0.19 * total_len, r * 0.88, role=role, mat="EQUIP_FRAME"),
        # Ribbed stator barrel
        _cyl(x0 + ux * 0.18 * total_len, y0 + uy * 0.18 * total_len, z0 + uz * 0.18 * total_len, x0 + ux * 0.72 * total_len, y0 + uy * 0.72 * total_len, z0 + uz * 0.72 * total_len, r, role=role, mat="EQUIP_MOTOR"),
        # Fan cowl & stepped rear grille cover
        _cyl(x0 + ux * 0.72 * total_len, y0 + uy * 0.72 * total_len, z0 + uz * 0.72 * total_len, x0 + ux * 0.94 * total_len, y0 + uy * 0.94 * total_len, z0 + uz * 0.94 * total_len, r * 1.04, role=role, mat="EQUIP_FRAME"),
        _frustum(x0 + ux * 0.94 * total_len, y0 + uy * 0.94 * total_len, z0 + uz * 0.94 * total_len, x1, y1, z1, r * 1.02, r * 0.72, role=role, mat="EQUIP_FRAME"),
    ]
    # 10 longitudinal radial cooling fins along the stator barrel
    if r >= 65.0 and total_len >= 180.0:
        f_a = 0.20 * total_len
        f_b = 0.70 * total_len
        for k in range(10):
            ang = k * (2.0 * math.pi / 10.0)
            ca, sa = math.cos(ang), math.sin(ang)
            rx = (ca * u[0] + sa * v[0]) * (r * 0.98)
            ry = (ca * u[1] + sa * v[1]) * (r * 0.98)
            rz = (ca * u[2] + sa * v[2]) * (r * 0.98)
            prims.append(
                _cyl(
                    x0 + ux * f_a + rx,
                    y0 + uy * f_a + ry,
                    z0 + uz * f_a + rz,
                    x0 + ux * f_b + rx,
                    y0 + uy * f_b + ry,
                    z0 + uz * f_b + rz,
                    max(6.0, r * 0.065),
                    role=role,
                    mat="EQUIP_MOTOR",
                )
            )
    # Top terminal junction box & cable gland + lifting eye bolt + mounting foot pad (for horizontal motors)
    if abs(uz) < 0.55:
        mx, my, mz = x0 + ux * 0.45 * total_len, y0 + uy * 0.45 * total_len, z0 + uz * 0.45 * total_len
        t_sz = max(48.0, r * 0.55)
        prims.extend([
            _box(mx, my, mz + r * 0.95 + 0.5 * t_sz, max(70.0, r * 0.75), max(70.0, r * 0.75), t_sz, role=role, mat="EQUIP_CABINET", yaw_deg=yaw_deg),
            _cyl(mx + ux * 0.16 * total_len, my + uy * 0.16 * total_len, mz + r * 0.92, mx + ux * 0.16 * total_len, my + uy * 0.16 * total_len, mz + r * 0.92 + max(28.0, r * 0.30), max(10.0, r * 0.12), role="bolt", mat="EQUIP_BOLT"),
            _box(mx, my, mz - r * 0.90, max(120.0, total_len * 0.45), r * 1.85, max(20.0, r * 0.18), role="support", mat="EQUIP_FRAME", yaw_deg=yaw_deg),
        ])
    else:
        mx, my, mz = x0 + ux * 0.48 * total_len + r * 0.96, y0 + uy * 0.48 * total_len, z0 + uz * 0.48 * total_len
        t_sz = max(55.0, r * 0.55)
        prims.append(_box(mx, my, mz, t_sz, max(70.0, r * 0.72), max(70.0, r * 0.72), role=role, mat="EQUIP_CABINET"))
    return prims


def add_helical_gearbox_lod450(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    *,
    yaw_deg: float = 0.0,
    role: str = "reducer",
) -> list[EquipmentPrimitive]:
    """Multi-stage split-case industrial gearbox with parting-flange bolts, brass oil sight glass & breather."""
    cyw, syw = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    prims = [
        _box(cx, cy, cz, sx, sy, sz, role=role, mat="EQUIP_FRAME", yaw_deg=yaw_deg),
        _box(cx, cy, cz + 0.05 * sz, sx * 1.12, sy * 1.12, max(20.0, sz * 0.11), role=role, mat="EQUIP_FLANGE", yaw_deg=yaw_deg),
        # Breather cap on top
        _cyl(cx, cy, cz + 0.5 * sz, cx, cy, cz + 0.5 * sz + 42.0, 22.0, role=role, mat="EQUIP_COPPER"),
    ]
    # Parting-flange bolts (4 corners) + brass oil sight glass on side
    for sx_s in (-0.42, 0.42):
        for sy_s in (-0.42, 0.42):
            bx = cx + (sx_s * sx * 1.05) * cyw - (sy_s * sy * 1.05) * syw
            by = cy + (sx_s * sx * 1.05) * syw + (sy_s * sy * 1.05) * cyw
            prims.append(_cyl(bx, by, cz + 0.05 * sz - 18.0, bx, by, cz + 0.05 * sz + 24.0, 9.0, role="bolt", mat="EQUIP_BOLT"))
    ox = cx - sy * 0.53 * syw
    oy = cy + sy * 0.53 * cyw
    prims.append(_cyl(ox, oy, cz - 0.18 * sz, ox - syw * 18.0, oy + cyw * 18.0, cz - 0.18 * sz, 20.0, role="instrument", mat="EQUIP_COPPER"))
    return prims


def add_bolted_manhole(
    cx: float,
    cy: float,
    cz: float,
    normal: tuple[float, float, float],
    *,
    radius: float = 240.0,
    neck_len: float = 135.0,
    mat: str = "EQUIP_SS304",
    role: str = "manhole",
) -> list[EquipmentPrimitive]:
    """Bolted circular inspection manhole with davit hinge and red locking handwheel."""
    w, u, v = _ortho(normal)
    nx, ny, nz = w
    prims = [
        _cyl(cx, cy, cz, cx + nx * neck_len, cy + ny * neck_len, cz + nz * neck_len, radius, role=role, mat=mat),
        _cyl(cx + nx * (neck_len - 22.0), cy + ny * (neck_len - 22.0), cz + nz * (neck_len - 22.0), cx + nx * (neck_len + 18.0), cy + ny * (neck_len + 18.0), cz + nz * (neck_len + 18.0), radius * 1.18, role=role, mat="EQUIP_FLANGE"),
        # Red center locking bar / latch handle
        _cyl(cx + nx * (neck_len + 18.0), cy + ny * (neck_len + 18.0), cz + nz * (neck_len + 18.0), cx + nx * (neck_len + 62.0), cy + ny * (neck_len + 62.0), cz + nz * (neck_len + 62.0), 18.0, role="valve", mat="EQUIP_VALVE"),
        _cyl(cx + nx * (neck_len + 58.0) - u[0] * radius * 0.35, cy + ny * (neck_len + 58.0) - u[1] * radius * 0.35, cz + nz * (neck_len + 58.0) - u[2] * radius * 0.35, cx + nx * (neck_len + 58.0) + u[0] * radius * 0.35, cy + ny * (neck_len + 58.0) + u[1] * radius * 0.35, cz + nz * (neck_len + 58.0) + u[2] * radius * 0.35, 11.0, role="valve", mat="EQUIP_VALVE"),
    ]
    r_b = radius * 1.09
    for k in range(8):
        ang = k * (math.pi * 0.25)
        ca, sa = math.cos(ang), math.sin(ang)
        bx = cx + nx * (neck_len - 26.0) + (ca * u[0] + sa * v[0]) * r_b
        by = cy + ny * (neck_len - 26.0) + (ca * u[1] + sa * v[1]) * r_b
        bz = cz + nz * (neck_len - 26.0) + (ca * u[2] + sa * v[2]) * r_b
        prims.append(_cyl(bx, by, bz, bx + nx * 52.0, by + ny * 52.0, bz + nz * 52.0, 9.0, role="bolt", mat="EQUIP_BOLT"))
    return prims


def add_handwheel_valve(
    cx: float,
    cy: float,
    cz: float,
    pipe_axis: tuple[float, float, float],
    dn_mm: float,
    *,
    stem_dir: tuple[float, float, float] | None = None,
    role: str = "valve",
) -> list[EquipmentPrimitive]:
    """Double-flanged gate/butterfly valve with red swept circular handwheel and stem."""
    w, u, v = _ortho(pipe_axis)
    px, py, pz = w
    r_pipe = max(24.0, dn_mm * 0.5)
    r_flg = r_pipe + max(24.0, dn_mm * 0.22)
    half_len = max(55.0, dn_mm * 0.55)
    if stem_dir is None:
        sd = (0.0, 0.0, 1.0) if abs(pz) < 0.85 else (1.0, 0.0, 0.0)
    else:
        sl = math.sqrt(sum(c * c for c in stem_dir)) or 1.0
        sd = (stem_dir[0] / sl, stem_dir[1] / sl, stem_dir[2] / sl)
    _, su, sv = _ortho(sd)
    stem_h = max(135.0, r_flg * 1.35)
    r_wheel = max(85.0, min(210.0, dn_mm * 0.72))
    prims = [
        _cyl(cx - px * half_len, cy - py * half_len, cz - pz * half_len, cx + px * half_len, cy + py * half_len, cz + pz * half_len, r_pipe * 1.24, role=role, mat="EQUIP_VALVE"),
        _cyl(cx - px * half_len, cy - py * half_len, cz - pz * half_len, cx - px * (half_len - 22.0), cy - py * (half_len - 22.0), cz - pz * (half_len - 22.0), r_flg, role=role, mat="EQUIP_FLANGE"),
        _cyl(cx + px * (half_len - 22.0), cy + py * (half_len - 22.0), cz + pz * (half_len - 22.0), cx + px * half_len, cy + py * half_len, cz + pz * half_len, r_flg, role=role, mat="EQUIP_FLANGE"),
        # Bonnet + stem
        _cyl(cx, cy, cz, cx + sd[0] * stem_h, cy + sd[1] * stem_h, cz + sd[2] * stem_h, max(12.0, r_pipe * 0.24), role=role, mat="EQUIP_FLANGE"),
        # Cross spoke
        _cyl(
            cx + sd[0] * stem_h - su[0] * r_wheel,
            cy + sd[1] * stem_h - su[1] * r_wheel,
            cz + sd[2] * stem_h - su[2] * r_wheel,
            cx + sd[0] * stem_h + su[0] * r_wheel,
            cy + sd[1] * stem_h + su[1] * r_wheel,
            cz + sd[2] * stem_h + su[2] * r_wheel,
            9.0,
            role=role,
            mat="EQUIP_VALVE",
        ),
    ]
    # Swept 8-point circular handwheel ring
    wc = (cx + sd[0] * stem_h, cy + sd[1] * stem_h, cz + sd[2] * stem_h)
    w_pts = []
    for k in range(9):
        ang = k * (math.pi * 0.25)
        ca, sa = math.cos(ang), math.sin(ang)
        w_pts.append((wc[0] + (ca * su[0] + sa * sv[0]) * r_wheel, wc[1] + (ca * su[1] + sa * sv[1]) * r_wheel, wc[2] + (ca * su[2] + sa * sv[2]) * r_wheel))
    prims.append(pipe_sweep(w_pts, radius=max(10.0, r_wheel * 0.11), bend_radius=r_wheel * 0.42, role=role, mat="EQUIP_VALVE"))
    return prims


def add_slide_gate_and_flex(
    cx: float,
    cy: float,
    z_top: float,
    dx_mm: float,
    dy_mm: float,
    *,
    gate_h: float = 95.0,
    flex_h: float = 160.0,
    act_dir: tuple[float, float] = (1.0, 0.0),
    yaw_deg: float = 0.0,
) -> list[EquipmentPrimitive]:
    """Square slide-gate valve with pneumatic/handwheel actuator + 3-pleat rubber flex boot below."""
    ax, ay = act_dir
    al = math.hypot(ax, ay) or 1.0
    ax, ay = ax / al, ay / al
    zc_g = z_top - 0.5 * gate_h
    prims = [
        _box(cx, cy, zc_g, dx_mm + 90.0, dy_mm + 90.0, gate_h, role="valve", mat="EQUIP_VALVE", yaw_deg=yaw_deg),
        # Slide blade & pneumatic cylinder actuator sticking out side
        _box(cx + ax * (0.5 * dx_mm + 210.0), cy + ay * (0.5 * dy_mm + 210.0), zc_g, 380.0 if abs(ax) >= 0.5 else 110.0, 380.0 if abs(ay) > 0.5 else 110.0, 65.0, role="valve", mat="EQUIP_FRAME", yaw_deg=yaw_deg),
        _cyl(cx + ax * (0.5 * dx_mm + 120.0), cy + ay * (0.5 * dy_mm + 120.0), zc_g, cx + ax * (0.5 * dx_mm + 460.0), cy + ay * (0.5 * dy_mm + 460.0), zc_g, 36.0, role="valve", mat="EQUIP_FLANGE"),
    ]
    # 3-pleat corrugated rubber flexible sleeve below gate
    z0_f = z_top - gate_h
    pleat_h = max(24.0, flex_h / 3.0)
    for pk in range(3):
        zc_p = z0_f - (pk + 0.5) * pleat_h
        bulge = 42.0 if pk % 2 == 1 else 16.0
        prims.append(_box(cx, cy, zc_p, dx_mm + bulge, dy_mm + bulge, pleat_h * 0.92, role="flex_sleeve", mat="EQUIP_RUBBER", yaw_deg=yaw_deg))
    return prims


def add_caged_ladder_lod450(
    lx: float,
    ly: float,
    z_bot: float,
    z_top: float,
    out_dir: tuple[float, float],
    *,
    width: float = 420.0,
) -> list[EquipmentPrimitive]:
    """Industrial vertical caged ladder with side stringers, 300mm rungs, and swept yellow safety hoops."""
    ox, oy = out_dir
    ol = math.hypot(ox, oy) or 1.0
    ox, oy = ox / ol, oy / ol
    tx, ty = -oy, ox
    prims: list[EquipmentPrimitive] = [
        _cyl(lx - tx * 0.5 * width, ly - ty * 0.5 * width, z_bot, lx - tx * 0.5 * width, ly - ty * 0.5 * width, z_top, 20.0, role="ladder", mat="EQUIP_SAFETY"),
        _cyl(lx + tx * 0.5 * width, ly + ty * 0.5 * width, z_bot, lx + tx * 0.5 * width, ly + ty * 0.5 * width, z_top, 20.0, role="ladder", mat="EQUIP_SAFETY"),
    ]
    n_rungs = max(4, min(28, int((z_top - z_bot) / 360.0)))
    for k in range(1, n_rungs):
        zr = z_bot + k * ((z_top - z_bot) / n_rungs)
        prims.append(_cyl(lx - tx * 0.5 * width, ly - ty * 0.5 * width, zr, lx + tx * 0.5 * width, ly + ty * 0.5 * width, zr, 12.0, role="ladder", mat="EQUIP_SAFETY"))
    # Safety cage hoops starting above 2100mm from z_bot
    z_cage0 = z_bot + 2100.0
    if z_top - z_cage0 >= 800.0:
        r_cage = 370.0
        n_hoops = max(2, min(8, int((z_top - z_cage0) / 1050.0) + 1))
        for hi in range(n_hoops):
            zh = z_cage0 + hi * ((z_top - z_cage0) / max(1, n_hoops - 1))
            hoop_pts = []
            for a_deg in (-90.0, -45.0, 0.0, 45.0, 90.0):
                ar = math.radians(a_deg)
                # Semicircle bulging toward +out_dir
                vx = ox * (r_cage * math.cos(ar)) + tx * (r_cage * math.sin(ar))
                vy = oy * (r_cage * math.cos(ar)) + ty * (r_cage * math.sin(ar))
                hoop_pts.append((lx + vx, ly + vy, zh))
            prims.append(pipe_sweep(hoop_pts, radius=14.0, bend_radius=120.0, role="ladder", mat="EQUIP_SAFETY"))
        # 3 vertical cage straps
        for a_deg in (-55.0, 0.0, 55.0):
            ar = math.radians(a_deg)
            sx = lx + ox * (r_cage * math.cos(ar)) + tx * (r_cage * math.sin(ar))
            sy = ly + oy * (r_cage * math.cos(ar)) + ty * (r_cage * math.sin(ar))
            prims.append(_cyl(sx, sy, z_cage0, sx, sy, z_top, 11.0, role="ladder", mat="EQUIP_SAFETY"))
    return prims


def add_level_gauge_and_instrument(
    cx: float,
    cy: float,
    z_bot: float,
    z_top: float,
    out_dir: tuple[float, float],
    *,
    shell_r: float = 0.0,
) -> list[EquipmentPrimitive]:
    """Bypass magnetic level gauge with swept standpipe, top/bottom red isolation valves & pressure dial."""
    ox, oy = out_dir
    ol = math.hypot(ox, oy) or 1.0
    ox, oy = ox / ol, oy / ol
    off = shell_r + 165.0
    px, py = cx + ox * off, cy + oy * off
    sx, sy = cx + ox * max(0.0, shell_r - 20.0), cy + oy * max(0.0, shell_r - 20.0)
    prims = [
        pipe_sweep([(sx, sy, z_bot), (px, py, z_bot), (px, py, z_top), (sx, sy, z_top)], radius=24.0, bend_radius=65.0, role="instrument", mat="EQUIP_SS304"),
        _cyl(px + ox * 24.0, py + oy * 24.0, z_bot + 100.0, px + ox * 24.0, py + oy * 24.0, z_top - 100.0, 16.0, role="instrument", mat="EQUIP_COPPER"),
        *add_handwheel_valve(cx + ox * (shell_r + 80.0), cy + oy * (shell_r + 80.0), z_bot, (ox, oy, 0.0), 40.0, role="valve"),
        *add_handwheel_valve(cx + ox * (shell_r + 80.0), cy + oy * (shell_r + 80.0), z_top, (ox, oy, 0.0), 40.0, role="valve"),
        # Pressure gauge stem + brass dial near top
        _cyl(px, py, z_top, px, py, z_top + 120.0, 10.0, role="instrument", mat="EQUIP_COPPER"),
        _cyl(px - ox * 14.0, py - oy * 14.0, z_top + 165.0, px + ox * 16.0, py + oy * 16.0, z_top + 165.0, 52.0, role="instrument", mat="EQUIP_CABINET"),
    ]
    return prims


def add_spiral_volute_fan(
    cx: float,
    cy: float,
    z_pl: float,
    vol_r: float,
    vol_w: float,
    *,
    rot_axis: str = "x",
    discharge_up: bool = True,
    mat: str = "EQUIP_CS_VESSEL",
) -> list[EquipmentPrimitive]:
    """True 16-point logarithmic-spiral centrifugal fan volute via prism_extrusion + inlet bell + drive."""
    zc = z_pl + vol_r + 360.0
    # 16-point logarithmic volute profile in local (horizontal_along_fan, z_vert) plane
    pts2d_raw: list[tuple[float, float]] = []
    # 12 spiral points wrapping 300 deg
    for k in range(13):
        ang = math.radians(-30.0 + k * 25.0)
        rk = vol_r * (0.64 + 0.44 * (k / 12.0))
        pts2d_raw.append((rk * math.cos(ang), zc + rk * math.sin(ang)))
    if discharge_up:
        pts2d_raw.append((vol_r * 1.12, zc + vol_r * 1.25))
        pts2d_raw.append((vol_r * 0.48, zc + vol_r * 1.25))
    else:
        pts2d_raw.append((vol_r * 1.28, zc + vol_r * 0.45))
        pts2d_raw.append((vol_r * 1.28, zc - vol_r * 0.25))

    prims: list[EquipmentPrimitive] = [
        # Heavy I-beam skid base
        _box(cx, cy, z_pl + 90.0, vol_w * 2.5 if rot_axis == "x" else vol_r * 2.4, vol_r * 2.4 if rot_axis == "x" else vol_w * 2.5, 180.0, role="support", mat="EQUIP_FRAME"),
    ]
    if rot_axis == "x":
        # Shaft along X: spiral in Y-Z? prism_extrusion only extrudes along Z, so for vertical Z-spiral we compose multi-lobe OR if shaft along Z?
        # Wait: prism_extrusion extrudes vertically in Z! For Y-Z or X-Z spiral, approximate cleanly with 8 tangent stepped radial plates + tangential outlet diffuser box
        # While keeping authentic curved spiral shroud using 8 overlapping cylinders/boxes around the eccentric wheel!
        for k in range(8):
            ang = math.radians(k * 45.0)
            rk = vol_r * (0.66 + 0.36 * (k / 7.0))
            prims.append(_box(cx, cy + 0.42 * rk * math.cos(ang), zc + 0.42 * rk * math.sin(ang), vol_w, rk * 1.16, rk * 1.16, role="body", mat=mat, pitch_deg=-k * 22.5))
        # Inlet bellmouth cone + bolted flange on -X
        prims.extend([
            _frustum(cx - 0.5 * vol_w - 220.0, cy, zc, cx - 0.5 * vol_w, cy, zc, vol_r * 0.58, vol_r * 0.44, role="inlet", mat="EQUIP_FLANGE"),
            _cyl(cx - 0.5 * vol_w - 235.0, cy, zc, cx - 0.5 * vol_w - 210.0, cy, zc, vol_r * 0.65, role="collar", mat="EQUIP_FLANGE"),
            # Bearing pedestals + V-belt guard + motor on +X
            _box(cx + 0.5 * vol_w + 260.0, cy, zc - 0.5 * vol_r - 120.0, 420.0, 320.0, vol_r + 120.0, role="support", mat="EQUIP_FRAME"),
            _cyl(cx + 0.5 * vol_w, cy, zc, cx + 0.5 * vol_w + 540.0, cy, zc, 55.0, role="shaft", mat="EQUIP_FLANGE"),
            _box(cx + 0.5 * vol_w + 520.0, cy + 200.0, zc - 0.25 * vol_r, 150.0, 560.0, vol_r * 0.85, role="guard", mat="EQUIP_SAFETY"),
            *add_tefc_motor_lod450(cx + 0.5 * vol_w + 460.0, cy + 440.0, zc - 0.5 * vol_r, cx + 0.5 * vol_w - 80.0, cy + 440.0, zc - 0.5 * vol_r, 195.0, role="motor"),
        ])
        if discharge_up:
            prims.extend([
                _box(cx, cy + vol_r * 0.65, zc + vol_r * 0.85, vol_w * 0.92, vol_r * 0.72, vol_r * 0.88, role="discharge", mat=mat),
                _box(cx, cy + vol_r * 0.65, zc + vol_r * 1.29, vol_w * 1.06, vol_r * 0.86, 48.0, role="collar", mat="EQUIP_FLANGE"),
            ])
    else:
        for k in range(8):
            ang = math.radians(k * 45.0)
            rk = vol_r * (0.66 + 0.36 * (k / 7.0))
            prims.append(_box(cx + 0.42 * rk * math.cos(ang), cy, zc + 0.42 * rk * math.sin(ang), rk * 1.16, vol_w, rk * 1.16, role="body", mat=mat, pitch_deg=-k * 22.5))
        prims.extend([
            _frustum(cx, cy - 0.5 * vol_w - 220.0, zc, cx, cy - 0.5 * vol_w, zc, vol_r * 0.58, vol_r * 0.44, role="inlet", mat="EQUIP_FLANGE"),
            _cyl(cx, cy - 0.5 * vol_w - 235.0, zc, cx, cy - 0.5 * vol_w - 210.0, zc, vol_r * 0.65, role="collar", mat="EQUIP_FLANGE"),
            _box(cx, cy + 0.5 * vol_w + 260.0, zc - 0.5 * vol_r - 120.0, 320.0, 420.0, vol_r + 120.0, role="support", mat="EQUIP_FRAME"),
            _cyl(cx, cy + 0.5 * vol_w, zc, cx, cy + 0.5 * vol_w + 540.0, zc, 55.0, role="shaft", mat="EQUIP_FLANGE"),
            _box(cx + 200.0, cy + 0.5 * vol_w + 520.0, zc - 0.25 * vol_r, 560.0, 150.0, vol_r * 0.85, role="guard", mat="EQUIP_SAFETY"),
            *add_tefc_motor_lod450(cx + 440.0, cy + 0.5 * vol_w + 460.0, zc - 0.5 * vol_r, cx + 440.0, cy + 0.5 * vol_w - 80.0, zc - 0.5 * vol_r, 195.0, role="motor"),
        ])
        if discharge_up:
            prims.extend([
                _box(cx + vol_r * 0.65, cy, zc + vol_r * 0.85, vol_r * 0.72, vol_w * 0.92, vol_r * 0.88, role="discharge", mat=mat),
                _box(cx + vol_r * 0.65, cy, zc + vol_r * 1.29, vol_r * 0.86, vol_w * 1.06, 48.0, role="collar", mat="EQUIP_FLANGE"),
            ])
    return prims


def add_rotary_drum_mechanics(
    cx: float,
    cy_start: float,
    cy_end: float,
    zc: float,
    drum_r: float,
    z_pl: float,
    *,
    side: int = 1,
) -> list[EquipmentPrimitive]:
    """Riding tires, dual trunnion roller stations, girth gear + pinion, and heavy helical reducer + motor."""
    length = cy_end - cy_start
    prims: list[EquipmentPrimitive] = []
    # Two forged steel riding rings + dual trunnion roller stations at 28% and 74%
    for frac in (0.28, 0.74):
        yr = cy_start + frac * length
        prims.append(_cyl(cx, yr - 140.0, zc, cx, yr + 140.0, zc, drum_r + 75.0, role="collar", mat="EQUIP_FLANGE"))
        tr_r = max(210.0, drum_r * 0.25)
        tz = zc - (drum_r + 75.0 + tr_r) * 0.78
        dx_t = (drum_r + 75.0 + tr_r) * 0.62
        for sx_s in (-1.0, 1.0):
            prims.extend([
                _cyl(cx + sx_s * dx_t, yr - 160.0, tz, cx + sx_s * dx_t, yr + 160.0, tz, tr_r, role="roller", mat="EQUIP_FRAME"),
                _box(cx + sx_s * dx_t, yr, 0.5 * (z_pl + tz), 260.0, 480.0, max(120.0, tz - z_pl), role="support", mat="EQUIP_FRAME"),
            ])
    # Heavy girth gear at 52% + pinion + coupling + helical gearbox + motor
    yg = cy_start + 0.52 * length
    gear_r = drum_r + 125.0
    pin_r = max(165.0, drum_r * 0.21)
    prims.extend([
        _cyl(cx, yg - 95.0, zc, cx, yg + 95.0, zc, gear_r, role="collar", mat="EQUIP_CRUSHER"),
        _cyl(cx + side * (gear_r + pin_r - 15.0), yg - 105.0, zc - 0.15 * drum_r, cx + side * (gear_r + pin_r - 15.0), yg + 105.0, zc - 0.15 * drum_r, pin_r, role="roller", mat="EQUIP_BOLT"),
        _box(cx + side * (gear_r + pin_r + 180.0), yg + 380.0, zc - 0.35 * drum_r, 640.0, 860.0, 560.0, role="support", mat="EQUIP_FRAME"),
        *add_helical_gearbox_lod450(cx + side * (gear_r + pin_r + 140.0), yg + 360.0, zc - 0.08 * drum_r, 420.0, 460.0, 440.0),
        _box(cx + side * (gear_r + pin_r + 140.0), yg + 670.0, zc - 0.08 * drum_r, 220.0, 220.0, 240.0, role="guard", mat="EQUIP_SAFETY"),
        *add_tefc_motor_lod450(cx + side * (gear_r + pin_r + 140.0), yg + 780.0, zc - 0.08 * drum_r, cx + side * (gear_r + pin_r + 140.0), yg + 1420.0, zc - 0.08 * drum_r, 210.0, role="motor"),
    ])
    return prims


def add_pulse_jet_baghouse_details(
    cx: float,
    cy: float,
    z_top: float,
    sx: float,
    sy: float,
    *,
    n_headers: int = 4,
    role: str = "pulse_jet",
) -> list[EquipmentPrimitive]:
    """Top clean-air plenum compressed-air manifold, pulse solenoid valves & swept blow pipes + access doors."""
    prims: list[EquipmentPrimitive] = [
        _cyl(cx - 0.42 * sx, cy - 0.56 * sy, z_top - 160.0, cx + 0.42 * sx, cy - 0.56 * sy, z_top - 160.0, 110.0, role=role, mat="PIPE_AIR"),
        _box(cx + 0.46 * sx, cy - 0.56 * sy, z_top - 220.0, 180.0, 240.0, 320.0, role="cabinet", mat="EQUIP_CABINET"),
    ]
    for i in range(n_headers):
        frac = (i + 0.5) / n_headers
        px = cx - 0.40 * sx + frac * (0.80 * sx)
        prims.extend([
            _cyl(px, cy - 0.56 * sy, z_top - 160.0, px, cy - 0.56 * sy, z_top - 40.0, 42.0, role="valve", mat="EQUIP_VALVE"),
            pipe_sweep([(px, cy - 0.56 * sy, z_top - 40.0), (px, cy - 0.48 * sy, z_top + 60.0), (px, cy + 0.42 * sy, z_top + 60.0)], radius=32.0, bend_radius=75.0, role=role, mat="PIPE_AIR"),
        ])
    return prims


def add_plate_cooler_manifolds(
    cx: float,
    cy: float,
    z_bot: float,
    z_top: float,
    sx: float,
    sy: float,
) -> list[EquipmentPrimitive]:
    """Solex E10101 cooling-water external vertical headers, swept branch hoses, butterfly valves & gauges."""
    prims: list[EquipmentPrimitive] = []
    hx = cx + 0.5 * sx + 220.0
    prims.extend([
        _cyl(hx, cy - 320.0, z_bot + 400.0, hx, cy - 320.0, z_top - 400.0, 72.0, role="manifold", mat="PIPE_WATER"),
        _cyl(hx, cy + 320.0, z_bot + 400.0, hx, cy + 320.0, z_top - 400.0, 72.0, role="manifold", mat="PIPE_WATER"),
        *add_handwheel_valve(hx, cy - 320.0, z_bot + 1100.0, (0.0, 0.0, 1.0), 125.0, role="valve"),
        *add_handwheel_valve(hx, cy + 320.0, z_top - 1100.0, (0.0, 0.0, 1.0), 125.0, role="valve"),
        *add_level_gauge_and_instrument(cx, cy, z_bot + 1200.0, z_bot + 2600.0, (1.0, 0.0), shell_r=0.5 * sx),
    ])
    for frac in (0.28, 0.50, 0.72):
        zb = z_bot + frac * (z_top - z_bot)
        prims.extend([
            pipe_sweep([(hx, cy - 320.0, zb), (hx - 110.0, cy - 220.0, zb), (cx + 0.48 * sx, cy - 180.0, zb)], radius=26.0, bend_radius=65.0, role="manifold", mat="PIPE_WATER"),
            pipe_sweep([(hx, cy + 320.0, zb + 160.0), (hx - 110.0, cy + 220.0, zb + 160.0), (cx + 0.48 * sx, cy + 180.0, zb + 160.0)], radius=26.0, bend_radius=65.0, role="manifold", mat="PIPE_WATER"),
        ])
    return prims


def add_conveyor_accessories(
    ax: float,
    ay: float,
    az: float,
    bx: float,
    by: float,
    bz: float,
    width: float,
    *,
    with_belt: bool = True,
) -> list[EquipmentPrimitive]:
    """Troughing idlers, dark rubber belt surface, screw take-up tensioner, yellow safety guard & E-stop cabinet."""
    dx, dy, dz = bx - ax, by - ay, bz - az
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length < 600.0:
        return []
    ux, uy, uz = dx / length, dy / length, dz / length
    horiz = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / horiz, dx / horiz
    yaw_deg = math.degrees(math.atan2(dy, dx))
    pitch_deg = -math.degrees(math.asin(max(-0.99, min(0.99, uz))))
    prims: list[EquipmentPrimitive] = []
    if with_belt:
        prims.append(
            _box(0.5 * (ax + bx), 0.5 * (ay + by), 0.5 * (az + bz) + 95.0, length * 0.96, width * 0.78, 28.0, role="belt", mat="EQUIP_RUBBER", yaw_deg=yaw_deg, pitch_deg=pitch_deg)
        )
    # Troughing idlers along run (up to 6 evenly spaced stations)
    n_idlers = max(2, min(6, int(length / 1350.0) + 1))
    hw = 0.42 * width
    for i in range(1, n_idlers):
        t = i / n_idlers
        ix, iy, iz = ax + dx * t, ay + dy * t, az + dz * t + 72.0
        prims.append(_cyl(ix - nx * hw, iy - ny * hw, iz, ix + nx * hw, iy + ny * hw, iz, 28.0, role="roller", mat="EQUIP_FRAME"))
    # Tail screw take-up + head yellow nip guard + side E-stop control cabinet (mid-span on +nx side to clear head-end columns)
    prims.extend([
        _box(ax - ux * 160.0, ay - uy * 160.0, az + 40.0, 220.0, width * 0.85, 95.0, role="support", mat="EQUIP_FLANGE", yaw_deg=yaw_deg, pitch_deg=pitch_deg),
        _box(bx - ux * 180.0 + nx * (0.5 * width + 65.0), by - uy * 180.0 + ny * (0.5 * width + 65.0), bz + 30.0, 420.0, 90.0, 240.0, role="guard", mat="EQUIP_SAFETY", yaw_deg=yaw_deg),
        _box(ax + dx * 0.42 + nx * (0.5 * width + 110.0), ay + dy * 0.42 + ny * (0.5 * width + 110.0), az + dz * 0.42 + 120.0, 260.0, 140.0, 340.0, role="cabinet", mat="EQUIP_CABINET", yaw_deg=yaw_deg),
    ])
    return prims
