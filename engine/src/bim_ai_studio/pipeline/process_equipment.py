from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from bim_ai_studio.pipeline.mech_details import (
    add_bolted_manhole,
    add_caged_ladder_lod450,
    add_conveyor_accessories,
    add_handwheel_valve,
    add_helical_gearbox_lod450,
    add_level_gauge_and_instrument,
    add_plate_cooler_manifolds,
    add_pulse_jet_baghouse_details,
    add_tefc_motor_lod450,
    pipe_sweep,
)
from bim_ai_studio.schema.models import (
    EquipmentElement,
    EquipmentNozzle,
    EquipmentPrimitive,
    Point2D,
    Point3D,
    SourceRef,
    make_business_id,
)

_DATA_DIR = Path(__file__).resolve().parent / "data"
_PROCESS_DWG = "云天化工艺施工图纸1016.dwg"


def _load_nwd_contacts() -> dict[str, list[dict[str, Any]]]:
    p = _DATA_DIR / "nwd_eq_pipe_contacts.json"
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def _pt3(x: float, y: float, z: float) -> Point3D:
    return Point3D(x_mm=round(x, 1), y_mm=round(y, 1), z_mm=round(z, 1))


def _box(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    *,
    role: str = "body",
    mat: str = "",
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
) -> EquipmentPrimitive:
    return EquipmentPrimitive(
        shape="box",
        part_role=role,
        material=mat,
        center_mm=_pt3(cx, cy, cz),
        size_x_mm=round(sx, 1),
        size_y_mm=round(sy, 1),
        size_z_mm=round(sz, 1),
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
    r: float,
    *,
    role: str = "body",
    mat: str = "",
) -> EquipmentPrimitive:
    return EquipmentPrimitive(
        shape="cylinder",
        part_role=role,
        material=mat,
        start_mm=_pt3(x0, y0, z0),
        end_mm=_pt3(x1, y1, z1),
        radius_mm=round(r, 1),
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
    mat: str = "",
) -> EquipmentPrimitive:
    return EquipmentPrimitive(
        shape="frustum",
        part_role=role,
        material=mat,
        start_mm=_pt3(x0, y0, z0),
        end_mm=_pt3(x1, y1, z1),
        radius_mm=round(r0, 1),
        radius_end_mm=round(r1, 1),
    )


def _rect_frustum(
    x0: float,
    y0: float,
    z0: float,
    sx0: float,
    sy0: float,
    x1: float,
    y1: float,
    z1: float,
    sx1: float,
    sy1: float,
    *,
    yaw_deg: float = 0.0,
    role: str = "hopper",
    mat: str = "",
) -> EquipmentPrimitive:
    if z1 < z0:
        x0, y0, z0, sx0, sy0, x1, y1, z1, sx1, sy1 = x1, y1, z1, sx1, sy1, x0, y0, z0, sx0, sy0
    return EquipmentPrimitive(
        shape="rect_frustum",
        part_role=role,
        material=mat,
        start_mm=_pt3(x0, y0, z0),
        end_mm=_pt3(x1, y1, z1),
        size_x_mm=round(max(25.0, sx0), 1),
        size_y_mm=round(max(25.0, sy0), 1),
        top_size_x_mm=round(max(25.0, sx1), 1),
        top_size_y_mm=round(max(25.0, sy1), 1),
        yaw_deg=round(yaw_deg, 2),
    )


def _dome(
    cx: float,
    cy: float,
    cz: float,
    r: float,
    h: float,
    *,
    axis_z: float = 1.0,
    role: str = "head",
    mat: str = "",
) -> EquipmentPrimitive:
    return EquipmentPrimitive(
        shape="dome",
        part_role=role,
        material=mat,
        center_mm=_pt3(cx, cy, cz),
        radius_mm=round(r, 1),
        height_mm=round(h, 1),
        axis_z=axis_z,
    )


def _prism(
    pts: list[tuple[float, float]],
    zb: float,
    zt: float,
    *,
    role: str = "body",
    mat: str = "",
) -> EquipmentPrimitive:
    return EquipmentPrimitive(
        shape="prism_extrusion",
        part_role=role,
        material=mat,
        base_points_mm=[Point2D(x_mm=round(x, 1), y_mm=round(y, 1)) for x, y in pts],
        z_bottom_mm=round(zb, 1),
        z_top_mm=round(zt, 1),
    )


def _noz(
    tag: str,
    dn: float,
    x: float,
    y: float,
    z: float,
    dx: float,
    dy: float,
    dz: float,
    pipe: str = "",
    length: float = 180.0,
) -> EquipmentNozzle:
    n = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    return EquipmentNozzle(
        tag=tag,
        dn_mm=float(dn),
        position_mm=_pt3(x, y, z),
        direction=(round(dx / n, 4), round(dy / n, 4), round(dz / n, 4)),
        length_mm=float(length),
        connected_pipe=pipe,
    )


def _src(sheet: str, title: str, raw: str) -> SourceRef:
    return SourceRef(
        file=_PROCESS_DWG,
        sheet_id=sheet,
        sheet_title=title,
        method="deterministic",
        raw_text=raw,
        confirmation_status="confirmed",
    )


def _make_eq(
    project_id: str,
    code: str,
    name: str,
    eq_type: str,
    zone: str,
    spec: str,
    material: str,
    anchor: tuple[float, float, float],
    primitives: list[EquipmentPrimitive],
    nozzles: list[EquipmentNozzle] | None = None,
    *,
    sheet: str = "HY202609G-GY10104",
) -> EquipmentElement:
    return EquipmentElement(
        business_id=make_business_id(project_id, "equipment", f"EQ:{code}"),
        code=code,
        name=name,
        equipment_type=eq_type,
        zone=zone,  # type: ignore[arg-type]
        spec=spec,
        material=material,
        anchor_mm=_pt3(*anchor),
        primitives=primitives,
        nozzles=nozzles or [],
        source=_src(sheet, f"{code} {name}", spec or name),
    )


def _conveyor_run(
    x0: float,
    y0: float,
    z0: float,
    x1: float,
    y1: float,
    z1: float,
    width: float,
    height: float,
    *,
    role: str = "conveyor",
    mat: str = "EQUIP_CONVEYOR",
    kind: str = "scraper",
    with_rollers: bool = True,
    with_drive: bool = True,
    drive_pos: str = "side",
) -> list[EquipmentPrimitive]:
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    horiz = math.hypot(dx, dy) or 1.0
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    yaw = math.degrees(math.atan2(dy, dx))
    pitch = -math.degrees(math.atan2(dz, horiz))
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    ux, uy = dx / horiz, dy / horiz
    nx, ny = -uy, ux

    if kind == "screw":
        r_pipe = max(90.0, width * 0.5)
        prims: list[EquipmentPrimitive] = [
            _cyl(x0, y0, z0, x1, y1, z1, r_pipe, role=role, mat=mat),
        ]
        for frac in (0.20, 0.45, 0.70, 0.90):
            fx, fy, fz = x0 + dx * frac, y0 + dy * frac, z0 + dz * frac
            prims.append(
                _cyl(
                    fx - ux * 20.0,
                    fy - uy * 20.0,
                    fz - (dz / length) * 20.0,
                    fx + ux * 20.0,
                    fy + uy * 20.0,
                    fz + (dz / length) * 20.0,
                    r_pipe + 24.0,
                    role="collar",
                    mat="EQUIP_FLANGE",
                )
            )
        # Flanged square inlet hopper (or collar) + discharge chute + bottom leg pedestals
        prims.extend(
            [
                _box(x0 + ux * 220.0, y0 + uy * 220.0, z0 + r_pipe + 140.0, 420.0, 420.0, 220.0, role="inlet", mat="EQUIP_SS304", yaw_deg=yaw),
                _box(x0 + ux * 220.0, y0 + uy * 220.0, z0 + r_pipe + 250.0, 480.0, 480.0, 35.0, role="collar", mat="EQUIP_FLANGE", yaw_deg=yaw),
                _cyl(x1 - ux * 200.0, y1 - uy * 200.0, z1, x1 - ux * 200.0, y1 - uy * 200.0, z1 - r_pipe - 160.0, r_pipe * 0.72, role="outlet", mat="EQUIP_SS304"),
            ]
        )
        if with_drive:
            rx0, ry0, rz0 = x1, y1, z1
            rx1, ry1, rz1 = x1 + ux * 320.0, y1 + uy * 320.0, z1 + (dz / length) * 320.0
            prims.append(_cyl(rx0, ry0, rz0, rx1, ry1, rz1, r_pipe * 0.82, role="reducer", mat="EQUIP_FRAME"))
            prims.extend(_add_finned_motor(rx1, ry1, rz1, rx1 + ux * 460.0, ry1 + uy * 460.0, rz1 + (dz / length) * 460.0, min(175.0, r_pipe * 0.88), role="motor"))
        return prims

    if kind == "u_screw":
        # WLS400 U-trough shaftless screw conveyor (8.4/8.12 drawing): U-trough + bolted flat lid + 400x500 flanges + discharge-end gearmotor
        prims = [
            _box(cx, cy, cz, length, width, height, role=role, mat="EQUIP_SS304", yaw_deg=yaw, pitch_deg=pitch),
            _box(cx, cy, cz + height * 0.52, length * 0.98, width + 50.0, 35.0, role="collar", mat="EQUIP_FLANGE", yaw_deg=yaw, pitch_deg=pitch),
            _box(x0 + ux * 280.0, y0 + uy * 280.0, z0 + height * 0.68, 420.0, 500.0, 180.0, role="inlet", mat="EQUIP_SS304", yaw_deg=yaw),
            _box(x0 + ux * 280.0, y0 + uy * 280.0, z0 + height * 0.79, 480.0, 560.0, 36.0, role="collar", mat="EQUIP_FLANGE", yaw_deg=yaw),
            _box(x1 - ux * 280.0, y1 - uy * 280.0, z1 - height * 0.65, 420.0, 500.0, 220.0, role="outlet", mat="EQUIP_SS304", yaw_deg=yaw),
            _box(x1 + ux * 220.0, y1 + uy * 220.0, z1, 380.0, 340.0, 380.0, role="reducer", mat="EQUIP_FRAME", yaw_deg=yaw),
            *add_bolted_manhole(cx, cy, cz + height * 0.52, (0.0, 0.0, 1.0), radius=145.0, neck_len=65.0),
        ]
        prims.extend(_add_finned_motor(x1 + ux * 410.0, y1 + uy * 410.0, z1, x1 + ux * 860.0, y1 + uy * 860.0, z1, 155.0, role="motor"))
        return prims

    # Belt / Scraper conveyor: prims[0] MUST remain the main body box for exact clearance tests!
    prims = [
        _box(cx, cy, cz, length, width, height, role=role, mat=mat, yaw_deg=yaw, pitch_deg=pitch),
    ]
    prims.extend(add_conveyor_accessories(x0, y0, z0, x1, y1, z1, width, with_belt=(kind == "belt")))
    if kind == "belt":
        str_off = max(40.0, width * 0.5 - 38.0)
        for sgn in (-1.0, 1.0):
            prims.append(
                _box(
                    cx + nx * str_off * sgn,
                    cy + ny * str_off * sgn,
                    cz - height * 0.12,
                    length * 0.98,
                    70.0,
                    height * 0.72,
                    role="frame",
                    mat="EQUIP_FRAME",
                    yaw_deg=yaw,
                    pitch_deg=pitch,
                )
            )
        if length > 2400.0:
            sk_t = min(0.28, 1200.0 / length)
            prims.append(
                _box(
                    x0 + dx * sk_t,
                    y0 + dy * sk_t,
                    z0 + dz * sk_t + height * 0.65,
                    min(1800.0, length * 0.25),
                    width * 0.78,
                    height * 0.55,
                    role="skirt",
                    mat="EQUIP_SS304",
                    yaw_deg=yaw,
                    pitch_deg=pitch,
                )
            )
    else:
        # Sealed MS40/MS63 scraper casing: ~2000mm sectional top flange ribs + tail tensioner + 2500mm base pads
        n_ribs = max(2, min(10, int(length // 2500.0)))
        for k in range(1, n_ribs):
            t = k / n_ribs
            rx, ry, rz = x0 + dx * t, y0 + dy * t, z0 + dz * t
            prims.append(
                _box(
                    rx,
                    ry,
                    rz + height * 0.5 + 24.0,
                    90.0,
                    width * 0.98,
                    48.0,
                    role="collar",
                    mat="EQUIP_FLANGE",
                    yaw_deg=yaw,
                    pitch_deg=pitch,
                )
            )
        prims.append(
            _box(
                x0 + ux * 180.0,
                y0 + uy * 180.0,
                z0,
                380.0,
                width * 0.98,
                height * 1.14,
                role="tail_box",
                mat="EQUIP_FRAME",
                yaw_deg=yaw,
            )
        )

    if with_rollers:
        prims.extend(
            [
                _cyl(
                    x0 - nx * (width * 0.52),
                    y0 - ny * (width * 0.52),
                    z0,
                    x0 + nx * (width * 0.52),
                    y0 + ny * (width * 0.52),
                    z0,
                    max(95.0, height * 0.44),
                    role="roller",
                    mat="EQUIP_FRAME",
                ),
                _cyl(
                    x1 - nx * (width * 0.52),
                    y1 - ny * (width * 0.52),
                    z1,
                    x1 + nx * (width * 0.52),
                    y1 + ny * (width * 0.52),
                    z1,
                    max(105.0, height * 0.48),
                    role="roller",
                    mat="EQUIP_FRAME",
                ),
            ]
        )
    if with_drive:
        if kind == "scraper" and drive_pos == "top_left":
            # Signed 8.4 drawing: upper-left overhead DCY reducer + vertical 24A-2 chain guard + YBX5 motor
            z_ov = z1 + height * 0.5 + 240.0
            prims.extend(
                [
                    _box(x1 - ux * 220.0 + nx * (width * 0.44), y1 - uy * 220.0 + ny * (width * 0.44), z_ov - 180.0, 620.0, 280.0, 120.0, role="support", mat="EQUIP_FRAME", yaw_deg=yaw),
                    *add_helical_gearbox_lod450(x1 - ux * 120.0 + nx * (width * 0.42), y1 - uy * 120.0 + ny * (width * 0.42), z_ov, 420.0, 380.0, 420.0, yaw_deg=yaw),
                    _box(x1 - ux * 120.0 + nx * (width * 0.56), y1 - uy * 120.0 + ny * (width * 0.56), 0.5 * (z1 + z_ov), 220.0, 95.0, (z_ov - z1) + 220.0, role="guard", mat="EQUIP_SAFETY", yaw_deg=yaw),
                ]
            )
            m0 = (x1 - ux * 330.0 + nx * (width * 0.42), y1 - uy * 330.0 + ny * (width * 0.42), z_ov + 20.0)
            m1 = (m0[0] - ux * 540.0, m0[1] - uy * 540.0, m0[2])
            prims.extend(_add_finned_motor(*m0, *m1, min(185.0, height * 0.42), role="motor"))
        else:
            side_sgn = -1.0 if drive_pos == "side_right" else 1.0
            red_a = (x1 + nx * side_sgn * (width * 0.46), y1 + ny * side_sgn * (width * 0.46), z1)
            red_b = (x1 + nx * side_sgn * (width * 0.72), y1 + ny * side_sgn * (width * 0.72), z1)
            mot_b = (x1 + nx * side_sgn * (width * 0.72 + 540.0), y1 + ny * side_sgn * (width * 0.72 + 540.0), z1)
            prims.extend(add_helical_gearbox_lod450(0.5 * (red_a[0] + red_b[0]), 0.5 * (red_a[1] + red_b[1]), z1, min(320.0, height * 0.8), min(320.0, height * 0.8), min(340.0, height * 0.85), yaw_deg=yaw))
            prims.append(_cyl(red_b[0] - nx * side_sgn * 40.0, red_b[1] - ny * side_sgn * 40.0, z1, red_b[0] + nx * side_sgn * 60.0, red_b[1] + ny * side_sgn * 60.0, z1, min(145.0, height * 0.36), role="guard", mat="EQUIP_SAFETY"))
            prims.extend(_add_finned_motor(red_b[0] + nx * side_sgn * 50.0, red_b[1] + ny * side_sgn * 50.0, z1, *mot_b, min(195.0, height * 0.45), role="motor"))
    return prims


def _pipe_nozzle_to_center(
    tag: str,
    dn: float,
    contact: list[float],
    eq_xy: tuple[float, float],
    pipe_name: str,
    *,
    vertical_dir: float = 0.0,
    stub_len: float = 200.0,
) -> EquipmentNozzle:
    px, py, pz = contact
    if abs(vertical_dir) > 0.5:
        dir_vec = (0.0, 0.0, 1.0 if vertical_dir > 0 else -1.0)
    else:
        vx, vy = px - eq_xy[0], py - eq_xy[1]
        if math.hypot(vx, vy) < 10.0:
            dir_vec = (0.0, 0.0, 1.0)
        else:
            dir_vec = (vx, vy, 0.0)
    return _noz(tag, dn, px, py, pz, *dir_vec, pipe=pipe_name, length=stub_len)


def _auto_nozzles_from_nwd(
    contacts: list[dict[str, Any]],
    eq_xy: tuple[float, float],
    z_bot: float,
    z_top: float,
    dn_map: dict[str, float] | None = None,
) -> list[EquipmentNozzle]:
    out: list[EquipmentNozzle] = []
    dn_map = dn_map or {}
    for i, c in enumerate(contacts, 1):
        p = c["pipe"]
        xyz = c["contact_xyz"]
        dn = dn_map.get(p)
        if dn is None:
            if p.startswith("TG-"):
                dn = 300.0
            elif p.startswith("WG-") or p.startswith("XD-"):
                dn = 250.0
            elif p.startswith(("HA-", "PL-")):
                dn = 150.0
            elif p.startswith(("S10", "S05", "CWS", "CWR", "DW-")):
                dn = 125.0
            else:
                dn = 80.0
        vdir = 0.0
        if xyz[2] >= z_top - 120.0:
            vdir = 1.0
        elif xyz[2] <= z_bot + 120.0:
            vdir = -1.0
        out.append(_pipe_nozzle_to_center(f"N{i}", dn, xyz, eq_xy, p, vertical_dir=vdir))
    return out


def _add_finned_motor(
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
    """Build a LOD450 TEFC ribbed motor with 10 radial cooling fins, terminal box, lug & mounting foot."""
    return add_tefc_motor_lod450(x0, y0, z0, x1, y1, z1, radius, role=role)


def _add_vertical_vessel(
    cx: float,
    cy: float,
    z_tan_bot: float,
    z_tan_top: float,
    radius: float,
    *,
    mat: str = "EQUIP_SS304",
    agitator_kw: str = "",
    ear_z: float | None = None,
    support_z_floor: float | None = None,
    support_legs: int = 4,
    coil_rings: int = 0,
    manway_deg: float | None = None,
) -> list[EquipmentPrimitive]:
    head_h = max(180.0, radius * 0.34)
    prims: list[EquipmentPrimitive] = [
        _cyl(cx, cy, z_tan_bot, cx, cy, z_tan_top, radius, role="body", mat=mat),
        _dome(cx, cy, z_tan_top, radius, head_h, axis_z=1.0, role="head", mat=mat),
        _dome(cx, cy, z_tan_bot, radius, head_h, axis_z=-1.0, role="head", mat=mat),
        # Girth weld / reinforcement flange trim rings near top & bottom tangent lines
        _cyl(cx, cy, z_tan_bot - 22.0, cx, cy, z_tan_bot + 28.0, radius + 28.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(cx, cy, z_tan_top - 28.0, cx, cy, z_tan_top + 22.0, radius + 28.0, role="collar", mat="EQUIP_FLANGE"),
    ]
    if coil_rings > 0:
        for k in range(coil_rings):
            zk = z_tan_bot + (z_tan_top - z_tan_bot) * (0.18 + 0.66 * k / max(1, coil_rings - 1))
            prims.append(_cyl(cx, cy, zk - 36.0, cx, cy, zk + 36.0, radius + 36.0, role="jacket", mat=mat))
        # Side steam supply & condensate vertical manifold header along coil zone
        z_c0 = z_tan_bot + (z_tan_top - z_tan_bot) * 0.18
        z_c1 = z_tan_bot + (z_tan_top - z_tan_bot) * 0.84
        ang_h = math.radians((manway_deg if manway_deg is not None else 0.0) + 180.0)
        hx_c = cx + (radius + 90.0) * math.cos(ang_h)
        hy_c = cy + (radius + 90.0) * math.sin(ang_h)
        prims.append(_cyl(hx_c, hy_c, z_c0, hx_c, hy_c, z_c1, 42.0, role="header", mat="EQUIP_FLANGE"))

    if ear_z is not None:
        for deg in (0.0, 90.0, 180.0, 270.0):
            rad = math.radians(deg)
            lx = cx + (radius + 145.0) * math.cos(rad)
            ly = cy + (radius + 145.0) * math.sin(rad)
            # Horizontal bearing plate + twin vertical gusset ribs
            prims.append(_box(lx, ly, ear_z + 20.0, 260.0, 220.0, 40.0, role="support", mat="EQUIP_FRAME", yaw_deg=deg))
            prims.append(_box(lx - 20.0 * math.cos(rad), ly - 20.0 * math.sin(rad), ear_z + 190.0, 220.0, 28.0, 300.0, role="support", mat="EQUIP_FRAME", yaw_deg=deg))
            prims.append(_box(lx - 20.0 * math.cos(rad) - 70.0 * math.sin(rad), ly - 20.0 * math.sin(rad) + 70.0 * math.cos(rad), ear_z + 180.0, 200.0, 26.0, 280.0, role="support", mat="EQUIP_FRAME", yaw_deg=deg))

    if support_z_floor is not None and support_z_floor < z_tan_bot - head_h * 0.2:
        leg_h = z_tan_bot + 160.0 - support_z_floor
        leg_pts: list[tuple[float, float]] = []
        for k in range(support_legs):
            ang = math.radians(45.0 + 360.0 * k / support_legs)
            lx = cx + (radius - 90.0) * math.cos(ang)
            ly = cy + (radius - 90.0) * math.sin(ang)
            leg_pts.append((lx, ly))
            prims.append(_box(lx, ly, support_z_floor + 20.0, 260.0, 260.0, 40.0, role="support", mat="EQUIP_FRAME"))
            prims.append(_box(lx, ly, support_z_floor + 0.5 * leg_h, 140.0, 140.0, leg_h, role="support", mat="EQUIP_FRAME"))
        # Perimeter horizontal tie braces at mid-leg height if legs are tall
        if leg_h > 900.0 and len(leg_pts) >= 3:
            z_tie = support_z_floor + 0.48 * leg_h
            for i in range(len(leg_pts)):
                ax, ay = leg_pts[i]
                bx, by = leg_pts[(i + 1) % len(leg_pts)]
                prims.append(_cyl(ax, ay, z_tie, bx, by, z_tie, 38.0, role="support", mat="EQUIP_FRAME"))

    if agitator_kw:
        z_top_crown = z_tan_top + head_h
        # Bolted mounting flange + 4-post open lantern stool + mechanical seal + helical reducer + finned motor
        prims.extend(
            [
                _cyl(cx, cy, z_top_crown - 20.0, cx, cy, z_top_crown + 70.0, 310.0, role="collar", mat="EQUIP_FLANGE"),
                _cyl(cx, cy, z_top_crown + 70.0, cx, cy, z_top_crown + 220.0, 130.0, role="seal", mat="EQUIP_FLANGE"),
                _cyl(cx, cy, z_top_crown + 360.0, cx, cy, z_top_crown + 430.0, 290.0, role="support", mat="EQUIP_FRAME"),
                _cyl(cx, cy, z_top_crown + 430.0, cx, cy, z_top_crown + 790.0, 215.0, role="reducer", mat="EQUIP_FRAME"),
                _cyl(cx, cy, z_top_crown + 720.0, cx, cy, z_top_crown + 850.0, 165.0, role="guard", mat="RAILING_STEEL"),
            ]
        )
        for pdeg in (45.0, 135.0, 225.0, 315.0):
            prad = math.radians(pdeg)
            prims.append(_box(cx + 195.0 * math.cos(prad), cy + 195.0 * math.sin(prad), z_top_crown + 215.0, 65.0, 65.0, 310.0, role="support", mat="EQUIP_FRAME"))
        prims.extend(_add_finned_motor(cx, cy, z_top_crown + 850.0, cx, cy, z_top_crown + 1440.0, 215.0, role="motor"))

    if manway_deg is not None:
        rad = math.radians(manway_deg)
        mz = z_tan_bot + (z_tan_top - z_tan_bot) * 0.36
        prims.extend(add_bolted_manhole(cx + (radius - 20.0) * math.cos(rad), cy + (radius - 20.0) * math.sin(rad), mz, (math.cos(rad), math.sin(rad), 0.0), radius=220.0, neck_len=185.0, mat=mat))
    # Bypass magnetic level gauge with swept standpipe, top/bottom red valves & dial gauge
    lg_deg = (manway_deg if manway_deg is not None else 0.0) + 90.0
    lg_rad = math.radians(lg_deg)
    if ear_z is not None:
        z_lg0 = ear_z + 260.0
        z_lg1 = max(z_lg0 + 360.0, z_tan_top - 100.0)
    else:
        z_lg0 = z_tan_bot + 160.0
        z_lg1 = min(max(z_lg0 + 360.0, z_tan_top - 160.0), z_tan_bot + 2600.0)
    prims.extend(add_level_gauge_and_instrument(cx, cy, z_lg0, z_lg1, (math.cos(lg_rad), math.sin(lg_rad)), shell_r=radius))
    return prims


def _add_tower_mixing_tank(
    cx: float,
    cy: float,
    z_floor: float,
    diam: float,
    shell_h: float,
    ear_drop: float,
    *,
    mat: str = "EQUIP_SS304",
    outlet_degs: tuple[float, ...] = (45.0,),
) -> list[EquipmentPrimitive]:
    """High-tower mixing tank / melter strictly per 8.28 signed drawings (JLH20260707-01/02/03)."""
    r = 0.5 * diam
    dome_h = round(diam * 0.25, 1)
    z_cover = z_floor + ear_drop
    z_tan_bot = z_cover - shell_h + dome_h
    z_tan_top = z_cover
    prims: list[EquipmentPrimitive] = [
        _cyl(cx, cy, z_tan_bot, cx, cy, z_tan_top, r, role="body", mat=mat),
        _dome(cx, cy, z_tan_bot, r, dome_h, axis_z=-1.0, role="head", mat=mat),
        _cyl(cx, cy, z_cover - 30.0, cx, cy, z_cover + 45.0, r + 42.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(cx, cy, z_tan_bot - 22.0, cx, cy, z_tan_bot + 26.0, r + 28.0, role="collar", mat="EQUIP_FLANGE"),
    ]
    # 10 external Φ89x5 half-pipe steam heating coil rings + aluminum insulation cladding bands + vertical steam supply manifold
    z_c0 = z_tan_bot + 160.0
    z_c1 = z_cover - 240.0
    for k in range(10):
        zk = z_c0 + (z_c1 - z_c0) * (k / 9.0)
        prims.append(_cyl(cx, cy, zk - 32.0, cx, cy, zk + 32.0, r + 42.0, role="jacket", mat=mat))
    prims.append(_cyl(cx, cy, z_c0 - 40.0, cx, cy, z_c1 + 40.0, r + 48.0, role="jacket", mat="EQUIP_INSULATION"))
    # 4 welded ear support brackets seated cleanly on z_floor
    for deg in (0.0, 90.0, 180.0, 270.0):
        rad = math.radians(deg)
        lx, ly = cx + (r + 145.0) * math.cos(rad), cy + (r + 145.0) * math.sin(rad)
        prims.extend(
            [
                _box(lx, ly, z_floor + 22.0, 260.0, 220.0, 44.0, role="support", mat="EQUIP_FRAME", yaw_deg=deg),
                _box(lx - 15.0 * math.cos(rad), ly - 15.0 * math.sin(rad), z_floor + 190.0, 210.0, 32.0, 290.0, role="support", mat="EQUIP_FRAME", yaw_deg=deg),
            ]
        )
    # Top steel agitator bridge + lantern stool + RF137 helical gearbox + finned motor + bolted DN400 manhole
    prims.extend(
        [
            _box(cx, cy - 180.0, z_cover + 135.0, diam + 180.0, 140.0, 180.0, role="support", mat="EQUIP_FRAME"),
            _box(cx, cy + 180.0, z_cover + 135.0, diam + 180.0, 140.0, 180.0, role="support", mat="EQUIP_FRAME"),
            _cyl(cx, cy, z_cover + 45.0, cx, cy, z_cover + 165.0, 320.0, role="collar", mat="EQUIP_FLANGE"),
            _cyl(cx, cy, z_cover + 225.0, cx, cy, z_cover + 860.0, 240.0, role="support", mat="EQUIP_FRAME"),
            _cyl(cx, cy, z_cover + 860.0, cx, cy, z_cover + 980.0, 190.0, role="guard", mat="EQUIP_SAFETY"),
            *add_helical_gearbox_lod450(cx, cy, z_cover + 1240.0, 440.0, 440.0, 520.0),
            *_add_finned_motor(cx, cy, z_cover + 1500.0, cx, cy, z_cover + 2160.0, 225.0, role="motor"),
            *add_bolted_manhole(cx + r * 0.56, cy, z_cover + 45.0, (0.0, 0.0, 1.0), radius=210.0, neck_len=185.0, mat=mat),
            _cyl(cx, cy, z_tan_bot - dome_h - 140.0, cx, cy, z_tan_bot - dome_h + 20.0, 55.0, role="drain", mat="EQUIP_FLANGE"),
            *add_level_gauge_and_instrument(cx, cy, z_floor + 240.0, z_cover - 160.0, (0.866, 0.5), shell_r=r + 48.0),
        ]
    )
    # Tangential Φ159 discharge ports g / g1,g2 + red isolation handwheel valves & steam/thermowell ports
    for idx_o, odeg in enumerate(outlet_degs):
        orad = math.radians(odeg)
        oz = z_floor + 140.0 - idx_o * 360.0
        p0 = (cx + (r - 20.0) * math.cos(orad), cy + (r - 20.0) * math.sin(orad), oz)
        p1 = (cx + (r + 220.0) * math.cos(orad), cy + (r + 220.0) * math.sin(orad), oz)
        prims.append(_cyl(*p0, *p1, 80.0, role="outlet", mat="EQUIP_FLANGE"))
        prims.extend(add_handwheel_valve(cx + (r + 140.0) * math.cos(orad), cy + (r + 140.0) * math.sin(orad), oz, (math.cos(orad), math.sin(orad), 0.0), 159.0, role="valve"))
    for sdeg, sz in ((270.0, z_cover - 140.0), (255.0, z_cover - 140.0)):
        srad = math.radians(sdeg)
        prims.append(_cyl(cx + r * math.cos(srad), cy + r * math.sin(srad), sz, cx + (r + 180.0) * math.cos(srad), cy + (r + 180.0) * math.sin(srad), sz, 55.0, role="inlet", mat="EQUIP_FLANGE"))
        prims.extend(add_handwheel_valve(cx + (r + 120.0) * math.cos(srad), cy + (r + 120.0) * math.sin(srad), sz, (math.cos(srad), math.sin(srad), 0.0), 108.0, role="valve"))
    return prims


def _add_frp_scrubber(
    cx: float,
    cy: float,
    z_floor: float,
    *,
    with_stack: bool = False,
) -> list[EquipmentPrimitive]:
    """FRP wet scrubber T10101A/B per 9.2 signed drawings (YN2612101/02-00)."""
    r = 900.0
    z_dome = z_floor + 6000.0
    z_crown = z_floor + 6600.0
    prims: list[EquipmentPrimitive] = [
        _cyl(cx, cy, z_floor, cx, cy, z_dome, r, role="body", mat="EQUIP_FRP"),
        _dome(cx, cy, z_dome, r, 600.0, axis_z=1.0, role="head", mat="EQUIP_FRP"),
        _cyl(cx, cy, z_floor, cx, cy, z_floor + 90.0, r + 95.0, role="collar", mat="EQUIP_FRAME"),
        _cyl(cx, cy, z_floor + 1400.0, cx, cy, z_floor + 1460.0, r + 45.0, role="collar", mat="EQUIP_FRP"),
        _cyl(cx, cy, z_floor + 3600.0, cx, cy, z_floor + 3660.0, r + 45.0, role="collar", mat="EQUIP_FRP"),
        # 3x DN500 bolted manholes (g1/g2/g3) with 8-bolt rings & handwheel latches
        *add_bolted_manhole(cx + r - 30.0, cy, z_floor + 5500.0, (1.0, 0.0, 0.0), radius=260.0, neck_len=215.0, mat="EQUIP_FRP"),
        *add_bolted_manhole(cx, cy + r - 30.0, z_floor + 3050.0, (0.0, 1.0, 0.0), radius=260.0, neck_len=215.0, mat="EQUIP_FRP"),
        *add_bolted_manhole(cx - r + 30.0, cy, z_floor + 800.0, (-1.0, 0.0, 0.0), radius=260.0, neck_len=215.0, mat="EQUIP_FRP"),
        # DN800 side gas inlet A @ +2000 & top outlet B
        _cyl(cx, cy - r + 40.0, z_floor + 2000.0, cx, cy - r - 260.0, z_floor + 2000.0, 415.0, role="inlet", mat="EQUIP_FRP"),
        _cyl(cx, cy - r - 235.0, z_floor + 2000.0, cx, cy - r - 280.0, z_floor + 2000.0, 480.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(cx, cy, z_crown - 60.0, cx, cy, z_crown + 180.0, 415.0, role="outlet", mat="EQUIP_FRP"),
        # External swept spray-header supply riser + isolation valve + bypass level gauge h1-h2
        pipe_sweep([(cx - r - 220.0, cy + 280.0, z_floor + 300.0), (cx - r - 220.0, cy + 280.0, z_floor + 5000.0), (cx - r + 10.0, cy, z_floor + 5000.0)], radius=38.0, bend_radius=95.0, role="manifold", mat="PIPE_WATER"),
        *add_handwheel_valve(cx - r - 220.0, cy + 280.0, z_floor + 1450.0, (0.0, 0.0, 1.0), 80.0, role="valve"),
        *add_level_gauge_and_instrument(cx, cy, z_floor + 800.0, z_floor + 2600.0, (0.13, -0.99), shell_r=r),
    ]
    # 2 tiers x 4 radial DN50 removable spray-header flanged ports (c1-c4 @ +5000, f1-f4 @ +3800)
    for tier_z, off_deg in ((z_floor + 5000.0, 0.0), (z_floor + 3800.0, 45.0)):
        for k in range(4):
            rad = math.radians(off_deg + k * 90.0)
            prims.append(
                _cyl(
                    cx + (r - 20.0) * math.cos(rad),
                    cy + (r - 20.0) * math.sin(rad),
                    tier_z,
                    cx + (r + 170.0) * math.cos(rad),
                    cy + (r + 170.0) * math.sin(rad),
                    tier_z,
                    42.0,
                    role="spray_port",
                    mat="EQUIP_FLANGE",
                )
            )
    # 2 cantilevered inspection platforms (+2500 & +4600, below 121.9m slab soffit) + handrails + caged ladder on +X side
    px_c = cx + r + 420.0
    for pz in (z_floor + 2500.0, z_floor + 4600.0):
        prims.extend(
            [
                _box(px_c, cy, pz, 760.0, 1280.0, 90.0, role="support", mat="EQUIP_FRAME"),
                _box(px_c + 340.0, cy, pz + 1020.0, 45.0, 1240.0, 45.0, role="rail", mat="RAILING_STEEL"),
                _box(px_c + 340.0, cy, pz + 540.0, 45.0, 1240.0, 45.0, role="rail", mat="RAILING_STEEL"),
                _box(px_c, cy - 600.0, pz + 1020.0, 720.0, 45.0, 45.0, role="rail", mat="RAILING_STEEL"),
                _box(px_c, cy + 600.0, pz + 1020.0, 720.0, 45.0, 45.0, role="rail", mat="RAILING_STEEL"),
                _cyl(px_c + 340.0, cy - 580.0, pz, px_c + 340.0, cy - 580.0, pz + 1040.0, 26.0, role="rail", mat="RAILING_STEEL"),
                _cyl(px_c + 340.0, cy + 580.0, pz, px_c + 340.0, cy + 580.0, pz + 1040.0, 26.0, role="rail", mat="RAILING_STEEL"),
            ]
        )
    prims.extend(add_caged_ladder_lod450(px_c + 440.0, cy, z_floor, z_floor + 5600.0, (1.0, 0.0)))
    if with_stack:
        # T10101B Φ800 x 5000mm exhaust stack above top dome
        z_st1 = z_crown + 5000.0
        prims.extend(
            [
                _cyl(cx, cy, z_crown + 150.0, cx, cy, z_st1, 415.0, role="stack", mat="EQUIP_FRP"),
                _cyl(cx, cy, z_crown + 150.0, cx, cy, z_crown + 220.0, 480.0, role="collar", mat="EQUIP_FLANGE"),
                _cyl(cx, cy, z_crown + 2500.0, cx, cy, z_crown + 2560.0, 465.0, role="collar", mat="EQUIP_FRP"),
                _cyl(cx, cy, z_st1 - 80.0, cx, cy, z_st1, 470.0, role="collar", mat="EQUIP_FLANGE"),
                _cyl(cx + 400.0, cy, z_crown + 3300.0, cx + 560.0, cy, z_crown + 3300.0, 40.0, role="instrument", mat="EQUIP_FLANGE"),
            ]
        )
    return prims


def _add_horizontal_emulsifier(
    cx: float,
    cy: float,
    z_floor: float,
    *,
    motor_dir_x: float = -1.0,
) -> list[EquipmentPrimitive]:
    """Horizontal shear emulsifier per 8.12 signed drawing (1100 skid, ~1800 total, 22kW, DN150 a/b & DN100 c)."""
    s = 1.0 if motor_dir_x >= 0 else -1.0
    cz = z_floor + 365.0
    prims: list[EquipmentPrimitive] = [
        _box(cx, cy, z_floor + 70.0, 1180.0, 440.0, 140.0, role="support", mat="EQUIP_FRAME"),
        _box(cx - s * 100.0, cy, z_floor + 210.0, 320.0, 340.0, 150.0, role="bearing", mat="EQUIP_FRAME"),
        _cyl(cx + s * 40.0, cy, cz, cx - s * 120.0, cy, cz, 125.0, role="guard", mat="RAILING_STEEL"),
        # Emulsifying head Φ410x380 + front/rear bolted flange rings
        _cyl(cx - s * 180.0, cy, cz, cx - s * 560.0, cy, cz, 205.0, role="body", mat="EQUIP_SS304"),
        _cyl(cx - s * 540.0, cy, cz, cx - s * 595.0, cy, cz, 235.0, role="collar", mat="EQUIP_FLANGE"),
        # Nozzle a (DN150 axial elbow inlet) + b (DN150 bottom discharge) + c (DN100 top vent/feed)
        _cyl(cx - s * 595.0, cy, cz, cx - s * 780.0, cy, cz, 85.0, role="inlet", mat="EQUIP_SS304"),
        _cyl(cx - s * 750.0, cy, cz - 140.0, cx - s * 750.0, cy, cz + 60.0, 85.0, role="inlet", mat="EQUIP_FLANGE"),
        _cyl(cx - s * 360.0, cy, cz - 245.0, cx - s * 360.0, cy, cz - 140.0, 85.0, role="outlet", mat="EQUIP_FLANGE"),
        _cyl(cx - s * 360.0, cy, cz + 170.0, cx - s * 360.0, cy, cz + 310.0, 58.0, role="vent", mat="EQUIP_FLANGE"),
    ]
    prims.extend(_add_finned_motor(cx + s * 40.0, cy, cz, cx + s * 660.0, cy, cz, 180.0, role="motor"))
    return prims


def _add_quick_release_feeder(
    cx: float,
    cy: float,
    z_center: float,
    *,
    orient_x: bool = False,
) -> list[EquipmentPrimitive]:
    """500 quick-release rotary feeder per 8.12 drawing (2620x640 pull-out base, Φ500x600 rotor, GR89+5.5kW)."""
    if not orient_x:
        # Material flow along -Y / rotor axis along Y
        prims: list[EquipmentPrimitive] = [
            _box(cx, cy - 280.0, z_center - 290.0, 640.0, 2100.0, 90.0, role="support", mat="EQUIP_FRAME"),
            _cyl(cx, cy + 160.0, z_center, cx, cy + 720.0, z_center, 250.0, role="body", mat="EQUIP_SS304"),
            _box(cx, cy + 440.0, z_center + 280.0, 520.0, 520.0, 75.0, role="collar", mat="EQUIP_FLANGE"),
            _box(cx, cy + 440.0, z_center - 250.0, 520.0, 520.0, 75.0, role="collar", mat="EQUIP_FLANGE"),
            _cyl(cx, cy + 100.0, z_center, cx, cy + 160.0, z_center, 290.0, role="collar", mat="EQUIP_FLANGE"),
            _box(cx, cy - 180.0, z_center, 360.0, 420.0, 360.0, role="reducer", mat="EQUIP_FRAME"),
            _cyl(cx, cy - 420.0, z_center, cx, cy - 360.0, z_center, 115.0, role="guard", mat="RAILING_STEEL"),
        ]
        prims.extend(_add_finned_motor(cx, cy - 420.0, z_center, cx, cy - 920.0, z_center, 145.0, role="motor"))
        return prims
    prims = [
        _box(cx - 280.0, cy, z_center - 290.0, 2100.0, 640.0, 90.0, role="support", mat="EQUIP_FRAME"),
        _cyl(cx + 160.0, cy, z_center, cx + 720.0, cy, z_center, 250.0, role="body", mat="EQUIP_SS304"),
        _box(cx + 440.0, cy, z_center + 280.0, 520.0, 520.0, 75.0, role="collar", mat="EQUIP_FLANGE"),
        _box(cx + 440.0, cy, z_center - 250.0, 520.0, 520.0, 75.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(cx + 100.0, cy, z_center, cx + 160.0, cy, z_center, 290.0, role="collar", mat="EQUIP_FLANGE"),
        _box(cx - 180.0, cy, z_center, 420.0, 360.0, 360.0, role="reducer", mat="EQUIP_FRAME"),
        _cyl(cx - 420.0, cy, z_center, cx - 360.0, cy, z_center, 115.0, role="guard", mat="RAILING_STEEL"),
    ]
    prims.extend(_add_finned_motor(cx - 420.0, cy, z_center, cx - 920.0, cy, z_center, 145.0, role="motor"))
    return prims


def _add_loss_in_weight_feeder(
    cx: float,
    cy: float,
    z_floor: float,
    *,
    scale_h: float = 1.0,
) -> list[EquipmentPrimitive]:
    """Loss-in-weight feeder (WT-10113A/B, WT-10116) per 8.19 signed 3-page 3D drawing (1300x1300x3465)."""
    def zh(dz: float) -> float:
        return z_floor + dz * scale_h

    prims: list[EquipmentPrimitive] = [
        # 4-corner 1300x1300 tubular steel frame & load-cell ring beam
        _box(cx - 600.0, cy - 600.0, zh(1025.0), 100.0, 100.0, 2050.0 * scale_h, role="support", mat="EQUIP_FRAME"),
        _box(cx + 600.0, cy - 600.0, zh(1025.0), 100.0, 100.0, 2050.0 * scale_h, role="support", mat="EQUIP_FRAME"),
        _box(cx - 600.0, cy + 600.0, zh(1025.0), 100.0, 100.0, 2050.0 * scale_h, role="support", mat="EQUIP_FRAME"),
        _box(cx + 600.0, cy + 600.0, zh(1025.0), 100.0, 100.0, 2050.0 * scale_h, role="support", mat="EQUIP_FRAME"),
        _box(cx, cy, zh(2030.0), 1300.0, 1300.0, 90.0, role="support", mat="EQUIP_FRAME"),
        _box(cx, cy, zh(1140.0), 1240.0, 1240.0, 80.0, role="support", mat="EQUIP_FRAME"),
        # 3x FL-SBH-M2 load-cell brackets at weigh-hopper level
        _cyl(cx - 460.0, cy - 420.0, zh(1180.0), cx - 460.0, cy - 420.0, zh(1260.0), 60.0, role="load_cell", mat="RAILING_STEEL"),
        _cyl(cx + 460.0, cy, zh(1180.0), cx + 460.0, cy, zh(1260.0), 60.0, role="load_cell", mat="RAILING_STEEL"),
        _cyl(cx - 460.0, cy + 420.0, zh(1180.0), cx - 460.0, cy + 420.0, zh(1260.0), 60.0, role="load_cell", mat="RAILING_STEEL"),
        # Lower suspended Φ1000x1100 weigh hopper + pneumatic vibrator + metering screw Φ146x890 & 1.1kW drive
        _frustum(cx, cy, zh(420.0), cx, cy, zh(1020.0), 150.0, 490.0, role="hopper", mat="EQUIP_SS304"),
        _cyl(cx, cy, zh(1020.0), cx, cy, zh(1640.0), 495.0, role="body", mat="EQUIP_SS304"),
        _cyl(cx + 480.0, cy, zh(1280.0), cx + 640.0, cy, zh(1280.0), 65.0, role="vibrator", mat="EQUIP_HOIST"),
        _cyl(cx - 120.0, cy, zh(340.0), cx + 460.0, cy, zh(340.0), 75.0, role="screw", mat="EQUIP_SS304"),
        _box(cx + 380.0, cy, zh(340.0), 200.0, 180.0, 220.0, role="reducer", mat="EQUIP_FRAME"),
        *_add_finned_motor(cx + 480.0, cy, zh(340.0), cx + 820.0, cy, zh(340.0), 95.0, role="motor"),
        # Intermediate DN250 pneumatic butterfly valve
        _cyl(cx, cy, zh(1640.0), cx, cy, zh(1900.0), 145.0, role="valve", mat="EQUIP_FLANGE"),
        _cyl(cx + 145.0, cy, zh(1770.0), cx + 320.0, cy, zh(1770.0), 55.0, role="actuator", mat="EQUIP_HOIST"),
        # Upper raw surge hopper Φ1000x1440 + DN400x400 top inlet + Φ159 breather pipe
        _frustum(cx, cy, zh(1900.0), cx, cy, zh(2420.0), 145.0, 495.0, role="hopper", mat="EQUIP_SS304"),
        _cyl(cx, cy, zh(2420.0), cx, cy, zh(3260.0), 495.0, role="body", mat="EQUIP_SS304"),
        _box(cx, cy, zh(3360.0), 400.0, 400.0, 200.0, role="inlet", mat="EQUIP_FLANGE"),
        _cyl(cx - 300.0, cy, zh(3240.0), cx - 300.0, cy, zh(3465.0), 80.0, role="vent", mat="EQUIP_SS304"),
        _box(cx - 690.0, cy, zh(1650.0), 160.0, 440.0, 560.0, role="cabinet", mat="EQUIP_CS_VESSEL"),
    ]
    return prims


def _add_pump(
    cx: float,
    cy: float,
    z_floor: float,
    length: float,
    width: float,
    height: float,
    *,
    orient_x: bool = True,
    mat: str = "EQUIP_SS304",
) -> list[EquipmentPrimitive]:
    skid_h = min(95.0, height * 0.22)
    r_pump = max(115.0, min(width, height) * 0.42)
    cz_axis = z_floor + skid_h + r_pump * 1.15
    w_skid = max(width, r_pump * 2.4)
    if orient_x:
        prims: list[EquipmentPrimitive] = [
            # Twin C-channel skid frame & cross members
            _box(cx, cy - w_skid * 0.38, z_floor + 0.5 * skid_h, length, 80.0, skid_h, role="support", mat="EQUIP_FRAME"),
            _box(cx, cy + w_skid * 0.38, z_floor + 0.5 * skid_h, length, 80.0, skid_h, role="support", mat="EQUIP_FRAME"),
            _box(cx - length * 0.42, cy, z_floor + 0.4 * skid_h, 90.0, w_skid * 0.85, skid_h * 0.8, role="support", mat="EQUIP_FRAME"),
            _box(cx + length * 0.36, cy, z_floor + 0.4 * skid_h, 90.0, w_skid * 0.85, skid_h * 0.8, role="support", mat="EQUIP_FRAME"),
            # Bearing pedestal + yellow safety coupling guard + discharge valve & gauge
            _box(cx + length * 0.14, cy, z_floor + skid_h + 0.45 * r_pump, length * 0.18, r_pump * 0.9, r_pump * 0.9, role="support", mat="EQUIP_FRAME"),
            _cyl(cx - length * 0.04, cy, cz_axis, cx + length * 0.14, cy, cz_axis, r_pump * 0.56, role="guard", mat="EQUIP_SAFETY"),
            # Volute casing + flanged suction & vertical discharge
            _cyl(cx + length * 0.18, cy, cz_axis, cx + length * 0.36, cy, cz_axis, r_pump, role="body", mat=mat),
            _cyl(cx + length * 0.36, cy, cz_axis, cx + length * 0.48, cy, cz_axis, r_pump * 0.48, role="suction", mat=mat),
            _cyl(cx + length * 0.45, cy, cz_axis, cx + length * 0.49, cy, cz_axis, r_pump * 0.68, role="collar", mat="EQUIP_FLANGE"),
            _cyl(cx + length * 0.27, cy + r_pump * 0.32, cz_axis + r_pump * 0.45, cx + length * 0.27, cy + r_pump * 0.32, cz_axis + r_pump * 1.45, r_pump * 0.36, role="discharge", mat=mat),
            _cyl(cx + length * 0.27, cy + r_pump * 0.32, cz_axis + r_pump * 1.35, cx + length * 0.27, cy + r_pump * 0.32, cz_axis + r_pump * 1.48, r_pump * 0.56, role="collar", mat="EQUIP_FLANGE"),
            *add_handwheel_valve(cx + length * 0.27, cy + r_pump * 0.32, cz_axis + r_pump * 1.05, (0.0, 0.0, 1.0), r_pump * 0.72, role="valve"),
        ]
        prims.extend(_add_finned_motor(cx - length * 0.04, cy, cz_axis, cx - length * 0.46, cy, cz_axis, r_pump * 0.86, role="motor"))
        return prims

    prims = [
        _box(cx - w_skid * 0.38, cy, z_floor + 0.5 * skid_h, 80.0, length, skid_h, role="support", mat="EQUIP_FRAME"),
        _box(cx + w_skid * 0.38, cy, z_floor + 0.5 * skid_h, 80.0, length, skid_h, role="support", mat="EQUIP_FRAME"),
        _box(cx, cy - length * 0.42, z_floor + 0.4 * skid_h, w_skid * 0.85, 90.0, skid_h * 0.8, role="support", mat="EQUIP_FRAME"),
        _box(cx, cy + length * 0.36, z_floor + 0.4 * skid_h, w_skid * 0.85, 90.0, skid_h * 0.8, role="support", mat="EQUIP_FRAME"),
        _box(cx, cy + length * 0.14, z_floor + skid_h + 0.45 * r_pump, r_pump * 0.9, length * 0.18, r_pump * 0.9, role="support", mat="EQUIP_FRAME"),
        _cyl(cx, cy - length * 0.04, cz_axis, cx, cy + length * 0.14, cz_axis, r_pump * 0.56, role="guard", mat="EQUIP_SAFETY"),
        _cyl(cx, cy + length * 0.18, cz_axis, cx, cy + length * 0.36, cz_axis, r_pump, role="body", mat=mat),
        _cyl(cx, cy + length * 0.36, cz_axis, cx, cy + length * 0.48, cz_axis, r_pump * 0.48, role="suction", mat=mat),
        _cyl(cx, cy + length * 0.45, cz_axis, cx, cy + length * 0.49, cz_axis, r_pump * 0.68, role="collar", mat="EQUIP_FLANGE"),
        _cyl(cx + r_pump * 0.32, cy + length * 0.27, cz_axis + r_pump * 0.45, cx + r_pump * 0.32, cy + length * 0.27, cz_axis + r_pump * 1.45, r_pump * 0.36, role="discharge", mat=mat),
        _cyl(cx + r_pump * 0.32, cy + length * 0.27, cz_axis + r_pump * 1.35, cx + r_pump * 0.32, cy + length * 0.27, cz_axis + r_pump * 1.48, r_pump * 0.56, role="collar", mat="EQUIP_FLANGE"),
        *add_handwheel_valve(cx + r_pump * 0.32, cy + length * 0.27, cz_axis + r_pump * 1.05, (0.0, 0.0, 1.0), r_pump * 0.72, role="valve"),
    ]
    prims.extend(_add_finned_motor(cx, cy - length * 0.04, cz_axis, cx, cy - length * 0.46, cz_axis, r_pump * 0.86, role="motor"))
    return prims


def _add_centrifugal_fan(
    cx: float,
    cy: float,
    z_floor: float,
    sx: float,
    sy: float,
    sz: float,
    *,
    discharge_up: bool = True,
    out_w: float | None = None,
    out_d: float | None = None,
    inlet_r: float | None = None,
) -> list[EquipmentPrimitive]:
    """Centrifugal fan with right-hand 90deg vertical discharge per 8.26 signed drawings."""
    base_h = max(140.0, sz * 0.12)
    scroll_r = max(290.0, min(sx, sy) * 0.42)
    scroll_cz = z_floor + base_h + scroll_r * 1.04
    scroll_w = out_w if out_w is not None else min(sx * 0.34, scroll_r * 0.92)
    scx = cx - sx * 0.22
    r_in = inlet_r if inlet_r is not None else scroll_r * 0.62
    d_out = out_d if out_d is not None else scroll_r * 0.86
    prims: list[EquipmentPrimitive] = [
        _box(cx, cy, z_floor + 0.5 * base_h, sx, sy, base_h, role="support", mat="EQUIP_FRAME"),
        _box(cx + sx * 0.04, cy, z_floor + base_h + 0.48 * scroll_r, sx * 0.22, scroll_r * 0.58, scroll_r * 0.95, role="bearing", mat="EQUIP_FRAME"),
        _cyl(cx + sx * 0.14, cy, scroll_cz - scroll_r * 0.18, cx + sx * 0.22, cy, scroll_cz - scroll_r * 0.18, scroll_r * 0.28, role="guard", mat="EQUIP_SAFETY"),
        _cyl(scx - scroll_w * 0.5, cy, scroll_cz, scx + scroll_w * 0.5, cy, scroll_cz, scroll_r * 0.96, role="scroll", mat="EQUIP_SS304"),
        _frustum(scx - scroll_w * 0.5 - 240.0, cy, scroll_cz, scx - scroll_w * 0.5, cy, scroll_cz, r_in, scroll_r * 0.72, role="inlet", mat="EQUIP_SS304"),
        _cyl(scx - scroll_w * 0.5 - 270.0, cy, scroll_cz, scx - scroll_w * 0.5 - 230.0, cy, scroll_cz, r_in + 45.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(scx + scroll_w * 0.5, cy, scroll_cz, cx + sx * 0.14, cy, scroll_cz, 58.0, role="shaft", mat="EQUIP_FLANGE"),
        _cyl(scx, cy, scroll_cz - scroll_r * 0.98, scx, cy, scroll_cz - scroll_r * 0.84, 24.0, role="drain", mat="EQUIP_COPPER"),
    ]
    if discharge_up:
        # 90deg vertical-upward tangential rectangular discharge duct & bolt flange
        dz_top = scroll_cz + scroll_r * 1.18
        prims.extend(
            [
                _box(scx, cy + scroll_r * 0.68, scroll_cz + scroll_r * 0.56, scroll_w, d_out, scroll_r * 1.12, role="outlet", mat="EQUIP_SS304"),
                _box(scx, cy + scroll_r * 0.68, dz_top, scroll_w + 90.0, d_out + 90.0, 48.0, role="collar", mat="EQUIP_FLANGE"),
            ]
        )
    else:
        prims.extend(
            [
                _box(scx, cy + scroll_r * 0.68, scroll_cz + scroll_r * 0.45, scroll_w * 1.02, scroll_r * 1.05, d_out, role="outlet", mat="EQUIP_SS304"),
                _box(scx, cy + scroll_r * 1.22, scroll_cz + scroll_r * 0.45, scroll_w * 1.16, 48.0, d_out + 90.0, role="collar", mat="EQUIP_FLANGE"),
            ]
        )
    for k in range(10):
        ang = math.radians(k * 32.0 - 20.0)
        rk = scroll_r * (0.76 + 0.36 * (k / 9.0))
        prims.append(
            _box(
                scx,
                cy + rk * math.cos(ang),
                scroll_cz + rk * math.sin(ang),
                scroll_w,
                scroll_r * 0.34,
                scroll_r * 0.40,
                role="scroll",
                mat="EQUIP_SS304",
            )
        )
    # Anti-vibration spring isolator pads + cleanout hatch on scroll flank
    for sx_v in (-0.42, 0.42):
        for sy_v in (-0.42, 0.42):
            prims.append(_cyl(cx + sx_v * sx, cy + sy_v * sy, z_floor, cx + sx_v * sx, cy + sy_v * sy, z_floor + 45.0, 58.0, role="support", mat="EQUIP_RUBBER"))
    prims.extend(_add_finned_motor(cx + sx * 0.08, cy, scroll_cz - scroll_r * 0.18, cx + sx * 0.47, cy, scroll_cz - scroll_r * 0.18, scroll_r * 0.48, role="motor"))
    return prims


def _add_bag_dust_collector(
    cx: float,
    cy: float,
    z_bot: float,
    sx: float,
    sy: float,
    sz: float,
    n_compartments: int,
    long_axis: str = "y",
    *,
    screw_extend_dir: tuple[float, float] = (0.0, 0.0),
    screw_extend_len: float = 0.0,
    stair_mode: str = "end_ladder",
) -> list[EquipmentPrimitive]:
    leg_h = min(1850.0, sz * 0.24)
    hopper_h = min(1750.0, sz * 0.23)
    body_h = sz - leg_h - hopper_h - 520.0
    body_zb = z_bot + leg_h + hopper_h
    body_zt = body_zb + max(1200.0, body_h)
    plenum_zt = z_bot + sz

    prims: list[EquipmentPrimitive] = []
    col_fracs_long = [-0.45 + 0.90 * (k / max(1, min(n_compartments, 4))) for k in range(max(2, min(n_compartments, 4) + 1))]
    if long_axis == "y":
        for ix in (-0.44, 0.44):
            for iy in col_fracs_long:
                prims.append(_box(cx + ix * sx, cy + iy * sy, z_bot + 0.5 * leg_h, 200.0, 200.0, leg_h, role="support", mat="EQUIP_FRAME"))
            prims.append(_box(cx + ix * sx, cy, z_bot + leg_h - 110.0, 160.0, sy * 0.92, 180.0, role="support", mat="EQUIP_FRAME"))
            prims.append(_cyl(cx + ix * sx, cy - 0.44 * sy, z_bot + 120.0, cx + ix * sx, cy - 0.15 * sy, z_bot + leg_h - 150.0, 42.0, role="support", mat="EQUIP_FRAME"))
            prims.append(_cyl(cx + ix * sx, cy + 0.44 * sy, z_bot + 120.0, cx + ix * sx, cy + 0.15 * sy, z_bot + leg_h - 150.0, 42.0, role="support", mat="EQUIP_FRAME"))
        for iy in (-0.45, 0.45):
            prims.append(_box(cx, cy + iy * sy, z_bot + leg_h - 110.0, sx * 0.90, 160.0, 180.0, role="support", mat="EQUIP_FRAME"))
            prims.append(_cyl(cx - 0.42 * sx, cy + iy * sy, z_bot + 120.0, cx + 0.42 * sx, cy + iy * sy, z_bot + leg_h - 150.0, 40.0, role="support", mat="EQUIP_FRAME"))
            prims.append(_cyl(cx + 0.42 * sx, cy + iy * sy, z_bot + 120.0, cx - 0.42 * sx, cy + iy * sy, z_bot + leg_h - 150.0, 40.0, role="support", mat="EQUIP_FRAME"))
    else:
        for iy in (-0.44, 0.44):
            for ix in col_fracs_long:
                prims.append(_box(cx + ix * sx, cy + iy * sy, z_bot + 0.5 * leg_h, 200.0, 200.0, leg_h, role="support", mat="EQUIP_FRAME"))
            prims.append(_box(cx, cy + iy * sy, z_bot + leg_h - 110.0, sx * 0.92, 160.0, 180.0, role="support", mat="EQUIP_FRAME"))

    z_gate = z_bot + leg_h - 40.0
    z_star0 = z_gate - 340.0
    if long_axis == "y":
        comp_w = sy / max(1, n_compartments)
        header_x = cx - sx * 0.34
        for i in range(n_compartments):
            cy_i = cy - 0.5 * sy + (i + 0.5) * comp_w
            prims.extend(
                [
                    # Smooth pyramidal _rect_frustum ash hopper (replacing stepped round frustum)
                    _rect_frustum(cx, cy_i, z_bot + leg_h, 420.0, 420.0, cx, cy_i, body_zb, sx * 0.92, comp_w * 0.90, role="hopper", mat="EQUIP_CS_VESSEL"),
                    _box(cx, cy_i, z_gate, 460.0, 460.0, 80.0, role="valve", mat="EQUIP_VALVE"),
                    _cyl(cx, cy_i, z_star0, cx, cy_i, z_gate - 40.0, 210.0, role="valve", mat="EQUIP_CRUSHER"),
                    _cyl(cx + 210.0, cy_i, 0.5 * (z_star0 + z_gate - 40.0), cx + 520.0, cy_i, 0.5 * (z_star0 + z_gate - 40.0), 115.0, role="motor", mat="EQUIP_MOTOR"),
                    _box(cx, cy_i, 0.5 * (body_zb + body_zt), sx * 0.92, comp_w * 0.90, body_zt - body_zb, role="body", mat="EQUIP_CS_VESSEL"),
                    _box(cx, cy - 0.5 * sy + i * comp_w, 0.5 * (body_zb + plenum_zt), sx * 0.96, 85.0, plenum_zt - body_zb, role="frame", mat="EQUIP_FRAME"),
                    _box(cx, cy_i, 0.5 * (body_zt + plenum_zt), sx * 0.96, comp_w * 0.92, plenum_zt - body_zt, role="head", mat="EQUIP_SS304"),
                    *add_bolted_manhole(cx, cy_i, plenum_zt, (0.0, 0.0, 1.0), radius=240.0, neck_len=140.0, mat="EQUIP_SS304"),
                    _cyl(header_x, cy_i, plenum_zt + 260.0, cx - sx * 0.12, cy_i, plenum_zt + 190.0, 58.0, role="pulse_valve", mat="EQUIP_VALVE"),
                    pipe_sweep([(header_x, cy_i, plenum_zt + 260.0), (cx, cy_i, plenum_zt + 310.0), (cx + sx * 0.36, cy_i, plenum_zt + 220.0)], radius=32.0, bend_radius=75.0, role="pulse_jet", mat="PIPE_AIR"),
                ]
            )
        prims.extend(add_pulse_jet_baghouse_details(cx, cy, plenum_zt + 440.0, sx, sy, n_headers=n_compartments))
        prims.extend(
            [
                _cyl(header_x, cy - sy * 0.44, plenum_zt + 290.0, header_x, cy + sy * 0.44, plenum_zt + 290.0, 165.0, role="header_tank", mat="EQUIP_HOIST"),
                _box(header_x, cy - sy * 0.35, plenum_zt + 120.0, 120.0, 120.0, 240.0, role="support", mat="EQUIP_FRAME"),
                _box(header_x, cy + sy * 0.35, plenum_zt + 120.0, 120.0, 120.0, 240.0, role="support", mat="EQUIP_FRAME"),
            ]
        )
        rx0, rx1, ry0, ry1 = cx - sx * 0.47, cx + sx * 0.47, cy - sy * 0.47, cy + sy * 0.47
        rz0, rz1, rz2 = plenum_zt, plenum_zt + 580.0, plenum_zt + 1080.0
        for px0, py0, px1, py1 in ((rx0, ry0, rx1, ry0), (rx1, ry0, rx1, ry1), (rx1, ry1, rx0, ry1), (rx0, ry1, rx0, ry0)):
            prims.append(_cyl(px0, py0, rz1, px1, py1, rz1, 25.0, role="rail", mat="RAILING_STEEL"))
            prims.append(_cyl(px0, py0, rz2, px1, py1, rz2, 28.0, role="rail", mat="RAILING_STEEL"))
            prims.append(_cyl(px0, py0, rz0, px0, py0, rz2, 26.0, role="rail", mat="RAILING_STEEL"))
        if stair_mode == "side_stair":
            # Inclined steel access stair (走梯) on +X clear side up to top walkway
            sx_st = rx1 + 420.0
            sy0_st = cy - sy * 0.38
            sy1_st = cy + sy * 0.25
            st_ang = -math.degrees(math.atan2(rz0 - z_bot, sy1_st - sy0_st))
            st_len = math.hypot(sy1_st - sy0_st, rz0 - z_bot)
            prims.append(_box(sx_st - 260.0, 0.5 * (sy0_st + sy1_st), 0.5 * (z_bot + rz0), 60.0, 720.0, 160.0, role="rail", mat="EQUIP_FRAME", yaw_deg=90.0, pitch_deg=st_ang))
            prims.append(_box(sx_st + 260.0, 0.5 * (sy0_st + sy1_st), 0.5 * (z_bot + rz0) + 950.0, 40.0, 40.0, 45.0, role="rail", mat="RAILING_STEEL"))
            prims.append(_cyl(sx_st + 260.0, sy0_st, z_bot + 950.0, sx_st + 260.0, sy1_st, rz0 + 950.0, 28.0, role="rail", mat="RAILING_STEEL"))
            prims.append(_cyl(sx_st - 260.0, sy0_st, z_bot + 950.0, sx_st - 260.0, sy1_st, rz0 + 950.0, 28.0, role="rail", mat="RAILING_STEEL"))
            for k in range(1, 9):
                tf = k / 9.0
                prims.append(_box(sx_st, sy0_st + (sy1_st - sy0_st) * tf, z_bot + (rz0 - z_bot) * tf, 560.0, 220.0, 35.0, role="rail", mat="EQUIP_FRAME"))
            _ = st_len
        else:
            lad_y = ry0 - 150.0
            prims.extend(add_caged_ladder_lod450(cx, lad_y, z_bot + 200.0, rz2, (0.0, -1.0)))
    else:
        comp_w = sx / max(1, n_compartments)
        for i in range(n_compartments):
            cx_i = cx - 0.5 * sx + (i + 0.5) * comp_w
            prims.extend(
                [
                    _rect_frustum(cx_i, cy, z_bot + leg_h, 420.0, 420.0, cx_i, cy, body_zb, comp_w * 0.90, sy * 0.92, role="hopper", mat="EQUIP_CS_VESSEL"),
                    _box(cx_i, cy, z_gate, 460.0, 460.0, 80.0, role="valve", mat="EQUIP_FRAME"),
                    _cyl(cx_i, cy, z_star0, cx_i, cy, z_gate - 40.0, 210.0, role="valve", mat="EQUIP_SS304"),
                    _box(cx_i, cy, 0.5 * (body_zb + body_zt), comp_w * 0.90, sy * 0.92, body_zt - body_zb, role="body", mat="EQUIP_CS_VESSEL"),
                    _box(cx_i, cy, 0.5 * (body_zt + plenum_zt), comp_w * 0.92, sy * 0.96, plenum_zt - body_zt, role="head", mat="EQUIP_SS304"),
                ]
            )

    ash_z = z_star0 - 180.0
    prims.append(_box(cx, cy, ash_z, 400.0 if long_axis == "y" else sx * 0.95, sy * 0.95 if long_axis == "y" else 400.0, 300.0, role="conveyor", mat="EQUIP_CONVEYOR"))
    prims.extend(_add_finned_motor(cx, cy - sy * 0.47, ash_z, cx, cy - sy * 0.47 - 520.0, ash_z, 130.0, role="motor"))
    if screw_extend_len > 200.0:
        ux, uy = screw_extend_dir
        x_end = cx + ux * (0.5 * (sy if long_axis == "y" else sx) + screw_extend_len)
        y_end = cy + uy * (0.5 * (sy if long_axis == "y" else sx) + screw_extend_len)
        prims.extend(_conveyor_run(cx, cy, ash_z, x_end, y_end, ash_z, 360.0, 300.0, kind="screw", with_rollers=False))
    return prims


def _add_bucket_elevator(
    cx: float,
    cy: float,
    z_bot: float,
    z_top: float,
    case_w: float,
    case_d: float,
    *,
    motor_side_x: float = 1.0,
    aux_drive: bool = False,
) -> list[EquipmentPrimitive]:
    head_h = 1350.0
    boot_h = 1450.0
    shaft_zb = z_bot + boot_h
    shaft_zt = max(shaft_zb + 200.0, z_top - head_h)
    z_head_axis = z_top - head_h * 0.55
    prims: list[EquipmentPrimitive] = [
        _box(cx, cy, z_bot + 0.5 * boot_h, case_w * 1.12, case_d * 1.12, boot_h, role="hopper", mat="EQUIP_SS304"),
        _box(cx, cy + case_d * 0.57, z_bot + 520.0, case_w * 0.65, 45.0, 540.0, role="frame", mat="EQUIP_FRAME"),
        _box(cx, cy - case_d * 0.57, z_bot + 720.0, case_w * 0.52, 340.0, 460.0, role="hopper", mat="EQUIP_SS304", pitch_deg=25.0),
        _cyl(cx - case_w * 0.57, cy, z_bot + 260.0, cx - case_w * 0.57, cy, z_bot + 1080.0, 32.0, role="tensioner", mat="EQUIP_FLANGE"),
        _cyl(cx + case_w * 0.57, cy, z_bot + 260.0, cx + case_w * 0.57, cy, z_bot + 1080.0, 32.0, role="tensioner", mat="EQUIP_FLANGE"),
        _box(cx - case_w * 0.26, cy, 0.5 * (shaft_zb + shaft_zt), case_w * 0.42, case_d, shaft_zt - shaft_zb, role="body", mat="EQUIP_SS304"),
        _box(cx + case_w * 0.26, cy, 0.5 * (shaft_zb + shaft_zt), case_w * 0.42, case_d, shaft_zt - shaft_zb, role="body", mat="EQUIP_SS304"),
        _box(cx, cy, z_top - 0.5 * head_h, case_w * 1.16, case_d * 1.16, head_h, role="head", mat="EQUIP_SS304"),
        _box(cx, cy, z_top - head_h, case_w * 1.24, case_d * 1.24, 65.0, role="collar", mat="EQUIP_FLANGE"),
        _box(cx - motor_side_x * (case_w * 0.62), cy, z_top - head_h * 0.72, 320.0, case_d * 0.72, 420.0, role="collar", mat="EQUIP_FLANGE"),
        _box(cx - case_w * 0.26, cy + case_d * 0.52, shaft_zb + 950.0, case_w * 0.30, 45.0, 720.0, role="frame", mat="EQUIP_FRAME"),
        _box(cx + motor_side_x * (case_w * 0.58 + 380.0), cy, z_head_axis - 280.0, 820.0, case_d * 0.78, 160.0, role="support", mat="EQUIP_FRAME"),
        *add_helical_gearbox_lod450(cx + motor_side_x * (case_w * 0.58 + 160.0), cy, z_head_axis, 340.0, max(340.0, case_d * 0.52), 460.0),
        _cyl(cx + motor_side_x * (case_w * 0.58 + 320.0), cy, z_head_axis, cx + motor_side_x * (case_w * 0.58 + 420.0), cy, z_head_axis, 145.0, role="guard", mat="EQUIP_SAFETY"),
        # Head explosion-relief vent door + boot bolted cleanout hatch
        _box(cx, cy, z_top + 40.0, case_w * 0.65, case_d * 0.58, 70.0, role="collar", mat="EQUIP_CABINET"),
        *add_bolted_manhole(cx, cy + case_d * 0.56, z_bot + 540.0, (0.0, 1.0, 0.0), radius=190.0, neck_len=65.0, mat="EQUIP_SS304"),
    ]
    shaft_h = shaft_zt - shaft_zb
    n_flanges = max(2, min(10, int(shaft_h // 2500.0)))
    for k in range(1, n_flanges):
        zf = shaft_zb + shaft_h * (k / n_flanges)
        prims.append(_box(cx - case_w * 0.26, cy, zf, case_w * 0.48, case_d + 60.0, 55.0, role="collar", mat="EQUIP_FLANGE"))
        prims.append(_box(cx + case_w * 0.26, cy, zf, case_w * 0.48, case_d + 60.0, 55.0, role="collar", mat="EQUIP_FLANGE"))
    prims.extend(
        _add_finned_motor(
            cx + motor_side_x * (case_w * 0.58 + 420.0),
            cy,
            z_head_axis,
            cx + motor_side_x * (case_w * 0.58 + 980.0),
            cy,
            z_head_axis,
            215.0,
            role="motor",
        )
    )
    if aux_drive:
        # 2.2kW auxiliary inching/maintenance motor beside main reducer on head drive deck
        prims.extend(
            _add_finned_motor(
                cx + motor_side_x * (case_w * 0.58 + 160.0),
                cy + case_d * 0.48,
                z_head_axis,
                cx + motor_side_x * (case_w * 0.58 + 160.0),
                cy + case_d * 0.48 + 420.0,
                z_head_axis,
                115.0,
                role="motor",
            )
        )
    return prims


def _add_rotary_drum(
    cx: float,
    y_start: float,
    z_start: float,
    y_end: float,
    z_end: float,
    radius: float,
    *,
    mat: str = "EQUIP_SS304",
    drive_side: float = 1.0,
    z_floor: float | None = None,
    tire_fracs: tuple[float, float] = (0.24, 0.76),
    gear_frac: float = 0.52,
    tire_r: float | None = None,
    tire_w: float = 240.0,
    gear_r: float | None = None,
    gear_w: float = 280.0,
    roller_r: float | None = None,
    roller_w: float = 280.0,
    end_collar_len: float = 0.0,
) -> list[EquipmentPrimitive]:
    """Rotary cooler (M10116) / coater (M10120) calibrated per 8.25 signed drawings."""
    dy, dz = y_end - y_start, z_end - z_start
    total_len = math.hypot(dy, dz)
    uy, uz = dy / total_len, dz / total_len
    hood_len = 1350.0
    drum_a_y, drum_a_z = y_start + uy * hood_len, z_start + uz * hood_len
    drum_b_y, drum_b_z = y_end - uy * hood_len, z_end - uz * hood_len
    z_floor_val = z_floor if z_floor is not None else (min(z_start, z_end) - radius - 950.0)

    h_in_c = (cx, y_start + uy * (hood_len * 0.5), z_start + uz * (hood_len * 0.5))
    h_out_c = (cx, y_end - uy * (hood_len * 0.5), z_end - uz * (hood_len * 0.5))
    prims: list[EquipmentPrimitive] = [
        _cyl(cx, drum_a_y, drum_a_z, cx, drum_b_y, drum_b_z, radius, role="body", mat=mat),
        *(
            _cyl(
                cx,
                drum_a_y + (drum_b_y - drum_a_y) * sf - uy * 55.0,
                drum_a_z + (drum_b_z - drum_a_z) * sf - uz * 55.0,
                cx,
                drum_a_y + (drum_b_y - drum_a_y) * sf + uy * 55.0,
                drum_a_z + (drum_b_z - drum_a_z) * sf + uz * 55.0,
                radius + 45.0,
                role="ring",
                mat="EQUIP_FRAME",
            )
            for sf in (0.14, 0.42, 0.88)
        ),
        _box(*h_in_c, radius * 2.12, hood_len * 0.96, radius * 2.18, role="head", mat="EQUIP_CS_VESSEL"),
        _box(*h_out_c, radius * 2.12, hood_len * 0.96, radius * 2.18, role="head", mat="EQUIP_CS_VESSEL"),
        _cyl(cx, drum_a_y - uy * 40.0, drum_a_z - uz * 40.0, cx, drum_a_y + uy * 120.0, drum_a_z + uz * 120.0, radius + 95.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(cx, drum_b_y - uy * 120.0, drum_b_z - uz * 120.0, cx, drum_b_y + uy * 40.0, drum_b_z + uz * 40.0, radius + 95.0, role="collar", mat="EQUIP_FLANGE"),
        _box(cx + radius * 1.07, h_in_c[1], h_in_c[2], 60.0, 520.0, 620.0, role="head", mat="EQUIP_FRAME"),
        _box(cx + radius * 1.07, h_out_c[1], h_out_c[2], 60.0, 520.0, 620.0, role="head", mat="EQUIP_FRAME"),
        _cyl(h_in_c[0], h_in_c[1], h_in_c[2] + radius * 1.08, h_in_c[0], h_in_c[1], h_in_c[2] + radius * 1.24, 340.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(h_out_c[0], h_out_c[1], h_out_c[2] + radius * 1.08, h_out_c[0], h_out_c[1], h_out_c[2] + radius * 1.24, 340.0, role="collar", mat="EQUIP_FLANGE"),
    ]
    if end_collar_len > 100.0:
        # M10120 1500mm stepped Φ1400 front/rear injection collars (2.2x10.5+1.5m)
        prims.append(_cyl(cx, drum_a_y - uy * end_collar_len * 0.5, drum_a_z - uz * end_collar_len * 0.5, cx, drum_a_y, drum_a_z, 700.0, role="collar", mat=mat))
        prims.append(_cyl(cx, drum_b_y, drum_b_z, cx, drum_b_y + uy * end_collar_len * 0.5, drum_b_z + uz * end_collar_len * 0.5, 700.0, role="collar", mat=mat))

    r_tire = tire_r if tire_r is not None else (radius + 145.0)
    r_rol = roller_r if roller_r is not None else min(350.0, radius * 0.28)
    d_cen = r_tire + r_rol - 12.0
    dx_rol = d_cen * math.sin(math.radians(31.0))
    dz_rol = d_cen * math.cos(math.radians(31.0))
    hw_t = 0.5 * tire_w
    hw_r = 0.5 * roller_w
    for idx_t, frac in enumerate(tire_fracs):
        ry = drum_a_y + (drum_b_y - drum_a_y) * frac
        rz = drum_a_z + (drum_b_z - drum_a_z) * frac
        prims.append(_cyl(cx, ry - uy * hw_t, rz - uz * hw_t, cx, ry + uy * hw_t, rz + uz * hw_t, r_tire, role="ring", mat="EQUIP_FLANGE"))
        for sgn in (-1.0, 1.0):
            rx = cx + sgn * dx_rol
            rz_c = rz - dz_rol
            prims.extend(
                [
                    _cyl(rx, ry - hw_r, rz_c, rx, ry + hw_r, rz_c, r_rol, role="trunnion", mat="EQUIP_FLANGE"),
                    _box(rx, ry - hw_r - 90.0, rz_c - 30.0, 260.0, 150.0, 280.0, role="support", mat="EQUIP_FRAME"),
                    _box(rx, ry + hw_r + 90.0, rz_c - 30.0, 260.0, 150.0, 280.0, role="support", mat="EQUIP_FRAME"),
                ]
            )
        bed_zt = rz - dz_rol - 165.0
        bed_h = 220.0
        prims.append(_box(cx, ry, bed_zt - 0.5 * bed_h, radius * 2.05, 860.0, bed_h, role="support", mat="EQUIP_FRAME"))
        pier_zt = bed_zt - bed_h
        pier_h = max(120.0, pier_zt - z_floor_val)
        if pier_zt > z_floor_val + 80.0:
            prims.append(_box(cx - dx_rol, ry, z_floor_val + 0.5 * pier_h, 640.0, 780.0, pier_h, role="support", mat="EQUIP_FRAME"))
            prims.append(_box(cx + dx_rol, ry, z_floor_val + 0.5 * pier_h, 640.0, 780.0, pier_h, role="support", mat="EQUIP_FRAME"))
        if idx_t == 1:
            prims.extend(
                [
                    _cyl(cx + dx_rol * 0.95, ry - hw_r - 90.0, rz - dz_rol * 0.72, cx + dx_rol * 0.95, ry - hw_r - 20.0, rz - dz_rol * 0.72, 160.0, role="thrust_roller", mat="EQUIP_CRUSHER"),
                    _cyl(cx - dx_rol * 0.95, ry + hw_r + 20.0, rz - dz_rol * 0.72, cx - dx_rol * 0.95, ry + hw_r + 90.0, rz - dz_rol * 0.72, 160.0, role="thrust_roller", mat="EQUIP_CRUSHER"),
                ]
            )

    gy = drum_a_y + (drum_b_y - drum_a_y) * gear_frac
    gz = drum_a_z + (drum_b_z - drum_a_z) * gear_frac
    r_gear = gear_r if gear_r is not None else (radius + 220.0)
    hw_g = 0.5 * gear_w
    prims.append(_cyl(cx, gy - uy * hw_g, gz - uz * hw_g, cx, gy + uy * hw_g, gz + uz * hw_g, r_gear, role="gear", mat="EQUIP_FLANGE"))
    pin_x = cx + drive_side * (r_gear + 140.0)
    pin_z = max(z_floor_val + 580.0, gz - radius * 0.42)
    red_x = cx + drive_side * (r_gear + 280.0)
    mot_z = pin_z + 20.0
    prims.extend(
        [
            _cyl(pin_x, gy - hw_g - 15.0, pin_z, pin_x, gy + hw_g + 15.0, pin_z, 235.0, role="gear", mat="EQUIP_BOLT"),
            *add_helical_gearbox_lod450(red_x, gy - 540.0, pin_z, 540.0, 680.0, 580.0),
            _cyl(red_x, gy - 960.0, pin_z, red_x, gy - 850.0, pin_z, 130.0, role="guard", mat="EQUIP_SAFETY"),
            _box(red_x, gy - 820.0, z_floor_val + 0.5 * (pin_z - 280.0 - z_floor_val), 620.0, 1750.0, max(160.0, pin_z - 280.0 - z_floor_val), role="support", mat="EQUIP_FRAME"),
            *add_bolted_manhole(cx + radius * 1.06, h_in_c[1], h_in_c[2], (1.0, 0.0, 0.0), radius=240.0, neck_len=95.0, mat="EQUIP_CS_VESSEL"),
            *add_bolted_manhole(cx + radius * 1.06, h_out_c[1], h_out_c[2], (1.0, 0.0, 0.0), radius=240.0, neck_len=95.0, mat="EQUIP_CS_VESSEL"),
        ]
    )
    prims.extend(_add_finned_motor(red_x, gy - 960.0, mot_z, red_x, gy - 1680.0, mot_z, 225.0, role="motor"))
    return prims


def _add_enclosed_drum_screen(
    cx: float,
    y_center: float,
    z_floor: float,
    hood_len: float,
    *,
    width: float = 3000.0,
    total_h: float = 2938.0,
    slope_deg: float = 3.5,
    mirror_x: float = 1.0,
) -> list[EquipmentPrimitive]:
    """Enclosed trommel screen (M10117 2.4x7m / M10118A,B 2.4x9m) per 8.12 signed drawings."""
    drum_len = hood_len - 700.0
    half_d = 0.5 * drum_len
    z_axis_mid = z_floor + total_h - 1320.0
    dz_half = half_d * math.sin(math.radians(slope_deg))
    prims: list[EquipmentPrimitive] = [
        # Enclosed upper rectangular dust hood (3000 wide x 7450/9450 long) + bolted inspection hatches & stiffeners
        _box(cx, y_center, z_floor + total_h - 680.0, width, hood_len, 1360.0, role="body", mat="EQUIP_CS_VESSEL"),
        # Smooth full-length _rect_frustum under-screen collecting hopper (3000 -> 1460 trough)
        _rect_frustum(cx, y_center, z_floor + 420.0, 1460.0, hood_len - 700.0, cx, y_center, z_floor + total_h - 1360.0, width, hood_len - 180.0, role="hopper", mat="EQUIP_SS304"),
        # Internal Φ2400 tilted drum screen barrel (protruding visibly at front/rear end rings)
        _cyl(cx, y_center - half_d, z_axis_mid + dz_half, cx, y_center + half_d, z_axis_mid - dz_half, 1180.0, role="drum", mat="EQUIP_SS304"),
        # Discharge-end 400mm oversize box chute
        _box(cx, y_center + 0.5 * hood_len - 220.0, z_floor + 360.0, 1280.0, 420.0, 520.0, role="chute", mat="EQUIP_SS304"),
        # Steel leg frame down to z_floor
        *(_box(cx + sx_f, y_center + sy_f, z_floor + 520.0, 160.0, 160.0, 1040.0, role="support", mat="EQUIP_FRAME") for sx_f in (-1380.0, 1380.0) for sy_f in (-0.42 * hood_len, 0.0, 0.42 * hood_len)),
        # Top longitudinal & transverse hood stiffener ribs
        *(_box(cx, y_center - 0.36 * hood_len + k * 0.24 * hood_len, z_floor + total_h + 22.0, width + 40.0, 80.0, 45.0, role="collar", mat="EQUIP_FRAME") for k in range(4)),
    ]
    # End-mounted offset ZSY224/280 reducer + coupling guard + finned drive motor (symmetric mirror_x for M10118A/B)
    z_drv = z_axis_mid - dz_half
    y_drv = y_center + 0.5 * hood_len
    rx = cx + mirror_x * 620.0
    prims.extend(
        [
            _box(rx, y_drv + 280.0, z_floor + 0.5 * (z_drv - z_floor), 920.0, 960.0, max(200.0, z_drv - z_floor - 180.0), role="support", mat="EQUIP_FRAME"),
            _cyl(cx, y_drv - 120.0, z_drv, cx, y_drv + 180.0, z_drv, 260.0, role="gear", mat="EQUIP_BOLT"),
            *add_helical_gearbox_lod450(rx, y_drv + 240.0, z_drv, 460.0, 520.0, 460.0),
            _cyl(rx, y_drv + 500.0, z_drv, rx, y_drv + 590.0, z_drv, 130.0, role="guard", mat="EQUIP_SAFETY"),
            *_add_finned_motor(rx, y_drv + 590.0, z_drv, rx, y_drv + 1140.0, z_drv, 195.0, role="motor"),
            *add_bolted_manhole(cx + 0.5 * width, y_center - 0.18 * hood_len, z_floor + total_h - 680.0, (1.0, 0.0, 0.0), radius=240.0, neck_len=85.0, mat="EQUIP_CS_VESSEL"),
            *add_bolted_manhole(cx + 0.5 * width, y_center + 0.18 * hood_len, z_floor + total_h - 680.0, (1.0, 0.0, 0.0), radius=240.0, neck_len=85.0, mat="EQUIP_CS_VESSEL"),
        ]
    )
    return prims


def _add_gyratory_screen(
    cx: float,
    cy: float,
    z_floor: float,
) -> list[EquipmentPrimitive]:
    """WFBS-H-2050 planar gyratory screen (6960x3355x2011) per 8.12 signed drawing."""
    # Length along Y (6640 frame / 6960 overall, width 3105/3325 along X, height 1995/2011 above floor)
    half_f = 3320.0
    prims: list[EquipmentPrimitive] = [
        # Front & rear overhead steel portal suspension frames + longitudinal tie beams
        _box(cx - 1550.0, cy - half_f, z_floor + 1000.0, 180.0, 180.0, 1995.0, role="support", mat="EQUIP_FRAME"),
        _box(cx + 1550.0, cy - half_f, z_floor + 1000.0, 180.0, 180.0, 1995.0, role="support", mat="EQUIP_FRAME"),
        _box(cx - 1550.0, cy + half_f, z_floor + 1000.0, 180.0, 180.0, 1995.0, role="support", mat="EQUIP_FRAME"),
        _box(cx + 1550.0, cy + half_f, z_floor + 1000.0, 180.0, 180.0, 1995.0, role="support", mat="EQUIP_FRAME"),
        _box(cx, cy - half_f, z_floor + 1900.0, 3325.0, 200.0, 200.0, role="support", mat="EQUIP_FRAME"),
        _box(cx, cy + half_f, z_floor + 1900.0, 3325.0, 200.0, 200.0, role="support", mat="EQUIP_FRAME"),
        _box(cx - 1550.0, cy, z_floor + 1900.0, 160.0, 6640.0, 160.0, role="support", mat="EQUIP_FRAME"),
        _box(cx + 1550.0, cy, z_floor + 1900.0, 160.0, 6640.0, 160.0, role="support", mat="EQUIP_FRAME"),
        # 5deg inclined 2000x5000 sealed planar screen box + inspection ports + wire-rope suspension hangers
        _box(cx, cy, z_floor + 980.0, 2100.0, 5200.0, 540.0, role="body", mat="EQUIP_SS304", yaw_deg=0.0),
        _box(cx, cy, z_floor + 1280.0, 2040.0, 5050.0, 160.0, role="hood", mat="EQUIP_CS_VESSEL"),
        *(_cyl(cx + sx_c, cy + sy_c, z_floor + 1200.0, cx + sx_c, cy + sy_c, z_floor + 1850.0, 32.0, role="cable", mat="RAILING_STEEL") for sx_c in (-1220.0, 1220.0) for sy_c in (-2800.0, 2800.0)),
        # Top Φ320 feed collar + flexible rubber sleeves + rear Φ320/Φ300 dual outlets + vibration monitor
        _cyl(cx, cy - 1750.0, z_floor + 1320.0, cx, cy - 1750.0, z_floor + 1500.0, 175.0, role="inlet", mat="EQUIP_RUBBER"),
        _cyl(cx, cy - 1750.0, z_floor + 1500.0, cx, cy - 1750.0, z_floor + 1620.0, 195.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(cx - 420.0, cy + 2580.0, z_floor + 640.0, cx - 420.0, cy + 2580.0, z_floor + 900.0, 165.0, role="outlet", mat="EQUIP_RUBBER"),
        _cyl(cx + 420.0, cy + 2580.0, z_floor + 640.0, cx + 420.0, cy + 2580.0, z_floor + 900.0, 155.0, role="outlet", mat="EQUIP_RUBBER"),
        _box(cx + 680.0, cy - 2850.0, z_floor + 960.0, 180.0, 320.0, 380.0, role="cabinet", mat="EQUIP_CABINET"),
        # Front gyratory eccentric housing + vertical 15kW 160L-6 motor
        _box(cx, cy - 2850.0, z_floor + 960.0, 920.0, 740.0, 480.0, role="reducer", mat="EQUIP_FRAME"),
        *_add_finned_motor(cx + 480.0, cy - 2850.0, z_floor + 1060.0, cx + 480.0, cy - 2850.0, z_floor + 1780.0, 185.0, role="motor"),
    ]
    return prims


def build_yuntianhua_process_equipment(project_id: str = "yuntianhua_master") -> list[EquipmentElement]:
    """Build all 116 schedule entries (~138 physical process equipment units) + roof water tank."""
    contacts = _load_nwd_contacts()
    eqs: list[EquipmentElement] = []

    def add(
        code: str,
        name: str,
        eq_type: str,
        zone: str,
        spec: str,
        mat: str,
        anchor: tuple[float, float, float],
        prims: list[EquipmentPrimitive],
        nozzles: list[EquipmentNozzle] | None = None,
        sheet: str = "HY202609G-GY10104",
    ) -> None:
        eqs.append(_make_eq(project_id, code, name, eq_type, zone, spec, mat, anchor, prims, nozzles, sheet=sheet))

    # =========================================================================
    # ZONE 1: FEEDING PIT & BATCHING (地坑配料区)
    # =========================================================================
    # 12x Feed Hoppers V10101..V10112 centered in DK_ROOF_WEST 2200x2200 holes
    # W10101..W10112 seated cleanly ON TOP of DK_PLAT_W10101..12 (z = -4300..-3800)
    v_w_specs = [
        ("V10101", "W10101", "1#投料仓", "1#计量秤 双带", 18450.0, 40050.0, -4300.0, 2900.0, 4400.0, -1, 1, "NWD_EQ_10", "NWD_EQ_04"),
        ("V10102", "W10102", "2#投料仓", "2#计量秤 双带", 13950.0, 40050.0, -4300.0, 2900.0, 4400.0, -1, 1, "NWD_EQ_08", "NWD_EQ_02"),
        ("V10103", "W10103", "3#投料仓", "3#计量秤 双带", 13950.0, 31860.0, -4300.0, 2900.0, 3800.0, 1, -1, "NWD_EQ_07", "NWD_EQ_01"),
        ("V10104", "W10104", "4#投料仓", "4#计量秤 双带", 18450.0, 31860.0, -4300.0, 2900.0, 2900.0, 1, -1, "NWD_EQ_09", "NWD_EQ_03"),
        ("V10105", "W10105", "5#投料仓", "5#计量秤 双带", 22950.0, 31860.0, -4300.0, 2900.0, 2900.0, 1, -1, "NWD_EQ_11", "NWD_EQ_05"),
        ("V10106", "W10106", "6#投料仓", "6#计量秤 双带", 27450.0, 31860.0, -4200.0, 2800.0, 2900.0, 1, 1, "NWD_EQ_15", "NWD_EQ_13"),
        ("V10107", "W10107", "7#投料仓", "7#计量秤 双带", 31950.0, 31860.0, -4100.0, 2700.0, 2900.0, 1, -1, "NWD_EQ_17", "NWD_EQ_19"),
        ("V10108", "W10108", "8#投料仓", "8#计量秤 双带", 36450.0, 31860.0, -4000.0, 2600.0, 2900.0, 1, -1, "NWD_EQ_23", "NWD_EQ_21"),
        ("V10109", "W10109", "9#投料仓", "9#计量秤 双带", 22950.0, 40050.0, -4300.0, 2900.0, 2900.0, -1, 1, "NWD_EQ_12", "NWD_EQ_06"),
        ("V10110", "W10110", "10#投料仓", "10#计量秤 双带", 27450.0, 40050.0, -4200.0, 2800.0, 2900.0, -1, -1, "NWD_EQ_16", "NWD_EQ_14"),
        ("V10111", "W10111", "11#投料仓", "11#计量秤 双带", 31950.0, 40050.0, -4000.0, 2600.0, 2900.0, -1, 1, "NWD_EQ_18", "NWD_EQ_20"),
        ("V10112", "W10112", "12#投料仓", "12#计量秤 双带", 36450.0, 40050.0, -3800.0, 2400.0, 2900.0, -1, 1, "NWD_EQ_24", "NWD_EQ_22"),
    ]
    for vcode, wcode, vname, wname, vx, vy, plat_z, v_h, belt_len, y_dir, motor_s, nwd_v, nwd_w in v_w_specs:
        # V10101..V10112 Non-Standard Silo per 3rd-edition DWG construction drawings:
        # - 2150x2150 square straight body (1300/1200/1100/1000/800) + 1600mm smooth _rect_frustum cone
        # - L100x100x10 top perimeter rim (2366x2366) + recessed Φ20 crossed bar grating (篦子板)
        # - Group A (V1,2,4,5,6,8,9,12): 400x500 / flange 505x500; Group B (V3,7,10,11): 350x450 / flange 455x450
        is_grp_b = vcode in ("V10103", "V10107", "V10110", "V10111")
        out_dx, out_dy = (350.0, 450.0) if is_grp_b else (400.0, 500.0)
        flg_dx, flg_dy = (455.0, 450.0) if is_grp_b else (505.0, 500.0)
        z_cone_top = -(v_h - 1600.0)
        v_prims = [
            # Top perimeter L100x100x10 angle rim (2366x2366 formed by 4 bars @ Z=0..+60)
            _box(vx, vy - 1133.0, 30.0, 2366.0, 100.0, 60.0, role="collar", mat="EQUIP_FRAME"),
            _box(vx, vy + 1133.0, 30.0, 2366.0, 100.0, 60.0, role="collar", mat="EQUIP_FRAME"),
            _box(vx - 1133.0, vy, 30.0, 100.0, 2166.0, 60.0, role="collar", mat="EQUIP_FRAME"),
            _box(vx + 1133.0, vy, 30.0, 100.0, 2166.0, 60.0, role="collar", mat="EQUIP_FRAME"),
            # Internal crossed Φ20 bar dump grating (篦子板, 100x100 open grid bars at ±0.000m, ZERO above-ground hood)
            *(_box(vx, vy - 1000.0 + k * 200.0, -4.0, 2130.0, 20.0, 26.0, role="grate", mat="STEEL_GRATING") for k in range(11)),
            *(_box(vx - 1000.0 + k * 200.0, vy, -4.0, 20.0, 2130.0, 26.0, role="grate", mat="STEEL_GRATING") for k in range(11)),
            # Straight square body (2150x2150) + knuckle stiffening flange + smooth _rect_frustum cone (1600mm tall)
            _box(vx, vy, 0.5 * z_cone_top, 2150.0, 2150.0, abs(z_cone_top), role="body", mat="EQUIP_SS304"),
            _box(vx, vy, z_cone_top, 2230.0, 2230.0, 55.0, role="collar", mat="EQUIP_FLANGE"),
            _rect_frustum(vx, vy, -v_h, out_dx, out_dy, vx, vy, z_cone_top, 2150.0, 2150.0, role="hopper", mat="EQUIP_SS304"),
            # Side cone lug / vibrator pad (件2) + pneumatic vibrator air hose + side bolted cleanout + bottom discharge flange & chute
            _box(vx + 820.0, vy, -v_h + 620.0, 200.0, 160.0, 120.0, role="vibrator", mat="EQUIP_HOIST", pitch_deg=35.0),
            pipe_sweep([(vx + 900.0, vy, -v_h + 620.0), (vx + 1060.0, vy, -v_h + 620.0), (vx + 1060.0, vy, -v_h + 1050.0)], radius=18.0, bend_radius=45.0, role="instrument", mat="PIPE_AIR"),
            *add_bolted_manhole(vx - 1075.0, vy, -650.0, (-1.0, 0.0, 0.0), radius=190.0, neck_len=95.0, mat="EQUIP_SS304"),
            _box(vx, vy, -v_h - 25.0, flg_dx, flg_dy, 45.0, role="valve", mat="EQUIP_FLANGE"),
            _box(vx, vy, -v_h - 145.0, out_dx + 60.0, out_dy + 60.0, 195.0, role="chute", mat="EQUIP_SS304"),
        ]
        v_nozs = _auto_nozzles_from_nwd(contacts.get(nwd_v, []), (vx, vy), -v_h, 1100.0)
        add(vcode, vname, "hopper", "pit", f"2150x2150x{int(v_h)} 9m3 S30408+Q235B", "EQUIP_SS304", (vx, vy, 0.0), v_prims, v_nozs, sheet="HY202609G-V10101~12")

        # W10101..W10112 Double-Belt Weigh Feeder (full length reaching TG-10101..12 dust chute + rubber belt & idlers)
        w_len = belt_len + 450.0
        w_cy = vy + y_dir * (0.5 * (belt_len - 450.0))
        w_prims: list[EquipmentPrimitive] = [
            _box(vx - 600.0, vy - 660.0, plat_z + 200.0, 100.0, 100.0, 400.0, role="support", mat="EQUIP_FRAME"),
            _box(vx + 600.0, vy - 660.0, plat_z + 200.0, 100.0, 100.0, 400.0, role="support", mat="EQUIP_FRAME"),
            _box(vx - 600.0, vy + 660.0, plat_z + 200.0, 100.0, 100.0, 400.0, role="support", mat="EQUIP_FRAME"),
            _box(vx + 600.0, vy + 660.0, plat_z + 200.0, 100.0, 100.0, 400.0, role="support", mat="EQUIP_FRAME"),
            _box(vx, w_cy, plat_z + 360.0, 1340.0, max(1520.0, w_len * 0.65), 90.0, role="support", mat="EQUIP_FRAME"),
            _box(vx, w_cy, plat_z + 560.0, 880.0, w_len, 220.0, role="conveyor", mat="EQUIP_CONVEYOR"),
            _box(vx, w_cy, plat_z + 730.0, 740.0, w_len * 0.94, 42.0, role="belt", mat="EQUIP_RUBBER"),
            _box(vx, w_cy, plat_z + 800.0, 860.0, w_len * 0.92, 110.0, role="conveyor", mat="EQUIP_SS304"),
            _cyl(vx - 490.0, w_cy - 0.45 * w_len, plat_z + 560.0, vx + 490.0, w_cy - 0.45 * w_len, plat_z + 560.0, 125.0, role="roller", mat="EQUIP_FRAME"),
            _cyl(vx - 490.0, w_cy + 0.45 * w_len, plat_z + 560.0, vx + 490.0, w_cy + 0.45 * w_len, plat_z + 560.0, 135.0, role="roller", mat="EQUIP_FRAME"),
            _rect_frustum(vx, vy + y_dir * 80.0, plat_z + 850.0, 680.0, 860.0, vx, vy + y_dir * 80.0, plat_z + 960.0, 460.0, 560.0, role="hopper", mat="EQUIP_SS304"),
            _box(vx - motor_s * 540.0, w_cy, plat_z + 740.0, 180.0, 480.0, 460.0, role="cabinet", mat="EQUIP_CABINET"),
            *add_helical_gearbox_lod450(vx + motor_s * 480.0, w_cy + y_dir * 450.0, plat_z + 580.0, 220.0, 260.0, 260.0),
            _cyl(vx + motor_s * 560.0, w_cy + y_dir * 450.0, plat_z + 580.0, vx + motor_s * 640.0, w_cy + y_dir * 450.0, plat_z + 580.0, 115.0, role="guard", mat="EQUIP_SAFETY"),
        ]
        w_prims.extend(_add_finned_motor(vx + motor_s * 640.0, w_cy + y_dir * 450.0, plat_z + 580.0, vx + motor_s * 1040.0, w_cy + y_dir * 450.0, plat_z + 580.0, 145.0, role="motor"))
        w_nozs = _auto_nozzles_from_nwd(contacts.get(nwd_w, []), (vx, w_cy), plat_z, plat_z + 1400.0)
        add(wcode, wname, "weigh_feeder", "pit", f"双带给料 L={int(belt_len)}mm S304", "EQUIP_CONVEYOR", (vx, w_cy, plat_z), w_prims, w_nozs, sheet="HY202609G-GY10106-1")

    # 4x Toothed-Roll Crushers M10101..M10104 (SGY-6080 per 8.12 drawing: 2540x876 skid, ZSY180 + YE5-18.5kW, 1200 flared hopper)
    crusher_wing_specs = [
        ("M10101", "1#齿辊破碎机", 18450.0, 45500.0, -2200.0, "SGY-6080 18.5kW ZSY180 尿素 30t/h"),
        ("M10102", "2#齿辊破碎机", 18450.0, 26550.0, -2200.0, "SGY-6080 18.5kW ZSY180 钾肥 30t/h"),
        ("M10103", "3#齿辊破碎机", 22990.0, 26550.0, -2200.0, "SGY-6080 18.5kW ZSY180 钾肥 30t/h"),
        ("M10104", "4#齿辊破碎机", 22990.0, 45500.0, -2200.0, "SGY-6080 18.5kW ZSY180 磷铵 30t/h"),
    ]
    for ccode, cname, cx, cy, z_pl, cspec in crusher_wing_specs:
        c_prims: list[EquipmentPrimitive] = [
            _box(cx - 260.0, cy, z_pl + 80.0, 2480.0, 876.0, 160.0, role="support", mat="EQUIP_FRAME"),
            _box(cx + 420.0, cy, z_pl + 410.0, 840.0, 750.0, 500.0, role="body", mat="EQUIP_CRUSHER"),
            _rect_frustum(cx + 420.0, cy, z_pl + 660.0, 840.0, 750.0, cx + 420.0, cy, z_pl + 1140.0, 1200.0, 1200.0, role="hopper", mat="EQUIP_SS304"),
            _box(cx + 420.0, cy, z_pl + 1140.0, 1260.0, 1260.0, 55.0, role="collar", mat="EQUIP_FLANGE"),
            _cyl(cx - 60.0, cy - 180.0, z_pl + 420.0, cx + 880.0, cy - 180.0, z_pl + 420.0, 130.0, role="roll", mat="EQUIP_FLANGE"),
            _cyl(cx - 60.0, cy + 180.0, z_pl + 420.0, cx + 880.0, cy + 180.0, z_pl + 420.0, 130.0, role="roll", mat="EQUIP_FLANGE"),
            *add_helical_gearbox_lod450(cx - 190.0, cy + 180.0, z_pl + 380.0, 395.0, 360.0, 420.0),
            _cyl(cx - 480.0, cy + 180.0, z_pl + 380.0, cx - 380.0, cy + 180.0, z_pl + 380.0, 115.0, role="guard", mat="EQUIP_SAFETY"),
            *add_bolted_manhole(cx + 420.0, cy - 375.0, z_pl + 410.0, (0.0, -1.0, 0.0), radius=165.0, neck_len=65.0, mat="EQUIP_CRUSHER"),
            *_add_finned_motor(cx - 480.0, cy + 180.0, z_pl + 380.0, cx - 1140.0, cy + 180.0, z_pl + 380.0, 185.0, role="motor"),
        ]
        add(ccode, cname, "crusher", "pit", cspec, "EQUIP_CRUSHER", (cx, cy, z_pl), c_prims, sheet="HY202609G-GY10106-3")

    # 4x Vertical Chain Crushers M10109..M10112 (LP1000 per 8.12 drawing: Φ1000x900 + bottom Φ400 frustum + side 45kW V-belt top guard)
    fine_crusher_specs = [
        ("M10109", "1#原料破碎机", 20150.0, 39200.0, -2800.0, "LP1000 内衬3mm304 45kW 尿素"),
        ("M10110", "2#原料破碎机", 20150.0, 33200.0, -2800.0, "LP1000 内衬3mm304 45kW 钾肥"),
        ("M10111", "3#原料破碎机", 24950.0, 33200.0, -2800.0, "LP1000 内衬3mm304 45kW 钾肥"),
        ("M10112", "4#原料破碎机", 24950.0, 39200.0, -2800.0, "LP1000 内衬3mm304 45kW 磷铵"),
    ]
    for mcode, mname, mx, my, mz, mspec in fine_crusher_specs:
        m_prims: list[EquipmentPrimitive] = [
            *(_box(mx + sx_l, my + sy_l, mz + 380.0, 120.0, 120.0, 760.0, role="support", mat="EQUIP_FRAME") for sx_l in (-550.0, 550.0) for sy_l in (-550.0, 550.0)),
            _frustum(mx, my, mz + 350.0, mx, my, mz + 750.0, 200.0, 500.0, role="hopper", mat="EQUIP_SS304"),
            _cyl(mx, my, mz + 300.0, mx, my, mz + 350.0, 260.0, role="collar", mat="EQUIP_FLANGE"),
            _cyl(mx, my, mz + 750.0, mx, my, mz + 1650.0, 500.0, role="body", mat="EQUIP_CRUSHER"),
            _box(mx, my, mz + 750.0, 1240.0, 1240.0, 65.0, role="support", mat="EQUIP_FRAME"),
            # Top eccentric rectangular inlet hopper (650x380 mouth) & top 5-belt pulley guard spanning to side 45kW motor
            _rect_frustum(mx, my, mz + 1650.0, 920.0, 920.0, mx + 240.0, my, mz + 2120.0, 380.0, 650.0, role="hopper", mat="EQUIP_SS304"),
            _box(mx - 220.0, my, mz + 1880.0, 960.0, 420.0, 220.0, role="guard", mat="EQUIP_SAFETY"),
            *add_bolted_manhole(mx + 500.0, my, mz + 1180.0, (1.0, 0.0, 0.0), radius=195.0, neck_len=75.0, mat="EQUIP_CRUSHER"),
            _box(mx - 580.0, my, mz + 1320.0, 420.0, 520.0, 80.0, role="support", mat="EQUIP_FRAME"),
            *_add_finned_motor(mx - 580.0, my, mz + 1280.0, mx - 580.0, my, mz + 560.0, 240.0, role="motor"),
        ]
        add(mcode, mname, "crusher", "pit", mspec, "EQUIP_CRUSHER", (mx, my, mz), m_prims, sheet="HY202609G-GY10106-3")

    # 4x Raw Bucket Elevators L10101..L10104 (NE30*9.9m right-drive 7.5kW) & 4x LGPS1530-1s Screens (3m height) & 4x WLS400 Screws
    elev_pit_specs = [
        ("L10101", "1#原料提升机", 18450.0, 42950.0, 1.0, "M10105", "1#原料振网筛", 18450.0, 41250.0, -1.0, "L10105", "1#螺旋", 20150.0, 39200.0, 43700.0),
        ("L10102", "2#原料提升机", 18450.0, 29100.0, -1.0, "M10106", "2#原料振网筛", 18450.0, 30800.0, 1.0, "L10106", "2#螺旋", 20150.0, 33000.0, 28500.0),
        ("L10103", "3#原料提升机", 22990.0, 29100.0, -1.0, "M10107", "3#原料振网筛", 22990.0, 30800.0, 1.0, "L10107", "3#螺旋", 23950.0, 33000.0, 28500.0),
        ("L10104", "4#原料提升机", 22990.0, 42950.0, 1.0, "M10108", "4#原料振网筛", 22990.0, 41250.0, -1.0, "L10108", "4#螺旋", 23950.0, 39200.0, 43700.0),
    ]
    for lcode, lname, lx, ly, y_sgn, scode, sname, sx, sy, s_slope, wscode, wsname, wx, wy0, wy1 in elev_pit_specs:
        l_prims = _add_bucket_elevator(lx, ly, -5400.0, 5100.0, 560.0, 1180.0, motor_side_x=1.0)
        add(lcode, lname, "elevator", "pit", "NE30*9.9m 右装 7.5kW 30t/h", "EQUIP_SS304", (lx, ly, -5400.0), l_prims, sheet="HY202609G-GY10106-3")

        # M10105..M10108 LGPS1530-1s (3415x1612x3000mm reduced-height drawing, 5 electromagnetic vibrators, smooth _rect_frustum hopper)
        s_cx = lx + 1250.0
        s_cy = ly - y_sgn * 300.0
        s_prims: list[EquipmentPrimitive] = [
            _box(s_cx, s_cy, 1580.0, 3150.0, 1500.0, 740.0, role="body", mat="EQUIP_CRUSHER", yaw_deg=90.0 * s_slope, pitch_deg=-32.0),
            _box(s_cx, s_cy, 2010.0, 2900.0, 1460.0, 220.0, role="hood", mat="EQUIP_SS304", yaw_deg=90.0 * s_slope, pitch_deg=-32.0),
            # 500x400 top rectangular feed inlet box at upper feed end (height <= 3000mm)
            _box(s_cx, s_cy + s_slope * 1150.0, 2730.0, 500.0, 400.0, 535.0, role="inlet", mat="EQUIP_SS304"),
            # 4 spring-isolated tubular legs (2780x1442 span)
            _box(s_cx - 721.0, s_cy - 1390.0, 560.0, 130.0, 130.0, 1120.0, role="support", mat="EQUIP_FRAME"),
            _box(s_cx + 721.0, s_cy - 1390.0, 560.0, 130.0, 130.0, 1120.0, role="support", mat="EQUIP_FRAME"),
            _box(s_cx - 721.0, s_cy + 1390.0, 560.0, 130.0, 130.0, 1120.0, role="support", mat="EQUIP_FRAME"),
            _box(s_cx + 721.0, s_cy + 1390.0, 560.0, 130.0, 130.0, 1120.0, role="support", mat="EQUIP_FRAME"),
            _cyl(s_cx - 721.0, s_cy - 1390.0, 1120.0, s_cx - 721.0, s_cy - 1390.0, 1280.0, 80.0, role="spring", mat="EQUIP_RUBBER"),
            _cyl(s_cx + 721.0, s_cy - 1390.0, 1120.0, s_cx + 721.0, s_cy - 1390.0, 1280.0, 80.0, role="spring", mat="EQUIP_RUBBER"),
            _cyl(s_cx - 721.0, s_cy + 1390.0, 1120.0, s_cx - 721.0, s_cy + 1390.0, 1280.0, 80.0, role="spring", mat="EQUIP_RUBBER"),
            _cyl(s_cx + 721.0, s_cy + 1390.0, 1120.0, s_cx + 721.0, s_cy + 1390.0, 1280.0, 80.0, role="spring", mat="EQUIP_RUBBER"),
            _box(s_cx + 840.0, s_cy, 1580.0, 160.0, 360.0, 420.0, role="cabinet", mat="EQUIP_CABINET"),
            # Smooth _rect_frustum under-screen collecting hopper
            _rect_frustum(s_cx, s_cy, 220.0, 520.0, 640.0, s_cx, s_cy, 1120.0, 1420.0, 2650.0, role="hopper", mat="EQUIP_SS304"),
            # 5 external high-frequency electromagnetic vibrators mounted above sloped hood
            *(_cyl(s_cx - 420.0, s_cy + (kv - 2.0) * 480.0, 2060.0 - kv * 170.0 * s_slope, s_cx + 420.0, s_cy + (kv - 2.0) * 480.0, 2060.0 - kv * 170.0 * s_slope, 85.0, role="vibrator", mat="EQUIP_MOTOR") for kv in range(5)),
        ]
        add(scode, sname, "screen", "pit", "LGPS1530-1s 3415x1612x3000 0.64kW", "EQUIP_CRUSHER", (s_cx, s_cy, 0.0), s_prims, sheet="HY202609G-GY10106-3")

        # 4x WLS400x4.5m U-trough shaftless screws w/ discharge-end 7.5kW gearmotor
        ws_prims = _conveyor_run(wx, wy0, -3450.0, wx, wy1, -3450.0, 420.0, 420.0, kind="u_screw", with_rollers=False, with_drive=True)
        add(wscode, wsname, "conveyor", "pit", "WLS400x4.5m 无轴螺旋 7.5kW", "EQUIP_SS304", (wx, 0.5 * (wy0 + wy1), -3450.0), ws_prims, sheet="HY202609G-GY10106-3")

    # 3x Long Mixing Scraper Conveyors L10109, L10110, L10111 (MS40 top-left DCY drive per 8.4 PDF)
    for scode, sname, sy, sx0, sx1, z0, z1, spec in (
        ("L10109", "尿素混合刮板机", 37050.0, 14000.0, 50000.0, -5150.0, -4550.0, "MS40x36m 上左装 40t/h"),
        ("L10110", "钾盐混合刮板机", 35950.0, 14000.0, 53500.0, -5150.0, -4550.0, "MS40x39.5m 上左装 40t/h"),
        ("L10111", "磷铵混合刮板机", 34850.0, 23000.0, 46000.0, -5150.0, -4550.0, "MS40x23m 上左装 DCY200 18.5kW"),
    ):
        add(scode, sname, "conveyor", "pit", spec, "EQUIP_CONVEYOR", (0.5 * (sx0 + sx1), sy, z0), _conveyor_run(sx0, sy, z0, sx1, sy, z1, 560.0, 480.0, kind="scraper", drive_pos="top_left"), sheet="HY202609G-GY10106-1")

    # 3x 500 Quick-Release Rotary Feeders L10112, L10113, L10114 (8.12 drawing: 2620x640 base, GR89+5.5kW)
    for fcode, fname, fx0, fy0, fspec in (
        ("L10112", "1#喂料机", 49595.0, 37600.0, "500快拆喂料器 GR89 5.5kW 304"),
        ("L10113", "2#喂料机", 53695.0, 34900.0, "500快拆喂料器 GR89 5.5kW 304"),
        ("L10114", "3#喂料机", 45770.0, 37600.0, "500快拆喂料器 GR89 5.5kW 304"),
    ):
        add(fcode, fname, "conveyor", "pit", fspec, "EQUIP_SS304", (fx0, fy0, -5100.0), _add_quick_release_feeder(fx0, fy0, -5100.0, orient_x=False), sheet="HY202609G-GY10106-4")

    # 3# Return Scraper L10128 running West in East Pit (EL -4.0m) -> right-mounted DCY drive
    add(
        "L10128",
        "3#返料刮板",
        "conveyor",
        "pit",
        "MS40 L=19000mm 右装 304",
        "EQUIP_CONVEYOR",
        (56000.0, 32100.0, -4000.0),
        _conveyor_run(65200.0, 32100.0, -4150.0, 46200.0, 34200.0, -4150.0, 520.0, 440.0, kind="scraper", drive_pos="side_right"),
        sheet="HY202609G-GY10106-1",
    )

    # 2x Micro-Element Loss-in-Weight Feeders W10113A (South -> TG-10113a), W10113B (North -> TG-10113b)
    # Per signed 20-失重称确认.pdf & E3-E3 section: both sit directly on EL±0.000 (height=3465mm, breather @ Z=3450)
    for wcode, wname, wx, wy in (
        ("W10113A", "1#微量元素失重秤", 31927.0, 34928.0),
        ("W10113B", "2#微量元素失重秤", 31927.0, 37368.0),
    ):
        w_prims = _add_loss_in_weight_feeder(wx, wy, 0.0, scale_h=0.80)
        add(wcode, wname, "weigh_feeder", "pit", "WT-10113 1300x1300 2.24t/h 1.1kW 304", "EQUIP_SS304", (wx, wy, 0.0), w_prims, sheet="HY202609G-GY10106-2")

    # 4x 2t Electric Hoists A10101..A10104 (trolleys only: A10101/02/04 on JG101-19 I36a rails @ EL6.500, A10103 suspended directly under GCL2 @ EL6.860, #3 rail cancelled)
    for hcode, hname, hx, hy, hz in (
        ("A10101", "1#电动葫芦", 13950.0, 36000.0, 6500.0),
        ("A10102", "2#电动葫芦", 27450.0, 36000.0, 6500.0),
        ("A10103", "3#电动葫芦", 31950.0, 36025.0, 6860.0),
        ("A10104", "4#电动葫芦", 36450.0, 36000.0, 6500.0),
    ):
        h_prims = [
            _box(hx, hy, hz - 70.0, 340.0, 500.0, 110.0, role="trolley", mat="EQUIP_FRAME"),
            _cyl(hx, hy - 280.0, hz - 280.0, hx, hy + 240.0, hz - 280.0, 185.0, role="body", mat="EQUIP_HOIST"),
            _cyl(hx, hy + 240.0, hz - 280.0, hx, hy + 580.0, hz - 280.0, 145.0, role="motor", mat="EQUIP_MOTOR"),
            _cyl(hx - 55.0, hy - 40.0, hz - 820.0, hx - 55.0, hy - 40.0, hz - 420.0, 22.0, role="cable", mat="EQUIP_FLANGE"),
            _cyl(hx + 55.0, hy - 40.0, hz - 820.0, hx + 55.0, hy - 40.0, hz - 420.0, 22.0, role="cable", mat="EQUIP_FLANGE"),
            _box(hx, hy - 40.0, hz - 940.0, 190.0, 220.0, 230.0, role="hook", mat="RAILING_STEEL"),
        ]
        add(hcode, hname, "hoist", "pit", "2t H=10m 3kW+0.26kW", "EQUIP_HOIST", (hx, hy, hz), h_prims, sheet="HY202609G-GY10106-2")

    # 10x Large-Pipe Welded Sliding Shoes RS10101 (TG-10114, H=440) & RS10102 (TG-10114a, H=340) seated on JG101-19 @ EL 7.260m
    for idx, sx in enumerate((16500.0, 21000.0, 25500.0, 30000.0, 34300.0), 1):
        add(
            f"RS10101_{idx}", f"{idx}#大管焊接管托(TG-10114)", "support", "pit", "J3-800-440-300-C1", "EQUIP_FRAME",
            (sx, 31860.0, 7260.0),
            [_box(sx, 31860.0, 7260.0 + 220.0, 300.0, 260.0, 440.0, role="support", mat="EQUIP_FRAME")],
            sheet="HY202609G-GY10111",
        )
    for idx, sx in enumerate((12000.0, 16500.0, 21000.0, 25500.0, 30000.0), 1):
        add(
            f"RS10102_{idx}", f"{idx}#大管焊接管托(TG-10114a)", "support", "pit", "J3-800-340-300-C1", "EQUIP_FRAME",
            (sx, 40050.0, 7260.0),
            [_box(sx, 40050.0, 7260.0 + 170.0, 300.0, 260.0, 340.0, role="support", mat="EQUIP_FRAME")],
            sheet="HY202609G-GY10111",
        )

    # =========================================================================
    # ZONE 2: PRODUCTION PLANT (塔下厂房区)
    # =========================================================================
    # D10101 Feeding Bag Dust Collector (KHHM72-10: 12170x2930x9022, 3 bays, 8 legs, side stair, screw L=9100)
    d1_nozs = _auto_nozzles_from_nwd(contacts.get("NWD_EQ_25", []), (40470.0, 32182.0), 1600.0, 9000.0)
    add(
        "D10101",
        "投料布袋除尘器",
        "dust_collector",
        "plant",
        "KHHM72-10 45000m3/h 720袋 900m2",
        "EQUIP_CS_VESSEL",
        (40470.0, 32182.0, 0.0),
        _add_bag_dust_collector(40470.0, 32182.0, 1200.0, 2930.0, 12170.0, 7822.0, 3, "y", stair_mode="side_stair"),
        d1_nozs,
        sheet="HY202609G-GY10106-12",
    )

    # C10101 Feeding Dedusting Fan (7-41-11D 90kW: 2900x1800 skid, Φ890 suction, 709x503 upward discharge)
    c1_nozs = _auto_nozzles_from_nwd(contacts.get("NWD_EQ_26", []), (44700.0, 27686.0), 0.0, 1931.0)
    add("C10101", "投料除尘风机", "fan", "plant", "7-41-11D 45000m3/h 90kW 右旋90°", "EQUIP_SS304", (44700.0, 27686.0, 0.0), _add_centrifugal_fan(44700.0, 27686.0, 0.0, 1800.0, 2900.0, 1931.0, discharge_up=True, out_w=503.0, out_d=709.0, inlet_r=445.0), c1_nozs, sheet="HY202609G-GY10106-12")

    # D10103 Finished Product Bag Dust Collector (KHHM84-12: 13930x3406x8812, 4 bays, 10 legs, screw L=19200)
    d3_nozs = _auto_nozzles_from_nwd(contacts.get("NWD_EQ_27", []), (60385.0, 21512.0), 0.0, 8812.0)
    add(
        "D10103",
        "成品布袋除尘器",
        "dust_collector",
        "plant",
        "KHHM84-12 80000m3/h 1008袋 1260m2",
        "EQUIP_CS_VESSEL",
        (60385.0, 21512.0, 0.0),
        _add_bag_dust_collector(60385.0, 21512.0, 300.0, 3406.0, 13930.0, 8512.0, 4, "y", screw_extend_dir=(0.0, 1.0), screw_extend_len=5270.0),
        d3_nozs,
        sheet="HY202609G-GY10106-12",
    )

    # C10104 Product Cooling Fan (6-51-12.7D 185kW: 3500x2000 skid, Φ1136 suction, 976x760 upward discharge)
    c4_nozs = _auto_nozzles_from_nwd(contacts.get("NWD_EQ_32", []), (67000.0, 18000.0), 0.0, 2047.0)
    add("C10104", "成品冷却风机", "fan", "plant", "6-51-12.7D 80000m3/h 185kW 右旋90°", "EQUIP_SS304", (67000.0, 18000.0, 0.0), _add_centrifugal_fan(67000.0, 18000.0, 0.0, 2000.0, 3500.0, 2047.0, discharge_up=True, out_w=760.0, out_d=976.0, inlet_r=568.0), c4_nozs, sheet="HY202609G-GY10106-12")

    # V10116 Return Material Bin (DWG 3rd Ed: 2500x2500x1800 straight + 1700 _rect_frustum cone to 700x550, 2716 rings, 8 ears, twin DN300 bag ports N1/N2)
    v16_prims = [
        # Top cover cone trim + 2716x2716 L100x100x10 stiffening rings @ Z=5500 & Z=3700
        _box(62735.0, 32100.0, 5535.0, 2716.0, 2716.0, 65.0, role="collar", mat="EQUIP_FLANGE"),
        _box(62735.0, 32100.0, 4600.0, 2500.0, 2500.0, 1800.0, role="body", mat="EQUIP_SS304"),
        _box(62735.0, 32100.0, 4600.0, 2716.0, 2716.0, 65.0, role="collar", mat="EQUIP_FRAME"),
        _box(62735.0, 32100.0, 3700.0, 2716.0, 2716.0, 65.0, role="collar", mat="EQUIP_FRAME"),
        _rect_frustum(62735.0, 32100.0, 2000.0, 700.0, 550.0, 62735.0, 32100.0, 3700.0, 2500.0, 2500.0, role="hopper", mat="EQUIP_SS304"),
        # Top cover nozzles A (500x500 -> 600 flange), M (bolted manhole), L (DN100 level), N3 (DN300) + caged ladder
        _box(62735.0, 32100.0, 5600.0, 500.0, 500.0, 200.0, role="inlet", mat="EQUIP_SS304"),
        _box(62735.0, 32100.0, 5685.0, 600.0, 600.0, 40.0, role="collar", mat="EQUIP_FLANGE"),
        *add_bolted_manhole(61985.0, 32100.0, 5500.0, (0.0, 0.0, 1.0), radius=240.0, neck_len=145.0, mat="EQUIP_SS304"),
        _cyl(63535.0, 32100.0, 5500.0, 63535.0, 32100.0, 5700.0, 65.0, role="instrument", mat="EQUIP_COPPER"),
        _cyl(62735.0, 31300.0, 5500.0, 62735.0, 31300.0, 5708.0, 175.0, role="vent", mat="EQUIP_FLANGE"),
        *add_caged_ladder_lod450(64120.0, 32100.0, 0.0, 5600.0, (1.0, 0.0)),
        # Twin angled DN300 big-bag unloading ports (N1, N2 吨包接口) on front (-Y) cone slope
        _cyl(62735.0, 31550.0, 3200.0, 62735.0, 31020.0, 3440.0, 170.0, role="inlet", mat="EQUIP_FLANGE"),
        _cyl(62735.0, 31760.0, 2650.0, 62735.0, 31230.0, 2890.0, 170.0, role="inlet", mat="EQUIP_FLANGE"),
        # Bottom B discharge flange (800x650) + chute
        _box(62735.0, 32100.0, 1965.0, 800.0, 650.0, 65.0, role="valve", mat="EQUIP_FLANGE"),
        _box(62735.0, 32100.0, 1760.0, 700.0, 550.0, 340.0, role="chute", mat="EQUIP_SS304"),
        # 8 ear brackets (3070 span @ Z=4500) + 4 H-steel support columns to ground
        *(_box(62735.0 + ex_e, 32100.0 + sy_e, 4500.0, 260.0, 180.0, 260.0, role="support", mat="EQUIP_FRAME") for ex_e in (-1420.0, 1420.0) for sy_e in (-600.0, 600.0)),
        *(_box(62735.0 + sx_e, 32100.0 + ey_e, 4500.0, 180.0, 260.0, 260.0, role="support", mat="EQUIP_FRAME") for sx_e in (-600.0, 600.0) for ey_e in (-1420.0, 1420.0)),
        _box(61450.0, 30850.0, 2250.0, 180.0, 180.0, 4500.0, role="support", mat="EQUIP_FRAME"),
        _box(64020.0, 30850.0, 2250.0, 180.0, 180.0, 4500.0, role="support", mat="EQUIP_FRAME"),
        _box(61450.0, 33350.0, 2250.0, 180.0, 180.0, 4500.0, role="support", mat="EQUIP_FRAME"),
        _box(64020.0, 33350.0, 2250.0, 180.0, 180.0, 4500.0, role="support", mat="EQUIP_FRAME"),
        _box(62735.0, 30850.0, 1600.0, 2500.0, 120.0, 140.0, role="support", mat="EQUIP_FRAME"),
        _box(62735.0, 33350.0, 1600.0, 2500.0, 120.0, 140.0, role="support", mat="EQUIP_FRAME"),
        _box(61450.0, 32100.0, 1600.0, 120.0, 2500.0, 140.0, role="support", mat="EQUIP_FRAME"),
        _box(64020.0, 32100.0, 1600.0, 120.0, 2500.0, 140.0, role="support", mat="EQUIP_FRAME"),
    ]
    add("V10116", "返料料仓", "hopper", "plant", "2500x2500x3708 15.8m3 S30408+Q235B", "EQUIP_SS304", (62735.0, 32100.0, 2000.0), v16_prims, _auto_nozzles_from_nwd(contacts.get("NWD_EQ_28", []), (62735.0, 32100.0), 2000.0, 5700.0), sheet="HY202609G-V10116")

    # W10114 Return Weigh Belt Scale (DEL0830T4-R per 8.18 PDF: 3370x1036x850, 2220 span, B=800, 500x500 smooth _rect_frustum tail hopper)
    w14_prims = _conveyor_run(62735.0, 31950.0, 750.0, 62735.0, 34950.0, 750.0, 800.0, 420.0, kind="belt") + [
        _box(62215.0, 32290.0, 330.0, 120.0, 120.0, 660.0, role="support", mat="EQUIP_FRAME"),
        _box(63255.0, 32290.0, 330.0, 120.0, 120.0, 660.0, role="support", mat="EQUIP_FRAME"),
        _box(62215.0, 34510.0, 330.0, 120.0, 120.0, 660.0, role="support", mat="EQUIP_FRAME"),
        _box(63255.0, 34510.0, 330.0, 120.0, 120.0, 660.0, role="support", mat="EQUIP_FRAME"),
        _box(62735.0, 33400.0, 520.0, 1036.0, 2400.0, 120.0, role="support", mat="EQUIP_FRAME"),
        _rect_frustum(62735.0, 32400.0, 960.0, 720.0, 820.0, 62735.0, 32400.0, 1460.0, 500.0, 500.0, role="hopper", mat="EQUIP_SS304"),
        _box(62735.0, 32400.0, 1460.0, 600.0, 555.0, 45.0, role="collar", mat="EQUIP_FLANGE"),
        _box(62735.0, 34750.0, 1180.0, 860.0, 640.0, 520.0, role="hood", mat="EQUIP_SS304"),
        _box(62120.0, 33400.0, 780.0, 160.0, 440.0, 420.0, role="cabinet", mat="EQUIP_CS_VESSEL"),
    ]
    add("W10114", "返料计量皮带", "weigh_feeder", "plant", "DEL0830T4-R B=800 L=3370mm 40t/h", "EQUIP_CONVEYOR", (62735.0, 33400.0, 0.0), w14_prims, _auto_nozzles_from_nwd(contacts.get("NWD_EQ_29", []), (62735.0, 33400.0), 0.0, 1460.0), sheet="HY202609G-GY10106-12")

    # L10127 Return Bucket Elevator (NE50x14m right-drive 11kW per 8.4 PDF)
    add("L10127", "返料斗提机", "elevator", "plant", "NE50*14m 右装 11kW 40t/h", "EQUIP_SS304", (65235.0, 32100.0, -5400.0), _add_bucket_elevator(65235.0, 32100.0, -5400.0, 8600.0, 1280.0, 780.0, motor_side_x=1.0), sheet="HY202609G-GY10106-12")

    # L10126 2# Return Scraper (MS40x14.5m right-drive 11kW per 8.4 PDF)
    add("L10126", "2#返料刮板", "conveyor", "plant", "MS40x14.5m 右装 11kW 40t/h", "EQUIP_CONVEYOR", (72600.0, 34500.0, 850.0), _conveyor_run(80200.0, 34500.0, 850.0, 65700.0, 33000.0, 850.0, 480.0, 420.0, kind="scraper", drive_pos="side_right"), sheet="HY202609G-GY10106-12")

    # V10117, V10118, V10119 Air & Condensate Tanks + P10103A, P10103B Condensate Pumps (NE Plant)
    add("V10117", "仪表空气储罐", "vessel", "plant", "DN1600x2600 6.4m3 不锈钢", "EQUIP_SS304", (67100.0, 51200.0, 0.0), _add_vertical_vessel(67100.0, 51200.0, 1080.0, 3680.0, 800.0, mat="EQUIP_SS304", support_z_floor=80.0, manway_deg=180.0), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_33", []), (67100.0, 51200.0), 80.0, 4080.0), sheet="HY202609G-GY10106-12")
    add("V10118", "压缩空气缓冲罐", "vessel", "plant", "DN1600x2600 6.4m3 Q345R", "EQUIP_CS_VESSEL", (67100.0, 53700.0, 0.0), _add_vertical_vessel(67100.0, 53700.0, 1080.0, 3680.0, 800.0, mat="EQUIP_CS_VESSEL", support_z_floor=80.0, manway_deg=180.0), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_34", []), (67100.0, 53700.0), 80.0, 4080.0), sheet="HY202609G-GY10106-12")
    add("V10119", "冷凝液罐", "vessel", "plant", "DN1600x2600 Q345R 0.8MPa", "EQUIP_CS_VESSEL", (67100.0, 56700.0, 0.0), _add_vertical_vessel(67100.0, 56700.0, 1300.0, 3900.0, 1000.0, mat="EQUIP_CS_VESSEL", support_z_floor=300.0, manway_deg=180.0), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_35", []), (67100.0, 56700.0), 300.0, 4667.0), sheet="HY202609G-GY10106-12")

    add("P10103A", "1#冷凝水泵", "pump", "plant", "18m3/h H=50m 15kW", "EQUIP_SS304", (64730.0, 57200.0, 100.0), _add_pump(64730.0, 57200.0, 100.0, 900.0, 320.0, 410.0, orient_x=True), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_31", []), (64730.0, 57200.0), 100.0, 510.0), sheet="HY202609G-GY10106-12")
    add("P10103B", "2#冷凝水泵", "pump", "plant", "18m3/h H=50m 15kW", "EQUIP_SS304", (64730.0, 56200.0, 100.0), _add_pump(64730.0, 56200.0, 100.0, 900.0, 320.0, 410.0, orient_x=True), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_30", []), (64730.0, 56200.0), 100.0, 510.0), sheet="HY202609G-GY10106-12")

    # L10120 Main Tower-to-Cooler Discharge Belt (TD75-1000, L=28000mm, 10deg inclined)
    l20_prims = _conveyor_run(49695.0, 49350.0, 800.0, 72850.0, 36650.0, 5500.0, 1000.0, 550.0, kind="belt") + [
        _box(73475.0, 36025.0, 5050.0, 1650.0, 1200.0, 1100.0, role="chute", mat="EQUIP_SS304", yaw_deg=-42.0),
        # Twin-leg H-frame steel trestles at X=61500 & X=67200 (on PLANT_GROUND_0.000, avoiding DK_ROOF_EAST holes)
        _box(61500.0, 42880.0 - 340.0, 1580.0, 180.0, 180.0, 3160.0, role="support", mat="EQUIP_FRAME"),
        _box(61500.0, 42880.0 + 340.0, 1580.0, 180.0, 180.0, 3160.0, role="support", mat="EQUIP_FRAME"),
        _box(61500.0, 42880.0, 3120.0, 220.0, 920.0, 180.0, role="support", mat="EQUIP_FRAME"),
        _box(61500.0, 42880.0, 1550.0, 140.0, 760.0, 140.0, role="support", mat="EQUIP_FRAME"),
        _box(67200.0, 39750.0 - 340.0, 2080.0, 180.0, 180.0, 4160.0, role="support", mat="EQUIP_FRAME"),
        _box(67200.0, 39750.0 + 340.0, 2080.0, 180.0, 180.0, 4160.0, role="support", mat="EQUIP_FRAME"),
        _box(67200.0, 39750.0, 4120.0, 220.0, 920.0, 180.0, role="support", mat="EQUIP_FRAME"),
        _box(67200.0, 39750.0, 2050.0, 140.0, 760.0, 140.0, role="support", mat="EQUIP_FRAME"),
    ]
    add("L10120", "出料皮带", "conveyor", "plant", "TD75-1000 L=28000mm 100t/h 11kW", "EQUIP_CONVEYOR", (61270.0, 42875.0, 3150.0), l20_prims, sheet="HY202609G-GY10106-5")

    # =========================================================================
    # ZONE 3: 125M GRANULATING TOWER & SQUARE CORE (造粒塔与方塔区)
    # =========================================================================
    # A10110 Double-Layer Scraper (Φ20000 upper 5° sloped + 20° swept arms @ EL+7.8m / Φ15800 lower bogie arms @ EL+5.6m per 8.12 drawing)
    a10_prims: list[EquipmentPrimitive] = [
        _cyl(49695.0, 48500.0, 1400.0, 49695.0, 48500.0, 8900.0, 560.0, role="column", mat="EQUIP_FRAME"),
        _cyl(49695.0, 48500.0, 7480.0, 49695.0, 48500.0, 8120.0, 860.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(49695.0, 48500.0, 5320.0, 49695.0, 48500.0, 5860.0, 820.0, role="collar", mat="EQUIP_FLANGE"),
        # Upper Φ19400 cantilever 5° screw-flight arms (staying strictly above ZLT_KZ_OUT_U @ 6665 & ZLT_TRAY_CURB @ R=9900)
        _box(49695.0, 48500.0, 7920.0, 19200.0, 440.0, 500.0, role="arm_upper", mat="EQUIP_SS304", yaw_deg=15.0),
        _box(49695.0, 48500.0, 5620.0, 15200.0, 440.0, 500.0, role="arm_lower", mat="EQUIP_SS304", yaw_deg=105.0),
        # Lower Ø15800 bogie drive carriages + motors + cable truss stays
        *(_box(49695.0 + sgn_b * 7600.0 * math.cos(math.radians(105.0)), 48500.0 + sgn_b * 7600.0 * math.sin(math.radians(105.0)), 5620.0, 620.0, 780.0, 480.0, role="arm_lower", mat="EQUIP_FRAME", yaw_deg=105.0) for sgn_b in (-1.0, 1.0)),
        *(_cyl(49695.0, 48500.0, 8820.0, 49695.0 + sgn_b * 8800.0 * math.cos(math.radians(15.0)), 48500.0 + sgn_b * 8800.0 * math.sin(math.radians(15.0)), 8050.0, 42.0, role="truss", mat="EQUIP_FRAME") for sgn_b in (-1.0, 1.0)),
        *(
            _box(
                49695.0 + off_r * math.cos(math.radians(15.0)),
                48500.0 + off_r * math.sin(math.radians(15.0)),
                7540.0,
                520.0,
                95.0,
                160.0,
                role="arm_upper",
                mat="EQUIP_CRUSHER",
                yaw_deg=15.0 + 20.0,
            )
            for off_r in (-8400.0, -6400.0, -4400.0, -2400.0, 2400.0, 4400.0, 6400.0, 8400.0)
        ),
        *(
            _box(
                49695.0 + off_r * math.cos(math.radians(105.0)),
                48500.0 + off_r * math.sin(math.radians(105.0)),
                5320.0,
                520.0,
                95.0,
                160.0,
                role="arm_lower",
                mat="EQUIP_CRUSHER",
                yaw_deg=105.0 + 35.0,
            )
            for off_r in (-6600.0, -4900.0, -3200.0, -1500.0, 1500.0, 3200.0, 4900.0, 6600.0)
        ),
        _frustum(49695.0, 48500.0, 4050.0, 49695.0, 48500.0, 5080.0, 300.0, 740.0, role="chute", mat="EQUIP_SS304"),
        _box(49695.0, 48500.0, 1020.0, 1360.0, 1180.0, 760.0, role="reducer", mat="EQUIP_FRAME"),
        *_add_finned_motor(49695.0 + 680.0, 48500.0, 1020.0, 49695.0 + 1320.0, 48500.0, 1020.0, 210.0, role="motor"),
        *_add_finned_motor(49695.0 - 680.0, 48500.0, 1020.0, 49695.0 - 1320.0, 48500.0, 1020.0, 210.0, role="motor"),
    ]
    add("A10110", "双层刮料机", "scraper", "tower", "Ø20000mm 上5.5kWx2/下7.5kWx2/主30kW", "EQUIP_SS304", (49695.0, 48500.0, 5100.0), a10_prims, sheet="HY202609G-GY10106-5")

    # W10118A, W10118B Polyglutamic Acid Dosing Systems on CORE_HALL_±0.000
    for wcode, wname, wx, wy in (("W10118A", "1#聚谷氨酸添加系统", 47600.0, 33600.0), ("W10118B", "2#聚谷氨酸添加系统", 48600.0, 33600.0)):
        wp = [
            _box(wx, wy, 120.0, 950.0, 1100.0, 240.0, role="support", mat="EQUIP_FRAME"),
            _cyl(wx, wy - 200.0, 240.0, wx, wy - 200.0, 1450.0, 360.0, role="body", mat="EQUIP_SS304"),
            _cyl(wx, wy - 200.0, 1450.0, wx, wy - 200.0, 1510.0, 385.0, role="collar", mat="EQUIP_FLANGE"),
            _cyl(wx, wy - 200.0, 1510.0, wx, wy - 200.0, 1820.0, 100.0, role="motor", mat="EQUIP_MOTOR"),
            _cyl(wx - 150.0, wy + 280.0, 240.0, wx - 150.0, wy + 280.0, 620.0, 120.0, role="pump", mat="EQUIP_MOTOR"),
            _cyl(wx + 150.0, wy + 280.0, 240.0, wx + 150.0, wy + 280.0, 620.0, 120.0, role="pump", mat="EQUIP_MOTOR"),
            _box(wx - 360.0, wy + 280.0, 820.0, 140.0, 340.0, 520.0, role="cabinet", mat="EQUIP_CS_VESSEL"),
        ]
        add(wcode, wname, "dosing", "tower", "0-300kg/h H=110m 304", "EQUIP_SS304", (wx, wy, 0.0), wp, sheet="HY202609G-GY10106-5")

    # 3x High-Tower Bucket Elevators L10115/116/117 (7.14 signed PDF: 底至上轴 127.1/122.6/118.1m + 740mm head hood -> top +119.34/+114.84/+110.34m)
    add("L10115", "1#高塔斗提机", "elevator", "tower", "TGD315*127.1m 30kW+辅2.2kW 右后装", "EQUIP_SS304", (49695.0, 36600.0, -8500.0), _add_bucket_elevator(49695.0, 36600.0, -8500.0, 119340.0, 760.0, 980.0, motor_side_x=-1.0, aux_drive=True), sheet="HY202609G-GY10106-11")
    add("L10116", "2#高塔斗提机", "elevator", "tower", "TGD400*122.6m 37kW+辅2.2kW 右后装", "EQUIP_SS304", (53695.0, 33600.0, -8500.0), _add_bucket_elevator(53695.0, 33600.0, -8500.0, 114840.0, 1480.0, 820.0, motor_side_x=-1.0, aux_drive=True), sheet="HY202609G-GY10106-11")
    add("L10117", "3#高塔斗提机", "elevator", "tower", "TGD315*118.1m 30kW+辅2.2kW 左后装", "EQUIP_SS304", (45770.0, 36600.0, -8500.0), _add_bucket_elevator(45770.0, 36600.0, -8500.0, 110340.0, 1420.0, 820.0, motor_side_x=-1.0, aux_drive=True), sheet="HY202609G-GY10106-11")

    # A10111 1t Tower Elevator (7.23 西继迅达 1000kg 2.5m/s H=115.96m, cabin 2400mm, counterweight + overspeed governor + 2T hook)
    a11_prims = [
        _box(53400.0, 30950.0, 60000.0, 120.0, 120.0, 123660.0, role="rail", mat="EQUIP_FRAME"),
        _box(55100.0, 30950.0, 60000.0, 120.0, 120.0, 123660.0, role="rail", mat="EQUIP_FRAME"),
        _box(54920.0, 30950.0, 1600.0, 260.0, 1100.0, 2600.0, role="frame", mat="EQUIP_FRAME"),
        _box(54250.0, 30950.0, 1380.0, 1520.0, 1720.0, 2400.0, role="cabin", mat="EQUIP_SS304"),
        _box(54250.0, 30070.0, 1340.0, 1080.0, 45.0, 2120.0, role="frame", mat="EQUIP_CS_VESSEL"),
        _box(54250.0, 30950.0, 2640.0, 1600.0, 1800.0, 120.0, role="frame", mat="EQUIP_FRAME"),
        _box(54250.0, 30950.0, 3140.0, 1440.0, 1640.0, 45.0, role="rail", mat="RAILING_STEEL"),
        # +121.9m traction machine room: skid + traction sheave + reducer + finned motor + governor + control cabinet + 2T maintenance beam
        _box(54250.0, 30950.0, 122020.0, 1640.0, 1720.0, 240.0, role="support", mat="EQUIP_FRAME"),
        _cyl(53700.0, 30950.0, 122620.0, 53920.0, 30950.0, 122620.0, 360.0, role="sheave", mat="EQUIP_FLANGE"),
        _box(54180.0, 30950.0, 122560.0, 480.0, 520.0, 540.0, role="reducer", mat="EQUIP_FRAME"),
        *_add_finned_motor(54440.0, 30950.0, 122560.0, 55020.0, 30950.0, 122560.0, 240.0, role="motor"),
        _cyl(53480.0, 31550.0, 122320.0, 53480.0, 31550.0, 122720.0, 130.0, role="governor", mat="RAILING_STEEL"),
        _box(54250.0, 31650.0, 122750.0, 760.0, 280.0, 1420.0, role="cabinet", mat="EQUIP_CS_VESSEL"),
        _box(54250.0, 30950.0, 124520.0, 180.0, 1800.0, 220.0, role="hoist", mat="EQUIP_HOIST"),
    ]
    add("A10111", "电梯", "elevator_passenger", "tower", "1000kg 2.5m/s H=115.96m 井道123.66m", "EQUIP_SS304", (54250.0, 30950.0, 0.0), a11_prims, sheet="HY202609G-GY10106-10")

    # A10106 15t Hoist Winch inside East Hoist Bay machine deck (+121.900m)
    a06_prims = [
        _box(53720.0, 36900.0, 122060.0, 2000.0, 1520.0, 320.0, role="support", mat="EQUIP_FRAME"),
        _box(52900.0, 36900.0, 122560.0, 180.0, 520.0, 720.0, role="bearing", mat="EQUIP_FRAME"),
        _box(54160.0, 36900.0, 122560.0, 180.0, 520.0, 720.0, role="bearing", mat="EQUIP_FRAME"),
        _cyl(53000.0, 36900.0, 122860.0, 54060.0, 36900.0, 122860.0, 390.0, role="drum", mat="EQUIP_HOIST"),
        _cyl(53000.0, 36900.0, 122860.0, 53060.0, 36900.0, 122860.0, 510.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(54000.0, 36900.0, 122860.0, 54060.0, 36900.0, 122860.0, 510.0, role="collar", mat="EQUIP_FLANGE"),
        _box(54380.0, 36900.0, 122720.0, 400.0, 580.0, 620.0, role="reducer", mat="EQUIP_FRAME"),
        _cyl(54580.0, 36900.0, 122820.0, 54680.0, 36900.0, 122820.0, 165.0, role="guard", mat="RAILING_STEEL"),
        *_add_finned_motor(54680.0, 36900.0, 122820.0, 55220.0, 36900.0, 122820.0, 225.0, role="motor"),
    ]
    add("A10106", "卷扬机", "hoist", "tower", "15t H=120m Ø30mm 30kW", "EQUIP_HOIST", (53720.0, 36900.0, 121900.0), a06_prims, sheet="HY202609G-GY10106-10")

    # V10114 Steam-Water Separator @ +92.400m (NWD_EQ_52)
    add(
        "V10114",
        "汽水分离器",
        "vessel",
        "tower",
        "Ø1500x3000 3.63m3 Q345R",
        "EQUIP_CS_VESSEL",
        (45795.0, 34600.0, 92400.0),
        _add_vertical_vessel(45795.0, 34600.0, 92750.0, 95025.0, 750.0, mat="EQUIP_CS_VESSEL", support_z_floor=92400.0, manway_deg=180.0),
        _auto_nozzles_from_nwd(contacts.get("NWD_EQ_52", []), (45795.0, 34600.0), 92500.0, 95375.0),
        sheet="HY202609G-GY10106-7",
    )

    # V10113 Steam Header @ +98.000m (NWD_EQ_53)
    v13_prims = [
        _cyl(47345.0, 39600.0, 99092.0, 47345.0, 43100.0, 99092.0, 188.5, role="body", mat="EQUIP_CS_VESSEL"),
        _cyl(47345.0, 39510.0, 99092.0, 47345.0, 39600.0, 99092.0, 215.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(47345.0, 43100.0, 99092.0, 47345.0, 43190.0, 99092.0, 215.0, role="collar", mat="EQUIP_FLANGE"),
        _box(47345.0, 40200.0, 98450.0, 420.0, 260.0, 900.0, role="support", mat="EQUIP_FRAME"),
        _box(47345.0, 42500.0, 98450.0, 420.0, 260.0, 900.0, role="support", mat="EQUIP_FRAME"),
        _box(47345.0, 40200.0, 98030.0, 480.0, 320.0, 60.0, role="support", mat="EQUIP_FRAME"),
        _box(47345.0, 42500.0, 98030.0, 480.0, 320.0, 60.0, role="support", mat="EQUIP_FRAME"),
        *(p for yb in (40050.0, 40700.0, 41350.0, 42000.0, 42650.0) for p in add_handwheel_valve(47345.0, yb, 99420.0, (0.0, 0.0, 1.0), 108.0, role="valve")),
        _cyl(47345.0, 40400.0, 99260.0, 47345.0, 40400.0, 99680.0, 45.0, role="safety_valve", mat="EQUIP_SAFETY"),
        _cyl(47345.0, 42900.0, 98750.0, 47345.0, 42900.0, 98920.0, 40.0, role="drain", mat="EQUIP_FLANGE"),
        _cyl(47130.0, 41350.0, 99092.0, 46970.0, 41350.0, 99092.0, 20.0, role="instrument", mat="EQUIP_COPPER"),
        _cyl(46960.0, 41350.0, 99160.0, 46985.0, 41350.0, 99160.0, 65.0, role="instrument", mat="EQUIP_CABINET"),
    ]
    add("V10113", "蒸汽分汽缸", "vessel", "tower", "Ø377x3400 1.0MPa Q345R", "EQUIP_CS_VESSEL", (47345.0, 41350.0, 98000.0), v13_prims, _auto_nozzles_from_nwd(contacts.get("NWD_EQ_53", []), (47345.0, 41350.0), 98000.0, 99372.0), sheet="HY202609G-GY10106-8")

    # A10109 Prilling Granulator (8.17 foundation drawing: 2250x1500 frame w/ 6x 200x200x20 anchor pads + 665 offset switchover column + dual priller heads)
    a09_prims = [
        # 2250x1500 outer H-steel base frame + 6x 200x200 anchor baseplates seated on +98.000m opening curb
        _box(49695.0 + 332.5, 48500.0 - 750.0, 98080.0, 2250.0, 160.0, 160.0, role="frame", mat="EQUIP_FRAME"),
        _box(49695.0 + 332.5, 48500.0 + 750.0, 98080.0, 2250.0, 160.0, 160.0, role="frame", mat="EQUIP_FRAME"),
        _box(49695.0 - 792.5, 48500.0, 98080.0, 160.0, 1660.0, 160.0, role="frame", mat="EQUIP_FRAME"),
        _box(49695.0 + 1457.5, 48500.0, 98080.0, 160.0, 1660.0, 160.0, role="frame", mat="EQUIP_FRAME"),
        *(_box(49695.0 + ax_o, 48500.0 + ay_o, 98020.0, 220.0, 220.0, 40.0, role="support", mat="EQUIP_FLANGE") for ax_o in (-665.0, 332.5, 1330.0) for ay_o in (-750.0, 750.0)),
        # +665mm offset vertical rotary switchover column + twin cantilevered arm bridge + working/standby priller baskets
        _cyl(49695.0 + 665.0, 48500.0, 98100.0, 49695.0 + 665.0, 48500.0, 100350.0, 190.0, role="column", mat="EQUIP_FRAME"),
        _box(49695.0 + 332.5, 48500.0, 100180.0, 1980.0, 460.0, 240.0, role="frame", mat="EQUIP_FRAME"),
        # Active prilling basket aligned to 800x800 tower-center opening + standby prilling head
        _cyl(49695.0, 48500.0, 97600.0, 49695.0, 48500.0, 100080.0, 520.0, role="body", mat="EQUIP_SS304"),
        _cyl(49695.0, 48500.0, 98400.0, 49695.0, 48500.0, 99400.0, 570.0, role="jacket", mat="EQUIP_FLANGE"),
        _frustum(49695.0, 48500.0, 96500.0, 49695.0, 48500.0, 97600.0, 310.0, 510.0, role="priller_head", mat="EQUIP_SS304"),
        _cyl(49695.0 + 1220.0, 48500.0, 98350.0, 49695.0 + 1220.0, 48500.0, 100080.0, 420.0, role="body", mat="EQUIP_SS304"),
        *_add_finned_motor(49695.0, 48500.0, 100300.0, 49695.0, 48500.0, 100980.0, 185.0, role="motor"),
        *_add_finned_motor(49695.0 + 1220.0, 48500.0, 100300.0, 49695.0 + 1220.0, 48500.0, 100980.0, 175.0, role="motor"),
    ]
    add("A10109", "CD-GT9/ZKL-20 造粒机", "granulator", "tower", "22塔 2250x1500底座 偏心665切换 304", "EQUIP_SS304", (49695.0, 48500.0, 98000.0), a09_prims, [_noz("IN", 150.0, 49695.0, 47900.0, 99500.0, 0.0, -1.0, 0.0, "PL-10105-J")], sheet="HY202609G-GY10106-8")

    # A10108A, A10108B 2# Horizontal Emulsifiers (8.12 drawing: 1100 skid, 22kW, DN150/100 ports)
    for ecode, ename, ex, ey, nk in (("A10108A", "2#乳化机A", 47799.0, 47550.0, "NWD_EQ_54"), ("A10108B", "2#乳化机B", 50191.0, 47550.0, "NWD_EQ_57")):
        add(ecode, ename, "emulsifier", "tower", "卧式乳化机 22kW 1500r/min 304", "EQUIP_SS304", (ex, ey, 100000.0), _add_horizontal_emulsifier(ex, ey, 100000.0, motor_dir_x=-1.0), _auto_nozzles_from_nwd(contacts.get(nk, []), (ex, ey), 99986.0, 100650.0), sheet="HY202609G-GY10106-8")

    # R10103 Second Mixing Tank @ +102.500m (8.28 drawing JLH20260707-03: DN2200x2500 ear=1000 45kW)
    add(
        "R10103",
        "二混槽",
        "reactor_mixer",
        "tower",
        "DN2200x2500 8.8m3 45kW 210r/min 316L",
        "EQUIP_SS304",
        (48995.0, 45750.0, 102500.0),
        _add_tower_mixing_tank(48995.0, 45750.0, 102500.0, 2200.0, 2500.0, 1000.0, outlet_degs=(20.0, 45.0)),
        _auto_nozzles_from_nwd(contacts.get("NWD_EQ_55", []), (48995.0, 45750.0), 101000.0, 103500.0),
        sheet="HY202609G-GY10106-8",
    )

    # A10107 1# Horizontal Emulsifier @ +105.0m (8.12 drawing)
    add("A10107", "1#乳化机", "emulsifier", "tower", "卧式乳化机 22kW 1500r/min 304", "EQUIP_SS304", (50523.0, 44600.0, 105000.0), _add_horizontal_emulsifier(50523.0, 44600.0, 105000.0, motor_dir_x=1.0), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_58", []), (50523.0, 44600.0), 105000.0, 105650.0), sheet="HY202609G-GY10106-8")

    # R10102 First Mixing Tank @ +107.000m (8.28 drawing JLH20260707-02: DN2400x2700 ear=650 45kW)
    add(
        "R10102",
        "一混槽",
        "reactor_mixer",
        "tower",
        "DN2400x2700 11.3m3 45kW 210r/min 316L",
        "EQUIP_SS304",
        (50295.0, 42750.0, 107000.0),
        _add_tower_mixing_tank(50295.0, 42750.0, 107000.0, 2400.0, 2700.0, 650.0, outlet_degs=(45.0,)),
        _auto_nozzles_from_nwd(contacts.get("NWD_EQ_61", []), (50295.0, 42750.0), 104950.0, 107700.0),
        sheet="HY202609G-GY10106-9",
    )

    # R10101 Urea Melter Tank @ +111.500m (8.28 drawing JLH20260707-01: DN2300x2600 ear=650 37kW)
    add(
        "R10101",
        "尿素熔融槽",
        "reactor_mixer",
        "tower",
        "DN2300x2600 10.0m3 37kW 210r/min 316L",
        "EQUIP_SS304",
        (49695.0, 40250.0, 111500.0),
        _add_tower_mixing_tank(49695.0, 40250.0, 111500.0, 2300.0, 2600.0, 650.0, outlet_degs=(45.0,)),
        _auto_nozzles_from_nwd(contacts.get("NWD_EQ_60", []), (49695.0, 40250.0), 109550.0, 112200.0),
        sheet="HY202609G-GY10106-9",
    )

    # L10118 (MS40x9.6m top-left DCY 11kW) & L10119 (MS40x9.45m top-left DCY 11kW) per CAD gy1016 EL+107.0/102.5m
    add("L10118", "塔上钾盐刮板", "conveyor", "tower", "MS40x9.6m 上左装 11kW", "EQUIP_CONVEYOR", (51362.1, 38300.0, 108650.0), _conveyor_run(51529.7, 33500.0, 108650.0, 51194.5, 43100.0, 108650.0, 500.0, 430.0, kind="scraper", drive_pos="top_left"), sheet="HY202609G-GY10106-9")
    add("L10119", "塔上磷铵刮板", "conveyor", "tower", "MS40x9.45m 上左装 11kW", "EQUIP_CONVEYOR", (48295.0, 41325.0, 104150.0), _conveyor_run(48295.0, 36600.0, 104150.0, 48295.0, 46050.0, 104150.0, 500.0, 430.0, kind="scraper", drive_pos="top_left"), sheet="HY202609G-GY10106-8")

    # M10113, M10114, M10115 Inline Square-Flanged Permanent Magnetic Separators (8.12 drawing: 700x700x600 S30408, 450x450 body, hinged magnet door)
    for mcode, mname, mx, my, mz in (
        ("M10113", "尿素除铁器", 49695.0, 39550.0, 112550.0),
        ("M10114", "钾盐除铁器", 51745.0, 33600.0, 111500.0),
        ("M10115", "磷铵除铁器", 47425.0, 36600.0, 107000.0),
    ):
        sep_prims = [
            _box(mx, my, mz + 300.0, 450.0, 450.0, 600.0, role="body", mat="EQUIP_SS304"),
            _box(mx, my, mz + 580.0, 700.0, 700.0, 40.0, role="collar", mat="EQUIP_FLANGE"),
            _box(mx, my, mz + 20.0, 700.0, 700.0, 40.0, role="collar", mat="EQUIP_FLANGE"),
            # Hinged front cleanout magnetic plate door + toggle latch + pull handle
            _box(mx, my - 255.0, mz + 300.0, 410.0, 65.0, 430.0, role="magnet", mat="EQUIP_CRUSHER"),
            _cyl(mx - 120.0, my - 305.0, mz + 300.0, mx + 120.0, my - 305.0, mz + 300.0, 26.0, role="handle", mat="RAILING_STEEL"),
        ]
        add(mcode, mname, "separator", "tower", "管道永磁除铁器 700x700x600 3000GS S30408", "EQUIP_SS304", (mx, my, mz), sep_prims, sheet="HY202609G-GY10106-11")

    # D10102 Mixing Tail-Gas Bag Dust Collector (KHHM72-6 per 8.26 PDF: 7450x2930x6936, 2 bays, 6 legs, screw L=7600 w/ 650mm drop)
    add(
        "D10102",
        "混合布袋除尘器",
        "dust_collector",
        "tower",
        "KHHM72-6 25000m3/h 432袋 432m2",
        "EQUIP_CS_VESSEL",
        (48495.0, 51008.0, 107000.0),
        _add_bag_dust_collector(48495.0, 51008.0, 107000.0, 2930.0, 7450.0, 6936.0, 2, "y", screw_extend_dir=(0.0, 1.0), screw_extend_len=750.0),
        _auto_nozzles_from_nwd(contacts.get("NWD_EQ_59", []), (48495.0, 51008.0), 107000.0, 113936.0),
        sheet="HY202609G-GY10106-9",
    )

    # T10101A & T10101B FRP Wet Scrubbers (9.2 drawings YN2612101/02-00: 2 cantilevered platforms, rails, ladder, spray ports, T10101B w/ Φ800x5000 stack)
    add(
        "T10101A",
        "1#洗涤塔",
        "scrubber",
        "tower",
        "DN1800x6600mm FRP 双检修平台",
        "EQUIP_FRP",
        (48395.0, 45200.0, 116000.0),
        _add_frp_scrubber(48395.0, 45200.0, 116000.0, with_stack=False),
        _auto_nozzles_from_nwd(contacts.get("NWD_EQ_64", []), (48395.0, 45200.0), 116200.0, 122600.0),
        sheet="HY202609G-GY10106-10",
    )
    add(
        "T10101B",
        "2#洗涤塔",
        "scrubber",
        "tower",
        "DN1800x6600+Φ800x5000排气筒 FRP",
        "EQUIP_FRP",
        (48395.0, 40700.0, 116000.0),
        _add_frp_scrubber(48395.0, 40700.0, 116000.0, with_stack=True),
        _auto_nozzles_from_nwd(contacts.get("NWD_EQ_63", []), (48395.0, 40700.0), 116200.0, 127600.0),
        sheet="HY202609G-GY10106-10",
    )

    # P10101A, P10101B Scrubbing Pumps @ +116.000m (NWD_EQ_66/65)
    add("P10101A", "1#洗涤泵", "pump", "tower", "30m3/h H=46m 15kW 304", "EQUIP_SS304", (50205.0, 47700.0, 116000.0), _add_pump(50205.0, 47700.0, 116000.0, 1200.0, 400.0, 525.0, orient_x=False), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_66", []), (50205.0, 47700.0), 116000.0, 116675.0), sheet="HY202609G-GY10106-10")
    add("P10101B", "2#洗涤泵", "pump", "tower", "30m3/h H=46m 15kW 304", "EQUIP_SS304", (50205.0, 43200.0, 116000.0), _add_pump(50205.0, 43200.0, 116000.0, 1200.0, 400.0, 525.0, orient_x=False), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_65", []), (50205.0, 43200.0), 116000.0, 116675.0), sheet="HY202609G-GY10106-10")

    # C10102 Mixing Tail-Gas Fan @ +116.000m (9-26-10.5D 55kW: 2550x1700 skid, Φ690 suction, 615x436 upward discharge)
    add("C10102", "混合尾气风机", "fan", "tower", "9-26-10.5D 25000m3/h 55kW 右旋90°", "EQUIP_SS304", (50453.0, 55828.0, 116000.0), _add_centrifugal_fan(50453.0, 55828.0, 116000.0, 2550.0, 1700.0, 1983.0, discharge_up=True, out_w=436.0, out_d=615.0, inlet_r=345.0), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_67", []), (50453.0, 55828.0), 116000.0, 118267.0), sheet="HY202609G-GY10106-10")

    # C10103A..H 8x Ex Axial Wall Fans (BT35-8 per 8.26 signed drawing: Φ810x650 barrel, Φ890 flanges, 600 feet, Ex box, front/rear grilles)
    for fi, (code_pair, z_base) in enumerate(
        (
            (("C10103A", "C10103B"), 98000.0),
            (("C10103C", "C10103D"), 102500.0),
            (("C10103E", "C10103F"), 107000.0),
            (("C10103G", "C10103H"), 111500.0),
        ),
        1,
    ):
        for tag_c, x_w in ((code_pair[0], 46120.0), (code_pair[1], 53270.0)):
            cz = z_base + 1700.0
            fp = [
                _cyl(x_w - 325.0, 43900.0, cz, x_w + 325.0, 43900.0, cz, 405.0, role="body", mat="EQUIP_SS304"),
                _cyl(x_w - 325.0, 43900.0, cz, x_w - 285.0, 43900.0, cz, 445.0, role="collar", mat="EQUIP_FLANGE"),
                _cyl(x_w + 285.0, 43900.0, cz, x_w + 325.0, 43900.0, cz, 445.0, role="collar", mat="EQUIP_FLANGE"),
                _cyl(x_w - 170.0, 43900.0, cz, x_w + 170.0, 43900.0, cz, 145.0, role="motor", mat="EQUIP_MOTOR"),
                _box(x_w, 43900.0, cz - 436.0, 480.0, 600.0, 50.0, role="support", mat="EQUIP_FRAME"),
                _box(x_w, 44320.0, cz, 160.0, 90.0, 140.0, role="cabinet", mat="EQUIP_CABINET"),
                _box(x_w, 43900.0, cz, 80.0, 740.0, 40.0, role="support", mat="EQUIP_FRAME"),
                _box(x_w, 43900.0, cz, 80.0, 40.0, 740.0, role="support", mat="EQUIP_FRAME"),
                _cyl(x_w - 315.0, 43900.0, cz, x_w - 295.0, 43900.0, cz, 370.0, role="guard", mat="EQUIP_SAFETY"),
                _cyl(x_w + 295.0, 43900.0, cz, x_w + 315.0, 43900.0, cz, 370.0, role="guard", mat="EQUIP_SAFETY"),
                _box(x_w - 60.0, 43900.0, cz, 35.0, 720.0, 95.0, role="impeller", mat="EQUIP_SS304", pitch_deg=35.0),
                _box(x_w - 60.0, 43900.0, cz, 35.0, 95.0, 720.0, role="impeller", mat="EQUIP_SS304", pitch_deg=-35.0),
                _box(x_w - 60.0, 43900.0, cz, 35.0, 720.0, 95.0, role="impeller", mat="EQUIP_SS304", pitch_deg=95.0),
            ]
            add(tag_c, f"轴流风机{tag_c[-1]}", "fan", "tower", "BT35-8 Ø810x650 30500m3/h 4kW ExdIIBT4", "EQUIP_SS304", (x_w, 43900.0, cz), fp, sheet="HY202609G-GY10106-8")

    # Roof High-Level Water Tank (高位水箱, NWD_EQ_62 on CORE_HALL_+121.900)
    wt_prims = [
        # 5 longitudinal I-beam channel skids on +121.9m slab
        *(_box(46870.0, 35600.0 + (-1400.0 + 700.0 * k), 122025.0, 4450.0, 160.0, 250.0, role="support", mat="EQUIP_FRAME") for k in range(5)),
        # SUS304 modular stamped-panel tank body + horizontal/vertical panel seam stiffeners
        _box(46870.0, 35600.0, 124400.0, 4350.0, 3466.0, 4500.0, role="body", mat="EQUIP_SS304"),
        *(_box(46870.0, 35600.0, 122150.0 + h * 1125.0, 4410.0, 3526.0, 50.0, role="collar", mat="EQUIP_FLANGE") for h in range(1, 5)),
        # Top bolted manhole, gooseneck breather vent, bypass level gauge & caged vertical access ladder
        *add_bolted_manhole(45500.0, 35600.0, 126650.0, (0.0, 0.0, 1.0), radius=280.0, neck_len=190.0, mat="EQUIP_SS304"),
        _cyl(48200.0, 35600.0, 126650.0, 48200.0, 35600.0, 127250.0, 80.0, role="vent", mat="EQUIP_SS304"),
        *add_level_gauge_and_instrument(46870.0, 35600.0, 122400.0, 126300.0, (-1.0, 0.0), shell_r=2175.0),
        *add_caged_ladder_lod450(44620.0, 35000.0, 121900.0, 127700.0, (-1.0, 0.0)),
    ]
    add("TANK_ROOF_WATER", "高位水箱", "vessel", "tower", "4350x3466x4500 S30408", "EQUIP_SS304", (46870.0, 35600.0, 121900.0), wt_prims, _auto_nozzles_from_nwd(contacts.get("NWD_EQ_62", []), (46870.0, 35600.0), 121900.0, 126900.0), sheet="HY202609G-GY10106-10")

    # =========================================================================
    # ZONE 4: REUSED FRAME / FINISHED PRODUCT (利旧框架成品区)
    # =========================================================================
    # M10116 Rotary Cooler Drum (8.25 drawing: Ø2400x28000mm, tires Φ2810x250, gear Φ3080x290, ZSY355C-63 75kW)
    m16_nozs = _auto_nozzles_from_nwd(contacts.get("NWD_EQ_36", []), (74100.0, 21550.0), 800.0, 5500.0)
    add(
        "M10116",
        "冷却滚筒",
        "cooler",
        "reused_frame",
        "Ø2400x28000 2.5° 75kW ZSY355C-63",
        "EQUIP_SS304",
        (74100.0, 21550.0, 0.0),
        _add_rotary_drum(74100.0, 35550.0, 3420.0, 7550.0, 2200.0, 1200.0, mat="EQUIP_SS304", drive_side=-1.0, z_floor=0.0, tire_r=1405.0, tire_w=250.0, gear_r=1540.0, gear_w=290.0, roller_r=350.0, roller_w=300.0, tire_fracs=(0.24, 0.76), gear_frac=0.35),
        m16_nozs,
        sheet="HY202609G-GY10106-17",
    )

    # L10121 1# Product Bucket Elevator (8.4 PDF: NE150x26.4m left-drive 30kW inside shaft (75300, 7100) clearing LJ_PIT_S_W)
    add("L10121", "1#成品斗提机", "elevator", "reused_frame", "NE150*26.4m 左装 30kW 100t/h", "EQUIP_SS304", (75300.0, 7100.0, -3900.0), _add_bucket_elevator(75300.0, 7100.0, -3900.0, 22500.0, 1180.0, 940.0, motor_side_x=-1.0), sheet="HY202609G-GY10106-13")

    # M10117 1# Trommel Screen (8.12 drawing: Ø2.4x7m, 3000x7450x2938mm hood + smooth _rect_frustum hopper + ZSY224 22kW)
    add(
        "M10117",
        "1#滚筒筛",
        "screen",
        "reused_frame",
        "Ø2.4x7m 3.5° 22kW ZSY224 304",
        "EQUIP_SS304",
        (77100.0, 12003.0, 12500.0),
        _add_enclosed_drum_screen(77100.0, 12003.0, 12500.0, 7450.0, slope_deg=3.5, mirror_x=1.0),
        _auto_nozzles_from_nwd(contacts.get("NWD_EQ_40", []), (77100.0, 12003.0), 13000.0, 15500.0),
        sheet="HY202609G-GY10106-13",
    )

    # M10118A & M10118B 2# Trommel Screens (8.12 drawing: Ø2.4x9m, 3000x9450x2938mm hood, ZSY280 37kW, symmetric mirror per handwritten note)
    for scode, sname, sx, mir, nk in (("M10118A", "2#滚筒筛A", 75400.0, 1.0, "NWD_EQ_39"), ("M10118B", "2#滚筒筛B", 78750.0, -1.0, "NWD_EQ_44")):
        add(
            scode,
            sname,
            "screen",
            "reused_frame",
            "Ø2.4x9m 4° 37kW ZSY280 对称布置",
            "EQUIP_SS304",
            (sx, 17502.0, 7000.0),
            _add_enclosed_drum_screen(sx, 17502.0, 7000.0, 9450.0, slope_deg=4.0, mirror_x=mir),
            _auto_nozzles_from_nwd(contacts.get(nk, []), (sx, 17502.0), 7400.0, 9950.0),
            sheet="HY202609G-GY10106-13",
        )

    # L10122 2# Product Bucket Elevator (8.4 PDF: NE100x32.4m right-drive 30kW)
    add("L10122", "2#成品斗提机", "elevator", "reused_frame", "NE100*32.4m 右装 30kW 80t/h", "EQUIP_SS304", (77100.0, 24800.0, 0.0), _add_bucket_elevator(77100.0, 24800.0, 0.0, 32400.0, 980.0, 1350.0, motor_side_x=1.0), sheet="HY202609G-GY10106-16")

    # E10101 Mass-Flow Plate Cooler (8.19 Rev D B-C3138Z383: H=11662 [13500..25162], 3 plate modules + smooth _rect_frustum cone & hood + A3/B2/A2/A4 headers)
    e1_prims = [
        _rect_frustum(77100.0, 27500.0, 13500.0, 1098.0, 547.0, 77100.0, 27500.0, 14940.0, 1436.0, 1018.0, role="hopper", mat="EQUIP_SS304"),
        _box(77100.0, 27500.0, 13500.0, 1200.0, 687.0, 50.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(76300.0, 27500.0, 14200.0, 76600.0, 27500.0, 14200.0, 80.0, role="vent", mat="EQUIP_FLANGE"),
        # 3 stacked 2870mm plate-bank modules (14940..23550)
        _box(77100.0, 27500.0, 19245.0, 1586.0, 1258.0, 8610.0, role="body", mat="EQUIP_SS304"),
        *(_box(77100.0, 27500.0, 14940.0 + k * 2870.0, 1696.0, 1368.0, 75.0, role="collar", mat="EQUIP_FLANGE") for k in range(4)),
        # Hinged access door (C1) + tie-back lugs (Z1/Z2/Z3)
        _box(77910.0, 27500.0, 16400.0, 45.0, 1016.0, 1850.0, role="frame", mat="EQUIP_FRAME"),
        *(_box(77100.0, 26820.0, 16300.0 + k * 2870.0, 240.0, 140.0, 220.0, role="support", mat="EQUIP_FRAME") for k in range(3)),
        # Top 1512mm smooth 60deg _rect_frustum feed hood (23550..25062) + Φ406 A1 inlet & Φ325 B1 vent
        _rect_frustum(77100.0, 27500.0, 23550.0, 1586.0, 1258.0, 77100.0, 27500.0, 25062.0, 420.0, 420.0, role="head", mat="EQUIP_SS304"),
        _cyl(77100.0, 27500.0, 25062.0, 77100.0, 27500.0, 25280.0, 203.0, role="inlet", mat="EQUIP_FLANGE"),
        _cyl(77550.0, 27500.0, 24800.0, 77550.0, 27500.0, 25200.0, 162.5, role="vent", mat="EQUIP_FLANGE"),
        # External DN100 cooling water vertical headers (A3/B2) & 45deg purge air headers (A2/A4)
        _cyl(76140.0, 27150.0, 15100.0, 76140.0, 27150.0, 23400.0, 85.0, role="header", mat="EQUIP_FLANGE"),
        _cyl(76140.0, 27850.0, 15100.0, 76140.0, 27850.0, 23400.0, 85.0, role="header", mat="EQUIP_FLANGE"),
        *(_cyl(76140.0, 27150.0, 15800.0 + k * 1450.0, 76310.0, 27150.0, 15800.0 + k * 1450.0, 55.0, role="header", mat="EQUIP_SS304") for k in range(6)),
        *(_cyl(76140.0, 27850.0, 15800.0 + k * 1450.0, 76310.0, 27850.0, 15800.0 + k * 1450.0, 55.0, role="header", mat="EQUIP_SS304") for k in range(6)),
        *add_plate_cooler_manifolds(77100.0, 27500.0, 14940.0, 23550.0, 1586.0, 1258.0),
    ]
    add("E10101", "粉体流冷却器", "cooler", "reused_frame", "B-C3138Z383 100t/h 15.4m3 H=11662 316L", "EQUIP_SS304", (77100.0, 27500.0, 18300.0), e1_prims, _auto_nozzles_from_nwd(contacts.get("NWD_EQ_41", []), (77100.0, 27500.0), 13500.0, 25280.0), sheet="HY202609G-GY10106-14")

    # C10105 Mass-Flow Fan & Dehumidifier Skid @ EL +18.300m (NWD_EQ_48)
    add("C10105", "粉体流风机", "fan", "reused_frame", "2500m3/h 20kPa 5.5kW+除湿机", "EQUIP_SS304", (76700.0, 31300.0, 18300.0), _add_centrifugal_fan(76700.0, 31300.0, 18300.0, 800.0, 1400.0, 1520.0, discharge_up=False), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_48", []), (76700.0, 31300.0), 18300.0, 19820.0), sheet="HY202609G-GY10106-14")

    # W10115 Finished Product Weigh Belt (WT-10115 per 8.18 PDF: 8438x1290, 7500 centers, B=1000, dual load-cell bridges)
    w15_prims = _conveyor_run(77100.0, 26830.0, 12960.0, 77100.0, 34330.0, 12960.0, 1000.0, 440.0, kind="belt") + [
        *(_box(77100.0 + sx_l, 26830.0 + sy_l, 12720.0, 110.0, 110.0, 440.0, role="support", mat="EQUIP_FRAME") for sx_l in (-520.0, 520.0) for sy_l in (400.0, 2200.0, 4900.0, 6900.0)),
        # Two suspended weigh-bridge load-cell stations (两组称重装置)
        _box(77100.0, 29450.0, 12800.0, 1290.0, 280.0, 180.0, role="scale", mat="RAILING_STEEL"),
        _box(77100.0, 32150.0, 12800.0, 1290.0, 280.0, 180.0, role="scale", mat="RAILING_STEEL"),
        _box(77100.0, 34250.0, 13260.0, 1080.0, 680.0, 560.0, role="hood", mat="EQUIP_SS304"),
        _box(76420.0, 30580.0, 13180.0, 180.0, 460.0, 540.0, role="cabinet", mat="EQUIP_CS_VESSEL"),
    ]
    add("W10115", "成品计量皮带", "weigh_feeder", "reused_frame", "WT-10115 B=1000 L=8438 10~80t/h 4kW", "EQUIP_CONVEYOR", (77100.0, 30580.0, 12500.0), w15_prims, _auto_nozzles_from_nwd(contacts.get("NWD_EQ_42", []), (77100.0, 30580.0), 12500.0, 13400.0), sheet="HY202609G-GY10106-13")

    # M10119 Planar Gyratory Screen (WFBS-H-2050 per 8.12 drawing: 6960x3355x2011 wire-rope portal suspension)
    add("M10119", "成品筛", "screen", "reused_frame", "WFBS-H-2050 2000x5000 5° 15kW 80t/h", "EQUIP_SS304", (77100.0, 30580.0, 7000.0), _add_gyratory_screen(77100.0, 30580.0, 7000.0), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_43", []), (77100.0, 30580.0), 7000.0, 9011.0), sheet="HY202609G-GY10106-13")

    # W10116 Powder Loss-in-Weight Feeder (8.19 WT-10116 per 3D PDF) + A10105 Hoist + L10124 Powder Screw (5-PDF p1 Φ133x4500 w/ 500x500 _rect_frustum hopper)
    add("W10116", "扑粉失重秤", "weigh_feeder", "reused_frame", "WT-10116 0.6t/h JC-LVD-200 1.5kW 304", "EQUIP_SS304", (79100.0, 32600.0, 7000.0), _add_loss_in_weight_feeder(79100.0, 32600.0, 7000.0, scale_h=0.92), sheet="HY202609G-GY10106-13")

    a05_prims = [
        _box(79100.0, 32600.0, 11960.0, 220.0, 2600.0, 40.0, role="rail", mat="EQUIP_FRAME"),
        _box(79100.0, 32600.0, 11850.0, 40.0, 2600.0, 180.0, role="rail", mat="EQUIP_FRAME"),
        _box(79100.0, 32600.0, 11740.0, 220.0, 2600.0, 40.0, role="rail", mat="EQUIP_FRAME"),
        _box(79100.0, 32600.0, 11640.0, 420.0, 560.0, 160.0, role="trolley", mat="EQUIP_FRAME"),
        _cyl(79100.0, 32300.0, 11420.0, 79100.0, 32820.0, 11420.0, 185.0, role="body", mat="EQUIP_HOIST"),
        _cyl(79100.0, 32820.0, 11420.0, 79100.0, 33180.0, 11420.0, 155.0, role="motor", mat="EQUIP_MOTOR"),
        _cyl(79100.0, 32550.0, 10850.0, 79100.0, 32550.0, 11260.0, 28.0, role="cable", mat="EQUIP_FLANGE"),
        _box(79100.0, 32550.0, 10720.0, 180.0, 210.0, 220.0, role="hook", mat="RAILING_STEEL"),
    ]
    add("A10105", "扑粉电动葫芦", "hoist", "reused_frame", "2t H=16m 3kW", "EQUIP_HOIST", (79100.0, 32600.0, 11600.0), a05_prims, sheet="HY202609G-GY10106-16")

    l24_prims = _conveyor_run(79100.0, 32600.0, 5600.0, 77550.0, 36400.0, 4300.0, 180.0, 180.0, kind="screw", with_rollers=False) + [
        _rect_frustum(79000.0, 32850.0, 5620.0, 180.0, 180.0, 79000.0, 32850.0, 6170.0, 500.0, 500.0, role="hopper", mat="EQUIP_SS304"),
    ]
    add("L10124", "扑粉螺旋", "conveyor", "reused_frame", "Ø133x4500 500x500斗 1.5kW变频", "EQUIP_SS304", (78400.0, 34200.0, 4900.0), l24_prims, sheet="HY202609G-GY10106-16")

    m21_prims = [
        _box(79500.0, 38100.0, 90.0, 1680.0, 1360.0, 180.0, role="support", mat="EQUIP_FRAME"),
        _cyl(79800.0, 37800.0, 180.0, 79800.0, 37800.0, 1580.0, 530.0, role="body", mat="EQUIP_CS_VESSEL"),
        _cyl(79800.0, 37800.0, 1580.0, 79800.0, 37800.0, 1650.0, 565.0, role="collar", mat="EQUIP_FLANGE"),
        _cyl(79800.0, 37800.0, 1650.0, 79800.0, 37800.0, 1960.0, 125.0, role="motor", mat="EQUIP_MOTOR"),
        _cyl(79220.0, 37800.0, 420.0, 79220.0, 37800.0, 1460.0, 34.0, role="instrument", mat="EQUIP_HOIST"),
        _box(79180.0, 38450.0, 620.0, 520.0, 260.0, 880.0, role="cabinet", mat="EQUIP_SS304"),
        *_add_pump(78950.0, 38050.0, 180.0, 620.0, 240.0, 280.0, orient_x=False, mat="EQUIP_SS304"),
    ]
    add("M10121", "包裹油装置", "dosing", "reused_frame", "喷油量150L/h 含油槽油泵", "EQUIP_CS_VESSEL", (79800.0, 37800.0, 0.0), m21_prims, sheet="HY202609G-GY10106-12")

    # M10120 Coating Drum (8.25 drawing: Ø2200x10500+1500, tires Φ2500x200, gear Φ2760x220, ZSY250C-22.4 30kW)
    add(
        "M10120",
        "包膜机",
        "coater",
        "reused_frame",
        "Ø2200x10500+1500 2.5° 30kW ZSY250C-22.4",
        "EQUIP_SS304",
        (77550.0, 37008.0, 0.0),
        _add_rotary_drum(77550.0, 31000.0, 3950.0, 43000.0, 3426.0, 1100.0, mat="EQUIP_SS304", drive_side=1.0, z_floor=0.0, tire_r=1250.0, tire_w=200.0, gear_r=1380.0, gear_w=220.0, roller_r=300.0, roller_w=240.0, tire_fracs=(0.18, 0.75), gear_frac=0.32, end_collar_len=1450.0),
        _auto_nozzles_from_nwd(contacts.get("NWD_EQ_37", []), (77550.0, 37008.0), 2276.0, 5102.0),
        sheet="HY202609G-GY10106-12",
    )

    # L10125 1# Return Scraper (8.4 PDF: MS40x20.5m right-drive 15kW)
    add("L10125", "1#返料刮板", "conveyor", "reused_frame", "MS40x20.5m 右装 15kW 40t/h", "EQUIP_CONVEYOR", (80300.0, 24250.0, 600.0), _conveyor_run(80300.0, 14000.0, 400.0, 80300.0, 34500.0, 1150.0, 480.0, 420.0, kind="scraper", drive_pos="side_right"), sheet="HY202609G-GY10106-16")

    # L10123 3# Product Bucket Elevator (8.4 PDF: NE100x28.4m right-drive 30kW)
    add("L10123", "3#成品斗提机", "elevator", "reused_frame", "NE100*28.4m 右装 30kW 80t/h", "EQUIP_SS304", (76600.0, 44800.0, -2600.0), _add_bucket_elevator(76600.0, 44800.0, -2600.0, 25500.0, 1400.0, 900.0, motor_side_x=1.0), sheet="HY202609G-GY10106-16")

    # L10129A, L10129B Product Distribution Belts @ EL +18.300m -> V10115A/B/C
    add("L10129A", "成品皮带A", "conveyor", "reused_frame", "TD75-1000 L=4000mm 11kW", "EQUIP_CONVEYOR", (74900.0, 43700.0, 19200.0), _conveyor_run(76600.0, 44800.0, 19400.0, 73300.0, 42700.0, 19400.0, 900.0, 450.0, kind="belt"), sheet="HY202609G-GY10106-14")
    add("L10129B", "成品皮带B", "conveyor", "reused_frame", "TD75-1000 L=4000mm 11kW", "EQUIP_CONVEYOR", (78400.0, 45200.0, 19200.0), _conveyor_run(76700.0, 48000.0, 19400.0, 80100.0, 42700.0, 19400.0, 900.0, 450.0, kind="belt"), sheet="HY202609G-GY10106-14")

    # V10115A, V10115B, V10115C Finished Product Bins (DWG 3rd Ed: 2600x2600 straight 3500 + 3500 smooth _rect_frustum cone to 280x680 slot,
    # 5 stiffening angle rings 2816, 8 ear brackets 3170 @ +18.3m, top cover A/M/L/N2 nozzles, cone thermowell N1)
    for bcode, bname, bx, by, nk in (
        ("V10115A", "成品料仓A", 73300.0, 42700.0, "NWD_EQ_47"),
        ("V10115B", "成品料仓B", 76700.0, 48000.0, "NWD_EQ_49"),
        ("V10115C", "成品料仓C", 80100.0, 42700.0, "NWD_EQ_51"),
    ):
        vp = [
            # 8 ear support brackets (3170 span) seated at Z=18650 (750mm below cover @ 19400) on +18.3m framing
            *(_box(bx + ex_e, by + sy_e, 18650.0, 285.0, 190.0, 280.0, role="support", mat="EQUIP_FRAME") for ex_e in (-1460.0, 1460.0) for sy_e in (-680.0, 680.0)),
            *(_box(bx + sx_e, by + ey_e, 18650.0, 190.0, 285.0, 280.0, role="support", mat="EQUIP_FRAME") for sx_e in (-680.0, 680.0) for ey_e in (-1460.0, 1460.0)),
            # Straight 2600x2600x3500 body (15900..19400) + 4 straight stiffening angle rings (2816x2816)
            _box(bx, by, 17650.0, 2600.0, 2600.0, 3500.0, role="body", mat="EQUIP_SS304"),
            _box(bx, by, 19380.0, 2816.0, 2816.0, 65.0, role="collar", mat="EQUIP_FLANGE"),
            _box(bx, by, 17650.0, 2816.0, 2816.0, 65.0, role="collar", mat="EQUIP_FRAME"),
            _box(bx, by, 16400.0, 2816.0, 2816.0, 65.0, role="collar", mat="EQUIP_FRAME"),
            _box(bx, by, 15900.0, 2816.0, 2816.0, 65.0, role="collar", mat="EQUIP_FRAME"),
            # Smooth 3500mm _rect_frustum cone (15900 -> 12400) tapering to 280x680 rectangular discharge slot (aligned inside 800x1400 slab hole)
            _rect_frustum(bx, by, 12400.0, 280.0, 680.0, bx, by, 15900.0, 2600.0, 2600.0, role="hopper", mat="EQUIP_SS304"),
            _box(bx, by, 14900.0, 2100.0, 2240.0, 60.0, role="collar", mat="EQUIP_FRAME"),
            _box(bx, by, 13900.0, 1450.0, 1690.0, 60.0, role="collar", mat="EQUIP_FRAME"),
            # Cone thermometer stub N1 + bottom bolted flange B (340x740) + chute
            _cyl(bx - 680.0, by, 13900.0, bx - 880.0, by, 13900.0, 45.0, role="instrument", mat="EQUIP_FLANGE"),
            _box(bx, by, 12365.0, 340.0, 740.0, 65.0, role="valve", mat="EQUIP_FLANGE"),
            _box(bx, by, 12050.0, 280.0, 680.0, 560.0, role="chute", mat="EQUIP_SS304"),
            # Top cover nozzles: A (500x500 -> 600 flange), M (DN500 manhole), L (DN100 level), N2 (DN300 dust)
            _box(bx + 800.0, by, 19500.0, 500.0, 500.0, 200.0, role="inlet", mat="EQUIP_SS304"),
            _box(bx + 800.0, by, 19585.0, 600.0, 600.0, 40.0, role="collar", mat="EQUIP_FLANGE"),
            *add_bolted_manhole(bx - 800.0, by, 19400.0, (0.0, 0.0, 1.0), radius=250.0, neck_len=190.0, mat="EQUIP_SS304"),
            _cyl(bx, by, 19400.0, bx, by, 19610.0, 65.0, role="instrument", mat="EQUIP_COPPER"),
            _box(bx - 1340.0, by + 600.0, 17400.0, 140.0, 260.0, 320.0, role="cabinet", mat="EQUIP_CABINET"),
            _cyl(bx, by - 800.0, 19400.0, bx, by - 800.0, 19610.0, 175.0, role="vent", mat="EQUIP_FLANGE"),
        ]
        add(bcode, bname, "hopper", "reused_frame", "2600x2600x7208 33m3 S30408+Q235B", "EQUIP_SS304", (bx, by, 15550.0), vp, _auto_nozzles_from_nwd(contacts.get(nk, []), (bx, by), 15550.0, 19550.0), sheet="HY202609G-V10115")

    # W10117A, W10117B, W10117C Auto-Packaging Servo Scales + Bag-Sewing Conveyor + 4-Axis Palletizer Robot Lines @ EL +7.000m
    for pcode, pname, px, py in (
        ("W10117A", "A线自动包装机(伺服秤)", 73300.0, 44500.0),
        ("W10117B", "B线自动包装机(伺服秤)", 76700.0, 49800.0),
        ("W10117C", "C线自动包装机(伺服秤)", 80100.0, 44500.0),
    ):
        sy_s = py - 1800.0
        ry_p = py + 6100.0
        pp: list[EquipmentPrimitive] = [
            _box(px - 680.0, sy_s - 500.0, 8450.0, 110.0, 110.0, 2900.0, role="scale", mat="EQUIP_FRAME"),
            _box(px + 680.0, sy_s - 500.0, 8450.0, 110.0, 110.0, 2900.0, role="scale", mat="EQUIP_FRAME"),
            _box(px - 680.0, sy_s + 500.0, 8450.0, 110.0, 110.0, 2900.0, role="scale", mat="EQUIP_FRAME"),
            _box(px + 680.0, sy_s + 500.0, 8450.0, 110.0, 110.0, 2900.0, role="scale", mat="EQUIP_FRAME"),
            _rect_frustum(px, sy_s, 9120.0, 520.0, 520.0, px, sy_s, 9880.0, 1180.0, 920.0, role="hopper", mat="EQUIP_SS304"),
            _box(px, sy_s, 8450.0, 1340.0, 980.0, 1340.0, role="scale", mat="EQUIP_SS304"),
            _box(px + 720.0, sy_s, 8150.0, 220.0, 680.0, 1150.0, role="cabinet", mat="EQUIP_CS_VESSEL"),
            _cyl(px, sy_s, 7560.0, px, sy_s, 7820.0, 220.0, role="collar", mat="EQUIP_FLANGE"),
            _box(px - 460.0, py + 1800.0, 7380.0, 90.0, 7000.0, 760.0, role="conveyor", mat="EQUIP_FRAME"),
            _box(px + 460.0, py + 1800.0, 7380.0, 90.0, 7000.0, 760.0, role="conveyor", mat="EQUIP_FRAME"),
            _box(px, py + 1800.0, 7720.0, 860.0, 7200.0, 160.0, role="conveyor", mat="EQUIP_CONVEYOR"),
            _box(px + 560.0, py + 600.0, 8050.0, 260.0, 420.0, 2100.0, role="sewing_head", mat="EQUIP_CRUSHER"),
            _box(px + 220.0, py + 600.0, 8650.0, 680.0, 360.0, 320.0, role="sewing_head", mat="EQUIP_CRUSHER"),
            _box(px, py + 2400.0, 8120.0, 1080.0, 380.0, 760.0, role="detector", mat="EQUIP_CS_VESSEL"),
            *(_box(px, py + k * 1400.0, 7880.0, 520.0, 760.0, 160.0, role="bag", mat="EQUIP_SS304") for k in (0, 2, 3)),
            _cyl(px - 650.0, ry_p, 7000.0, px - 650.0, ry_p, 7620.0, 340.0, role="palletizer", mat="EQUIP_FRAME"),
            _cyl(px - 650.0, ry_p, 7620.0, px - 650.0, ry_p, 8180.0, 280.0, role="palletizer", mat="EQUIP_HOIST"),
            _box(px - 520.0, ry_p, 8820.0, 260.0, 280.0, 1280.0, role="palletizer", mat="EQUIP_HOIST", pitch_deg=22.0),
            _box(px - 50.0, ry_p, 9450.0, 1180.0, 240.0, 240.0, role="palletizer", mat="EQUIP_HOIST", pitch_deg=8.0),
            _cyl(px + 520.0, ry_p, 8750.0, px + 520.0, ry_p, 9400.0, 125.0, role="palletizer", mat="EQUIP_FRAME"),
            _box(px + 520.0, ry_p, 8580.0, 620.0, 760.0, 220.0, role="palletizer", mat="EQUIP_FRAME"),
            _box(px + 550.0, ry_p, 7080.0, 1250.0, 1150.0, 160.0, role="pallet", mat="EQUIP_FRAME"),
            _box(px + 550.0, ry_p, 7620.0, 1120.0, 1020.0, 920.0, role="pallet", mat="EQUIP_CS_VESSEL"),
            *(_cyl(px + fx_r, ry_p + fy_r, 7000.0, px + fx_r, ry_p + fy_r, 8250.0, 42.0, role="rail", mat="RAILING_STEEL") for fx_r in (-1120.0, 1240.0) for fy_r in (-1150.0, 1150.0)),
            _cyl(px - 1120.0, ry_p - 1150.0, 8220.0, px - 1120.0, ry_p + 1150.0, 8220.0, 32.0, role="rail", mat="RAILING_STEEL"),
            _cyl(px + 1240.0, ry_p - 1150.0, 8220.0, px + 1240.0, ry_p + 1150.0, 8220.0, 32.0, role="rail", mat="RAILING_STEEL"),
        ]
        add(pcode, pname, "packaging", "reused_frame", "CJD50 900bags/h 13kW+4kW+30kW", "EQUIP_SS304", (px, py, 7000.0), pp, sheet="HY202609G-GY10106-13")

    # T10102 Closed Cooling Tower (FHCS-3726C per 8.12 drawing: 4100x2600x3900 = 3750 body + 350 pump bay, DN150 A/B flanges per handwritten note)
    t2_prims = [
        _box(77900.0, 53000.0, 18620.0, 3750.0, 2600.0, 640.0, role="support", mat="EQUIP_FRAME"),
        *(_box(77900.0, 51680.0, 19060.0 + k * 145.0, 3520.0, 80.0, 75.0, role="louver", mat="EQUIP_FLANGE") for k in range(4)),
        *(_box(77900.0, 54320.0, 19060.0 + k * 145.0, 3520.0, 80.0, 75.0, role="louver", mat="EQUIP_FLANGE") for k in range(4)),
        _box(77900.0, 53000.0, 20650.0, 3750.0, 2600.0, 2900.0, role="body", mat="EQUIP_CS_VESSEL"),
        # 350mm side spray-pump & DN150 manifold bay (total X span 4100mm)
        _box(75850.0, 53000.0, 19450.0, 350.0, 2200.0, 2300.0, role="support", mat="EQUIP_FRAME"),
        _cyl(75760.0, 52650.0, 18500.0, 75760.0, 52650.0, 21700.0, 85.0, role="header", mat="PIPE_WATER"),
        _cyl(75760.0, 53350.0, 18500.0, 75760.0, 53350.0, 21700.0, 85.0, role="header", mat="PIPE_WATER"),
        *add_handwheel_valve(75760.0, 52650.0, 19800.0, (0.0, 0.0, 1.0), 150.0, role="valve"),
        *add_handwheel_valve(75760.0, 53350.0, 19800.0, (0.0, 0.0, 1.0), 150.0, role="valve"),
        *add_caged_ladder_lod450(79850.0, 53000.0, 18300.0, 22300.0, (1.0, 0.0)),
        _cyl(75720.0, 52650.0, 18620.0, 75860.0, 53100.0, 18620.0, 175.0, role="motor", mat="EQUIP_MOTOR"),
        _box(77000.0, 51680.0, 20650.0, 640.0, 60.0, 880.0, role="frame", mat="EQUIP_CABINET"),
        _box(78800.0, 51680.0, 20650.0, 640.0, 60.0, 880.0, role="frame", mat="EQUIP_CABINET"),
        # Twin flush circular axial fan shrouds (5.5kW x 2) + yellow guard rings + blades
        _cyl(76950.0, 53000.0, 22060.0, 76950.0, 53000.0, 22220.0, 780.0, role="fan_shroud", mat="EQUIP_FRP"),
        _cyl(78850.0, 53000.0, 22060.0, 78850.0, 53000.0, 22220.0, 780.0, role="fan_shroud", mat="EQUIP_FRP"),
        _cyl(76950.0, 53000.0, 22190.0, 76950.0, 53000.0, 22260.0, 805.0, role="guard", mat="EQUIP_SAFETY"),
        _cyl(78850.0, 53000.0, 22190.0, 78850.0, 53000.0, 22260.0, 805.0, role="guard", mat="EQUIP_SAFETY"),
        _cyl(76950.0, 53000.0, 21800.0, 76950.0, 53000.0, 22150.0, 190.0, role="motor", mat="EQUIP_MOTOR"),
        _cyl(78850.0, 53000.0, 21800.0, 78850.0, 53000.0, 22150.0, 190.0, role="motor", mat="EQUIP_MOTOR"),
        _box(76950.0, 53000.0, 22080.0, 1420.0, 180.0, 50.0, role="impeller", mat="EQUIP_SS304", yaw_deg=15.0),
        _box(76950.0, 53000.0, 22080.0, 180.0, 1420.0, 50.0, role="impeller", mat="EQUIP_SS304", yaw_deg=15.0),
        _box(78850.0, 53000.0, 22080.0, 1420.0, 180.0, 50.0, role="impeller", mat="EQUIP_SS304", yaw_deg=15.0),
        _box(78850.0, 53000.0, 22080.0, 180.0, 1420.0, 50.0, role="impeller", mat="EQUIP_SS304", yaw_deg=15.0),
    ]
    add("T10102", "蒸发冷", "cooler", "reused_frame", "FHCS-3726C 4100x2600x3900 DN150 22.2kW", "EQUIP_CS_VESSEL", (77725.0, 53000.0, 18300.0), t2_prims, _auto_nozzles_from_nwd(contacts.get("NWD_EQ_50", []), (77725.0, 53000.0), 18300.0, 22200.0), sheet="HY202609G-GY10106-14")

    add("P10102A", "1#循环水泵", "pump", "reused_frame", "150m3/h H=45m 15kW", "EQUIP_SS304", (72500.0, 53805.0, 18300.0), _add_pump(72500.0, 53805.0, 18300.0, 1200.0, 400.0, 525.0, orient_x=True), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_46", []), (72500.0, 53805.0), 18300.0, 18825.0), sheet="HY202609G-GY10106-14")
    add("P10102B", "2#循环水泵", "pump", "reused_frame", "150m3/h H=45m 15kW", "EQUIP_SS304", (72500.0, 52000.0, 18300.0), _add_pump(72500.0, 52000.0, 18300.0, 1200.0, 400.0, 525.0, orient_x=True), _auto_nozzles_from_nwd(contacts.get("NWD_EQ_45", []), (72500.0, 52000.0), 18300.0, 18825.0), sheet="HY202609G-GY10106-14")

    return eqs
