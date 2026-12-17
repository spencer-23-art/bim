from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from bim_ai_studio.pipeline.mech_details import (
    _box,
    _cyl,
    _p3,
    _rect_frustum,
    add_handwheel_valve,
    add_slide_gate_and_flex,
    pipe_sweep,
)
from bim_ai_studio.schema.models import EquipmentElement, EquipmentNozzle, EquipmentPrimitive, compute_payload_hash

_TIEIN_DATA_PATH = Path(__file__).resolve().parent / "data" / "nwd_pipe_tieins_v2.json"
_SKIP_SHELL_ROLES = frozenset(
    {
        "rail",
        "ladder",
        "support",
        "guard",
        "bolt",
        "tiein_pipe",
        "instrument",
        "valve",
        "manhole",
        "flex_sleeve",
        "truss",
        "cable_tray",
        "arm_upper",
        "arm_lower",
        "chute",
        "pulse_jet",
        "manifold",
    }
)

# 13 GY10117 ductwork special transitions modeled cleanly as CadQuery BREP solids in pipe_connectors.py
_GY10117_BREP_HANDLED: frozenset[tuple[str, str]] = frozenset(
    {
        ("D10101", "TG-10115"),
        ("D10101", "TG-10116"),
        ("D10102", "TG-10120"),
        ("D10102", "TG-10121"),
        ("D10103", "TG-10132"),
        ("D10103", "TG-10133"),
        ("C10101", "TG-10116"),
        ("C10101", "WG-10101"),
        ("C10102", "TG-10121"),
        ("C10102", "WG-10102"),
        ("C10104", "TG-10133"),
        ("C10104", "WG-10104"),
        ("C10105", "CCA-10102"),
    }
)


def _pipe_material(pipe: str) -> str:
    up = pipe.upper()
    if up.startswith(("S05-", "S10-", "SC05-", "SC10-")):
        return "PIPE_STEAM"
    if up.startswith(("CWS-", "CWR-", "DW-", "WW-", "SW-")):
        return "PIPE_WATER"
    if up.startswith(("CA-", "IA-", "CCA-")):
        return "PIPE_AIR"
    if up.startswith("HA-"):
        return "PIPE_GAS"
    if up.startswith("UM-"):
        return "PIPE_ACID"
    return "EQUIP_SS304"


def _prim_aabb(p: EquipmentPrimitive) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    if p.shape == "box" and p.center_mm is not None:
        hx = 0.5 * (p.size_x_mm or 100.0)
        hy = 0.5 * (p.size_y_mm or 100.0)
        hz = 0.5 * (p.size_z_mm or 100.0)
        yaw = math.radians(p.yaw_deg or 0.0)
        pitch = math.radians(p.pitch_deg or 0.0)
        cyw, syw = abs(math.cos(yaw)), abs(math.sin(yaw))
        cp, sp = abs(math.cos(pitch)), abs(math.sin(pitch))
        rx = cyw * (hx * cp + hz * sp) + syw * hy
        ry = syw * (hx * cp + hz * sp) + cyw * hy
        rz = hx * sp + hz * cp
        cx, cy, cz = p.center_mm.x_mm, p.center_mm.y_mm, p.center_mm.z_mm
        return (cx - rx, cy - ry, cz - rz), (cx + rx, cy + ry, cz + rz)
    if p.shape in ("cylinder", "frustum") and p.start_mm is not None and p.end_mm is not None:
        a, b = p.start_mm, p.end_mm
        dv = (b.x_mm - a.x_mm, b.y_mm - a.y_mm, b.z_mm - a.z_mm)
        alen = math.sqrt(dv[0] * dv[0] + dv[1] * dv[1] + dv[2] * dv[2]) or 1.0
        u = (dv[0] / alen, dv[1] / alen, dv[2] / alen)
        r0 = p.radius_mm or 50.0
        r1 = p.radius_end_mm if (p.shape == "frustum" and p.radius_end_mm is not None) else r0
        ext = [math.sqrt(max(0.0, 1.0 - u[d] * u[d])) for d in range(3)]
        return (
            (min(a.x_mm - r0 * ext[0], b.x_mm - r1 * ext[0]), min(a.y_mm - r0 * ext[1], b.y_mm - r1 * ext[1]), min(a.z_mm - r0 * ext[2], b.z_mm - r1 * ext[2])),
            (max(a.x_mm + r0 * ext[0], b.x_mm + r1 * ext[0]), max(a.y_mm + r0 * ext[1], b.y_mm + r1 * ext[1]), max(a.z_mm + r0 * ext[2], b.z_mm + r1 * ext[2])),
        )
    if p.shape == "rect_frustum" and p.start_mm is not None and p.end_mm is not None:
        a, b = p.start_mm, p.end_mm
        bx, by = 0.5 * (p.size_x_mm or 100.0), 0.5 * (p.size_y_mm or 100.0)
        tx, ty = 0.5 * (p.top_size_x_mm or bx * 2), 0.5 * (p.top_size_y_mm or by * 2)
        return (
            (min(a.x_mm - bx, b.x_mm - tx), min(a.y_mm - by, b.y_mm - ty), min(a.z_mm, b.z_mm)),
            (max(a.x_mm + bx, b.x_mm + tx), max(a.y_mm + by, b.y_mm + ty), max(a.z_mm, b.z_mm)),
        )
    if p.shape == "dome" and p.center_mm is not None:
        r = p.radius_mm or 100.0
        h = p.height_mm or 100.0
        c = p.center_mm
        z0, z1 = (c.z_mm, c.z_mm + h) if (p.axis_z or 1.0) >= 0 else (c.z_mm - h, c.z_mm)
        return (c.x_mm - r, c.y_mm - r, z0), (c.x_mm + r, c.y_mm + r, z1)
    if p.shape == "prism_extrusion" and len(p.base_points_mm) >= 3 and p.z_bottom_mm is not None and p.z_top_mm is not None:
        xs = [pt.x_mm for pt in p.base_points_mm]
        ys = [pt.y_mm for pt in p.base_points_mm]
        return (min(xs), min(ys), p.z_bottom_mm), (max(xs), max(ys), p.z_top_mm)
    return None


def _clamp_to_box(pt: tuple[float, float, float], b0: tuple[float, float, float], b1: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        max(b0[0], min(b1[0], pt[0])),
        max(b0[1], min(b1[1], pt[1])),
        max(b0[2], min(b1[2], pt[2])),
    )


def _pt_in_poly(x: float, y: float, pts: list[Any]) -> bool:
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i].x_mm, pts[i].y_mm
        x2, y2 = pts[(i + 1) % n].x_mm, pts[(i + 1) % n].y_mm
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1):
            inside = not inside
    return inside


def _slab_solid_at(slab: Any, x: float, y: float) -> bool:
    if not _pt_in_poly(x, y, slab.boundary_mm):
        return False
    for hole in slab.opening_loops_mm:
        if _pt_in_poly(x, y, hole):
            return False
    return True


class _ObstacleChecker:
    def __init__(self, slabs: list[Any], columns: list[Any], walls: list[Any], elev: dict[str, float]) -> None:
        self.cols: list[tuple[float, float, float, float, float, float]] = []
        for col in columns:
            bz = elev[col.base_level] + col.base_offset_mm
            tz = elev[col.top_level] + col.top_offset_mm
            rot = math.radians(col.rotation_deg or 0.0)
            hw0 = 0.5 * (col.section.width_mm or 400.0)
            hd0 = 0.5 * (col.section.depth_mm or 400.0)
            hx = abs(math.cos(rot)) * hw0 + abs(math.sin(rot)) * hd0
            hy = abs(math.sin(rot)) * hw0 + abs(math.cos(rot)) * hd0
            cx, cy = col.center_mm.x_mm, col.center_mm.y_mm
            self.cols.append((cx - hx, cy - hy, bz, cx + hx, cy + hy, tz))

        self.walls: list[tuple[Any, float, float, float, float, float, float, float, float]] = []
        for w in walls:
            if w.arc_mid_mm is not None:
                continue
            wbz = elev[w.base_level] + w.base_offset_mm
            wtz = elev[w.top_level] + w.top_offset_mm if w.top_level else wbz + 3000.0
            sx, sy = w.start_mm.x_mm, w.start_mm.y_mm
            ex, ey = w.end_mm.x_mm, w.end_mm.y_mm
            wlen = math.hypot(ex - sx, ey - sy)
            if wlen < 10.0:
                continue
            ht = 0.5 * w.thickness_mm
            self.walls.append((w, wbz, wtz, sx, sy, ex, ey, wlen, ht))

        self.slabs: list[tuple[Any, float, float]] = []
        for s in slabs:
            if s.conical_slope_drop_mm or s.slope_ratio:
                continue
            z_top = elev[s.reference_level] + s.z_offset_mm
            z_bot = z_top - s.thickness_mm
            self.slabs.append((s, z_bot, z_top))

    def hits(self, pts: list[tuple[float, float, float]], r_mm: float) -> bool:
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            # Check endpoints + midpoint + 5 samples against solid structural members
            for k in range(5):
                t = k / 4.0
                px = a[0] + (b[0] - a[0]) * t
                py = a[1] + (b[1] - a[1]) * t
                pz = a[2] + (b[2] - a[2]) * t
                for x0, y0, z0, x1, y1, z1 in self.cols:
                    if z0 + 50.0 < pz + r_mm and pz - r_mm < z1 - 50.0:
                        if x0 + 50.0 < px + r_mm and px - r_mm < x1 - 50.0 and y0 + 50.0 < py + r_mm and py - r_mm < y1 - 50.0:
                            return True
                for w, wbz, wtz, sx, sy, ex, ey, wlen, ht in self.walls:
                    if pz + r_mm <= wbz + 60.0 or pz - r_mm >= wtz - 60.0:
                        continue
                    ux, uy = (ex - sx) / wlen, (ey - sy) / wlen
                    nx, ny = -uy, ux
                    along = (px - sx) * ux + (py - sy) * uy
                    perp = abs((px - sx) * nx + (py - sy) * ny)
                    if along + r_mm < 60.0 or along - r_mm > wlen - 60.0 or perp > ht + r_mm - 60.0:
                        continue
                    in_op = any(
                        (op.offset_from_start_mm - 60.0 <= along <= op.offset_from_start_mm + op.width_mm + 60.0)
                        and (wbz + op.sill_height_mm - 60.0 <= pz <= wbz + op.sill_height_mm + op.height_mm + 60.0)
                        for op in (w.openings or [])
                    )
                    if not in_op:
                        return True
            # Check slab through-penetration for the segment span
            zmn, zmx = min(a[2], b[2]) - r_mm, max(a[2], b[2]) + r_mm
            for s, z_bot, z_top in self.slabs:
                if zmn < z_bot - 60.0 and zmx > z_top + 60.0:
                    # Point where segment crosses mid-slab plane
                    if abs(b[2] - a[2]) > 5.0:
                        zm = 0.5 * (z_bot + z_top)
                        frac = max(0.0, min(1.0, (zm - a[2]) / (b[2] - a[2])))
                        cx_m = a[0] + (b[0] - a[0]) * frac
                        cy_m = a[1] + (b[1] - a[1]) * frac
                        if _slab_solid_at(s, cx_m, cy_m):
                            return True
        return False


def attach_zero_gap_nwd_tieins(
    equipments: list[EquipmentElement],
    slabs: list[Any],
    columns: list[Any],
    walls: list[Any],
    elev: dict[str, float],
) -> dict[str, int]:
    """Replace 200mm hardcoded N* stubs with calibrated NWD tie-ins + swept elbow bridges (0mm gap)."""
    if not _TIEIN_DATA_PATH.exists():
        return {"tieins_total": 0, "swept_bridges": 0, "direct_nozzles": 0}
    tiein_map: dict[str, list[dict[str, Any]]] = json.loads(_TIEIN_DATA_PATH.read_text(encoding="utf-8"))
    obs = _ObstacleChecker(slabs, columns, walls, elev)

    stats = {"tieins_total": 0, "swept_bridges": 0, "direct_nozzles": 0, "valves_added": 0}
    for eq in equipments:
        # Gather tight shell primitive AABBs
        shell_boxes: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
        for p in eq.primitives:
            if p.part_role not in _SKIP_SHELL_ROLES:
                bb = _prim_aabb(p)
                if bb is not None:
                    shell_boxes.append(bb)
        if not shell_boxes:
            for p in eq.primitives:
                bb = _prim_aabb(p)
                if bb is not None:
                    shell_boxes.append(bb)
        if not shell_boxes:
            continue

        # Also fix any hand-authored non-N* nozzles so their root stays tucked inside shell
        manual_nozs: list[EquipmentNozzle] = []
        for noz in eq.nozzles:
            if noz.tag.startswith("N") and noz.tag[1:].isdigit():
                continue
            manual_nozs.append(noz)
        new_nozs: list[EquipmentNozzle] = list(manual_nozs)

        entries = tiein_map.get(eq.code, [])
        for idx, entry in enumerate(entries, 1):
            pipe = str(entry["pipe"])
            if (eq.code, pipe) in _GY10117_BREP_HANDLED:
                continue
            tx, ty, tz = (float(v) for v in entry["tip_xyz"])
            tip = (tx, ty, tz)
            od = max(32.0, float(entry.get("od_mm", 108.0)))
            nx, ny, nz = (float(v) for v in entry.get("noz_dir", (0.0, 0.0, 1.0)))
            nlen = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            nx, ny, nz = nx / nlen, ny / nlen, nz / nlen

            # Nearest point on equipment shell
            best_box = min(shell_boxes, key=lambda bb: math.dist(tip, _clamp_to_box(tip, bb[0], bb[1])))
            shell_pt = _clamp_to_box(tip, best_box[0], best_box[1])
            s_ctr = tuple(0.5 * (best_box[0][k] + best_box[1][k]) for k in range(3))
            in_vec = (s_ctr[0] - shell_pt[0], s_ctr[1] - shell_pt[1], s_ctr[2] - shell_pt[2])
            il = math.sqrt(sum(c * c for c in in_vec))
            if il > 5.0:
                embed = min(55.0, il * 0.45)
                shell_in = (shell_pt[0] + in_vec[0] / il * embed, shell_pt[1] + in_vec[1] / il * embed, shell_pt[2] + in_vec[2] / il * embed)
            else:
                shell_in = shell_pt

            gap = math.dist(tip, shell_pt)
            tag = str(entry.get("tag") or f"N{idx}")
            stats["tieins_total"] += 1

            # Check alignment between tip->shell_in and noz_dir
            v_to_tip = (tip[0] - shell_in[0], tip[1] - shell_in[1], tip[2] - shell_in[2])
            vl = math.sqrt(sum(c * c for c in v_to_tip)) or 1.0
            dot_align = (v_to_tip[0] * nx + v_to_tip[1] * ny + v_to_tip[2] * nz) / vl

            if gap <= 320.0 and (gap <= 35.0 or dot_align >= 0.72):
                # Direct flange-to-shell nozzle extending solidly into vessel wall
                d_out = (v_to_tip[0] / vl, v_to_tip[1] / vl, v_to_tip[2] / vl) if vl > 10.0 else (nx, ny, nz)
                new_nozs.append(
                    EquipmentNozzle(
                        tag=tag,
                        dn_mm=round(od, 1),
                        position_mm=_p3(*tip),
                        direction=(round(d_out[0], 4), round(d_out[1], 4), round(d_out[2], 4)),
                        length_mm=round(max(110.0, math.dist(tip, shell_in)), 1),
                        connected_pipe=pipe,
                    )
                )
                stats["direct_nozzles"] += 1
            else:
                # Flange stub at NWD tip + smooth pipe_sweep elbow bridge into shell_in!
                stub_len = min(130.0, max(65.0, 0.45 * od))
                new_nozs.append(
                    EquipmentNozzle(
                        tag=tag,
                        dn_mm=round(od, 1),
                        position_mm=_p3(*tip),
                        direction=(round(nx, 4), round(ny, 4), round(nz, 4)),
                        length_mm=round(stub_len, 1),
                        connected_pipe=pipe,
                    )
                )
                stub_root = (
                    tip[0] - nx * (stub_len - 20.0),
                    tip[1] - ny * (stub_len - 20.0),
                    tip[2] - nz * (stub_len - 20.0),
                )
                r_pipe = max(16.0, 0.5 * od)
                cands = [
                    [stub_root, (stub_root[0], stub_root[1], shell_in[2]), shell_in],
                    [stub_root, (shell_in[0], shell_in[1], stub_root[2]), shell_in],
                    [stub_root, shell_in],
                    # Fallback staying at stub_root[2] until directly over/under shell center to avoid walkways
                    [stub_root, (shell_in[0], shell_in[1], stub_root[2]), (shell_in[0], shell_in[1], shell_in[2])],
                ]
                chosen_path = cands[0]
                for cand in cands:
                    if not obs.hits(cand, r_pipe):
                        chosen_path = cand
                        break

                pmat = _pipe_material(pipe)
                eq.primitives.append(pipe_sweep(chosen_path, radius=r_pipe, bend_radius=min(1.4 * od, 380.0), role="tiein_pipe", mat=pmat))
                # Welded entry collar flange on shell surface
                ev = (shell_in[0] - shell_pt[0], shell_in[1] - shell_pt[1], shell_in[2] - shell_pt[2])
                el = math.sqrt(sum(c * c for c in ev))
                if el > 2.0:
                    eux, euy, euz = ev[0] / el, ev[1] / el, ev[2] / el
                else:
                    eux, euy, euz = -nx, -ny, -nz
                eq.primitives.append(
                    _cyl(
                        shell_pt[0] - eux * 26.0,
                        shell_pt[1] - euy * 26.0,
                        shell_pt[2] - euz * 26.0,
                        shell_pt[0] + eux * 16.0,
                        shell_pt[1] + euy * 16.0,
                        shell_pt[2] + euz * 16.0,
                        r_pipe + max(24.0, od * 0.22),
                        role="collar",
                        mat="EQUIP_FLANGE",
                    )
                )
                # Manual red isolation valve on longest clear segment for fluid/utility pipes >= DN50
                if pmat.startswith("PIPE_") and od >= 50.0:
                    best_seg = max(
                        range(len(chosen_path) - 1),
                        key=lambda k: math.dist(chosen_path[k], chosen_path[k + 1]),
                    )
                    sa, sb = chosen_path[best_seg], chosen_path[best_seg + 1]
                    slen = math.dist(sa, sb)
                    if slen >= max(360.0, od * 2.2) and not eq.code.startswith(("V1010", "V1011")):
                        vm = (0.5 * (sa[0] + sb[0]), 0.5 * (sa[1] + sb[1]), 0.5 * (sa[2] + sb[2]))
                        eq.primitives.extend(
                            add_handwheel_valve(vm[0], vm[1], vm[2], (sb[0] - sa[0], sb[1] - sa[1], sb[2] - sa[2]), od, role="valve")
                        )
                        stats["valves_added"] += 1
                stats["swept_bridges"] += 1

        eq.nozzles = new_nozs
        _refresh_hash(eq)
    return stats


def _refresh_hash(eq: EquipmentElement) -> None:
    eq.payload_hash = compute_payload_hash(
        {
            "code": eq.code,
            "name": eq.name,
            "equipment_type": eq.equipment_type,
            "material": eq.material,
            "anchor_mm": [
                round(eq.anchor_mm.x_mm, 2),
                round(eq.anchor_mm.y_mm, 2),
                round(eq.anchor_mm.z_mm, 2),
            ],
            "primitives": [p.model_dump() for p in eq.primitives],
            "nozzles": [n.model_dump() for n in eq.nozzles],
        }
    )


def _add_chute_connector(
    eq: EquipmentElement,
    obs: _ObstacleChecker,
    x_top: float,
    y_top: float,
    z_top: float,
    sx_top: float,
    sy_top: float,
    x_bot: float,
    y_bot: float,
    z_bot: float,
    sx_bot: float,
    sy_bot: float,
    *,
    with_gate: bool = True,
    act_dir: tuple[float, float] = (1.0, 0.0),
) -> bool:
    if z_top - z_bot < 90.0:
        return False
    r_chk = 0.25 * max(sx_top, sy_top, sx_bot, sy_bot)
    if obs.hits([(x_top, y_top, z_top), (x_bot, y_bot, z_bot)], r_chk):
        return False

    z_cur = z_top
    if with_gate and z_top - z_bot >= 360.0:
        eq.primitives.extend(add_slide_gate_and_flex(x_top, y_top, z_top, sx_top, sy_top, gate_h=85.0, flex_h=145.0, act_dir=act_dir))
        z_cur = z_top - 230.0
    if z_cur - z_bot >= 60.0:
        eq.primitives.append(_rect_frustum(x_bot, y_bot, z_bot + 30.0, sx_bot, sy_bot, x_top, y_top, z_cur, sx_top, sy_top, role="chute", mat="EQUIP_SS304"))
    eq.primitives.append(_box(x_bot, y_bot, z_bot + 16.0, sx_bot + 90.0, sy_bot + 90.0, 32.0, role="collar", mat="EQUIP_FLANGE"))
    return True


def add_solid_transfer_chutes(
    equipments: list[EquipmentElement],
    slabs: list[Any],
    columns: list[Any],
    walls: list[Any],
    elev: dict[str, float],
) -> int:
    """Connect solids-handling gaps (silos -> feeders -> elevators -> screens/coolers -> baggers)."""
    obs = _ObstacleChecker(slabs, columns, walls, elev)
    by_code = {e.code: e for e in equipments}
    added = 0

    # 1. V10101..V10112 pit hoppers -> W10101..W10112 weigh feeders (slide gate + flex boot + smooth transition)
    for i in range(1, 13):
        v = by_code.get(f"V101{i:02d}")
        w = by_code.get(f"W101{i:02d}")
        if not v or not w:
            continue
        v_bot_p = min(v.primitives, key=lambda p: (p.center_mm.z_mm if p.center_mm else (p.start_mm.z_mm if p.start_mm else 1e9)))
        z_top = (v_bot_p.center_mm.z_mm - 0.5 * (v_bot_p.size_z_mm or 180.0)) if v_bot_p.center_mm else -3050.0
        w_top_p = max((p for p in w.primitives if p.part_role == "hopper"), key=lambda p: (p.end_mm.z_mm if p.end_mm else -1e9), default=None)
        if w_top_p and w_top_p.end_mm:
            z_bot = w_top_p.end_mm.z_mm
            if z_top > z_bot + 90.0:
                if _add_chute_connector(
                    v,
                    obs,
                    v.anchor_mm.x_mm,
                    v.anchor_mm.y_mm,
                    z_top,
                    400.0,
                    480.0,
                    w_top_p.end_mm.x_mm,
                    w_top_p.end_mm.y_mm,
                    z_bot,
                    w_top_p.top_size_x_mm or 540.0,
                    w_top_p.top_size_y_mm or 600.0,
                    with_gate=True,
                ):
                    added += 1

    # 2. Finished product silos V10115A/B/C -> Bagging weighers W10117A/B/C (via slab opening!)
    for idx_k, suffix in enumerate(("A", "B", "C")):
        v = by_code.get(f"V10115{suffix}")
        w = by_code.get(f"W10117{suffix}")
        if not v or not w:
            continue
        z_top = v.anchor_mm.z_mm + 210.0  # Bottom flange of V10115 chute below 12.5m slab hole (Y=40500/44500/48500)
        z_bot = w.anchor_mm.z_mm + 3250.0
        if z_top > z_bot + 120.0:
            if _add_chute_connector(
                v,
                obs,
                v.anchor_mm.x_mm,
                v.anchor_mm.y_mm,
                z_top,
                320.0,
                680.0,
                w.anchor_mm.x_mm,
                w.anchor_mm.y_mm,
                z_bot,
                560.0,
                560.0,
                with_gate=True,
                act_dir=(-1.0, 0.0),
            ):
                added += 1

    # 3. Granulation / Screening / Cooling / Coating solid chutes in workshop & reused frame
    pairs = [
        ("M10117", 75400.0, 16500.0, 12650.0, 520.0, 520.0, "M10118A", 75400.0, 14500.0, 10200.0, 520.0, 520.0, True),
        ("M10117", 78400.0, 16500.0, 12650.0, 520.0, 520.0, "M10118B", 78400.0, 14500.0, 10200.0, 520.0, 520.0, True),
        ("M10118A", 75400.0, 23200.0, 7250.0, 520.0, 520.0, "E10101", 76700.0, 26800.0, 5600.0, 620.0, 620.0, False),
        ("M10118B", 78400.0, 23200.0, 7250.0, 520.0, 520.0, "E10101", 77500.0, 26800.0, 5600.0, 620.0, 620.0, False),
        ("M10116", 74100.0, 29000.0, 1300.0, 560.0, 560.0, "M10120", 76800.0, 31400.0, 3600.0, 0.0, 0.0, False),
    ]
    for src_code, xt, yt, zt, sxt, syt, dst_code, xb, yb, zb, sxb, syb, gate in pairs:
        eq_s = by_code.get(src_code)
        if not eq_s or sxb <= 0.0 or zt <= zb + 100.0:
            continue
        if _add_chute_connector(eq_s, obs, xt, yt, zt, sxt, syt, xb, yb, zb, sxb, syb, with_gate=gate):
            added += 1

    # 4. Coating oil tank/device M10121 -> M10120 spray pipe
    m20 = by_code.get("M10120")
    m21 = by_code.get("M10121")
    if m20 and m21:
        p_oil = [
            (m21.anchor_mm.x_mm, m21.anchor_mm.y_mm, m21.anchor_mm.z_mm + 1150.0),
            (m21.anchor_mm.x_mm, m20.anchor_mm.y_mm - 2600.0, m21.anchor_mm.z_mm + 1150.0),
            (m20.anchor_mm.x_mm, m20.anchor_mm.y_mm - 2600.0, m20.anchor_mm.z_mm + 2100.0),
        ]
        if not obs.hits(p_oil, 24.0):
            m20.primitives.append(pipe_sweep(p_oil, radius=24.0, bend_radius=80.0, role="tiein_pipe", mat="PIPE_ACID"))
            added += 1

    # 5. Tower top transfer chutes: A10107 / A10108A/B -> A10109 granulator feed funnel
    a09 = by_code.get("A10109")
    if a09:
        for ecode, offx in (("A10107", -900.0), ("A10108A", 0.0), ("A10108B", 900.0)):
            src = by_code.get(ecode)
            if not src:
                continue
            pts = [
                (src.anchor_mm.x_mm, src.anchor_mm.y_mm, src.anchor_mm.z_mm + 350.0),
                (src.anchor_mm.x_mm, a09.anchor_mm.y_mm - 450.0, src.anchor_mm.z_mm + 350.0),
                (a09.anchor_mm.x_mm + offx * 0.25, a09.anchor_mm.y_mm - 450.0, a09.anchor_mm.z_mm + 2150.0),
            ]
            if not obs.hits(pts, 75.0):
                a09.primitives.append(pipe_sweep(pts, radius=72.0, bend_radius=190.0, role="tiein_pipe", mat="EQUIP_SS304"))
                added += 1

    for eq in equipments:
        _refresh_hash(eq)
    return added
