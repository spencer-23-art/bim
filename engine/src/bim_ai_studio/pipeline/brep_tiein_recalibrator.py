"""Post-wire CadQuery BREP pipe tie-in & solid transfer chute recalibrator.

Recomputes every NWD pipe tie-in (`nwd_pipe_tieins_v2.json`) and solid transfer
chute directly against actual transformed CadQuery GLB triangle meshes so there
are zero mid-air pipe gaps and zero omitted transfer chutes in Revit and Web.
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any

import numpy as np

from bim_ai_studio.pipeline.mech_details import (
    _box,
    _cyl,
    _p3,
    _rect_frustum,
    add_handwheel_valve,
    add_slide_gate_and_flex,
    pipe_sweep,
)
from bim_ai_studio.pipeline.nwd_tiein import (
    _GY10117_BREP_HANDLED,
    _TIEIN_DATA_PATH,
    _pipe_material,
)
from bim_ai_studio.schema.models import EquipmentNozzle, compute_payload_hash

_SKIP_BODY_MESH_TOKENS = ("RAILING_STEEL", "EQUIP_SAFETY", "STEEL_GRATING", "C30", "EQUIP_CABINET")
_PREWIRE_CONNECTOR_ROLES = frozenset(
    {
        "tiein_pipe",
        "tiein_collar",
        "tiein_valve",
        "tiein_chute",
        "tiein_gate",
        "tiein_flex",
        "chute",
        "valve",
        "flex_sleeve",
        "collar",
    }
)


def _read_glb_body_and_all(
    glb_path: Path,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (body_verts, body_tris, all_verts, all_tris) in GLB local coordinates."""
    data = glb_path.read_bytes()
    jlen = struct.unpack_from("<I", data, 12)[0]
    jobj = json.loads(data[20 : 20 + jlen].decode("utf-8"))
    bin_buf = data[20 + jlen + 8 :]

    body_v, body_t = [], []
    all_v, all_t = [], []
    bv_off, av_off = 0, 0

    for mesh in jobj.get("meshes", []):
        mname = str(mesh.get("name", ""))
        is_skip = any(tok in mname for tok in _SKIP_BODY_MESH_TOKENS)
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            p_acc = jobj["accessors"][attrs["POSITION"]]
            pbv = jobj["bufferViews"][p_acc["bufferView"]]
            poff = pbv.get("byteOffset", 0) + p_acc.get("byteOffset", 0)
            verts = np.frombuffer(
                bin_buf, dtype=np.float32, count=p_acc["count"] * 3, offset=poff
            ).reshape(-1, 3)

            if "indices" in prim:
                i_acc = jobj["accessors"][prim["indices"]]
                ibv = jobj["bufferViews"][i_acc["bufferView"]]
                ioff = ibv.get("byteOffset", 0) + i_acc.get("byteOffset", 0)
                dt = np.uint16 if i_acc["componentType"] == 5123 else np.uint32
                idx = np.frombuffer(
                    bin_buf, dtype=dt, count=i_acc["count"], offset=ioff
                ).reshape(-1, 3).astype(np.int32)
            else:
                idx = np.arange(len(verts), dtype=np.int32).reshape(-1, 3)

            all_v.append(verts)
            all_t.append(idx + av_off)
            av_off += len(verts)
            if not is_skip:
                body_v.append(verts)
                body_t.append(idx + bv_off)
                bv_off += len(verts)

    if not all_v:
        z0 = np.zeros((0, 3), dtype=np.float32)
        t0 = np.zeros((0, 3), dtype=np.int32)
        return z0, t0, z0, t0

    av = np.vstack(all_v)
    at = np.vstack(all_t)
    if not body_v:
        return av, at, av, at
    return np.vstack(body_v), np.vstack(body_t), av, at


def _transform_verts(verts: np.ndarray, preview_tf: dict[str, Any] | None) -> np.ndarray:
    v = verts.copy()
    if len(v) == 0 or not preview_tf:
        return v
    if preview_tf.get("mirror_x"):
        v[:, 0] = -v[:, 0]
    yaw = math.radians(float(preview_tf.get("yaw_deg", 0.0) or 0.0))
    if abs(yaw) > 1e-6:
        c, s = math.cos(yaw), math.sin(yaw)
        x, y = v[:, 0].copy(), v[:, 1].copy()
        v[:, 0] = c * x - s * y
        v[:, 1] = s * x + c * y
    om = preview_tf.get("origin_mm")
    if isinstance(om, dict):
        v[:, 0] += float(om.get("x_mm", 0.0))
        v[:, 1] += float(om.get("y_mm", 0.0))
        v[:, 2] += float(om.get("z_mm", 0.0))
    elif isinstance(om, list) and len(om) >= 3:
        v[:, 0] += float(om[0])
        v[:, 1] += float(om[1])
        v[:, 2] += float(om[2])
    return v


def _closest_pt_on_mesh(
    pt_xyz: tuple[float, float, float],
    verts: np.ndarray,
    tris: np.ndarray,
) -> tuple[float, tuple[float, float, float]]:
    """Exact vectorized Ericson point-to-triangle closest surface point."""
    if len(tris) == 0 or len(verts) == 0:
        return 1e9, pt_xyz
    pt = np.array(pt_xyz, dtype=np.float32)
    a0 = verts[tris[:, 0]]
    b0 = verts[tris[:, 1]]
    c0 = verts[tris[:, 2]]

    # Exact AABB pruning (triangle distance >= triangle-AABB distance)
    tmin = np.minimum(np.minimum(a0, b0), c0)
    tmax = np.maximum(np.maximum(a0, b0), c0)
    aabb_d = np.linalg.norm(np.maximum(tmin - pt, 0.0) + np.maximum(pt - tmax, 0.0), axis=1)
    keep = aabb_d <= (float(np.min(aabb_d)) + 25.0)
    a, b, c = a0[keep], b0[keep], c0[keep]

    ab = b - a
    ac = c - a
    ap = pt - a
    d1 = np.einsum("ij,ij->i", ab, ap)
    d2 = np.einsum("ij,ij->i", ac, ap)
    bp = pt - b
    d3 = np.einsum("ij,ij->i", ab, bp)
    d4 = np.einsum("ij,ij->i", ac, bp)
    cp = pt - c
    d5 = np.einsum("ij,ij->i", ab, cp)
    d6 = np.einsum("ij,ij->i", ac, cp)

    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4

    denom = va + vb + vc
    safe_denom = np.where(np.abs(denom) < 1e-12, 1.0, denom)
    v_bar = vb / safe_denom
    w_bar = vc / safe_denom
    out = a + ab * v_bar[:, None] + ac * w_bar[:, None]

    m_bc = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)
    w_bc = (d4 - d3) / np.where(np.abs((d4 - d3) + (d5 - d6)) < 1e-12, 1.0, (d4 - d3) + (d5 - d6))
    out = np.where(m_bc[:, None], b + (c - b) * w_bc[:, None], out)

    m_ac = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
    w_ac = d2 / np.where(np.abs(d2 - d6) < 1e-12, 1.0, d2 - d6)
    out = np.where(m_ac[:, None], a + ac * w_ac[:, None], out)

    m_ab = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
    v_ab = d1 / np.where(np.abs(d1 - d3) < 1e-12, 1.0, d1 - d3)
    out = np.where(m_ab[:, None], a + ab * v_ab[:, None], out)

    m_c = (d6 >= 0) & (d5 <= d6)
    out = np.where(m_c[:, None], c, out)
    m_b = (d3 >= 0) & (d4 <= d3)
    out = np.where(m_b[:, None], b, out)
    m_a = (d1 <= 0) & (d2 <= 0)
    out = np.where(m_a[:, None], a, out)

    dists = np.linalg.norm(out - pt, axis=1)
    idx = int(np.argmin(dists))
    sp = out[idx]
    return float(dists[idx]), (float(sp[0]), float(sp[1]), float(sp[2]))


class _RawObstacleChecker:
    """Obstacle checker operating directly on structural dict payloads."""

    def __init__(self, raw: dict[str, Any]) -> None:
        elev = {str(lv["name"]): float(lv["elevation_mm"]) for lv in raw.get("levels", [])}
        self.cols: list[tuple[float, float, float, float, float, float]] = []
        for col in raw.get("columns", []):
            bz = elev[col["base_level"]] + float(col.get("base_offset_mm", 0.0))
            tz = elev[col["top_level"]] + float(col.get("top_offset_mm", 0.0))
            rot = math.radians(float(col.get("rotation_deg", 0.0) or 0.0))
            sec = col.get("section") or {}
            hw0 = 0.5 * float(sec.get("width_mm") or 400.0)
            hd0 = 0.5 * float(sec.get("depth_mm") or 400.0)
            hx = abs(math.cos(rot)) * hw0 + abs(math.sin(rot)) * hd0
            hy = abs(math.sin(rot)) * hw0 + abs(math.cos(rot)) * hd0
            cx = float(col["center_mm"]["x_mm"])
            cy = float(col["center_mm"]["y_mm"])
            self.cols.append((cx - hx, cy - hy, bz, cx + hx, cy + hy, tz))

        self.walls: list[tuple[dict[str, Any], float, float, float, float, float, float, float, float]] = []
        for w in raw.get("walls", []):
            if w.get("arc_mid_mm") is not None:
                continue
            wbz = elev[w["base_level"]] + float(w.get("base_offset_mm", 0.0))
            wtz = elev[w["top_level"]] + float(w.get("top_offset_mm", 0.0)) if w.get("top_level") else wbz + 3000.0
            sx, sy = float(w["start_mm"]["x_mm"]), float(w["start_mm"]["y_mm"])
            ex, ey = float(w["end_mm"]["x_mm"]), float(w["end_mm"]["y_mm"])
            wlen = math.hypot(ex - sx, ey - sy)
            if wlen < 10.0:
                continue
            ht = 0.5 * float(w.get("thickness_mm", 200.0))
            self.walls.append((w, wbz, wtz, sx, sy, ex, ey, wlen, ht))

        self.slabs: list[tuple[dict[str, Any], float, float]] = []
        for s in raw.get("slabs", []):
            if s.get("conical_slope_drop_mm") or s.get("slope_ratio"):
                continue
            z_top = elev[s["reference_level"]] + float(s.get("z_offset_mm", 0.0))
            z_bot = z_top - float(s.get("thickness_mm", 120.0))
            self.slabs.append((s, z_bot, z_top))

    @staticmethod
    def _pt_in_poly(x: float, y: float, pts: list[dict[str, Any]]) -> bool:
        inside = False
        n = len(pts)
        for i in range(n):
            x1, y1 = float(pts[i]["x_mm"]), float(pts[i]["y_mm"])
            x2, y2 = float(pts[(i + 1) % n]["x_mm"]), float(pts[(i + 1) % n]["y_mm"])
            if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1):
                inside = not inside
        return inside

    def _slab_solid_at(self, slab: dict[str, Any], x: float, y: float) -> bool:
        if not self._pt_in_poly(x, y, slab.get("boundary_mm", [])):
            return False
        for hole in slab.get("opening_loops_mm", []):
            if self._pt_in_poly(x, y, hole):
                return False
        return True

    def hits(self, pts: list[tuple[float, float, float]], r_mm: float) -> bool:
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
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
                        (float(op["offset_from_start_mm"]) - 60.0 <= along <= float(op["offset_from_start_mm"]) + float(op["width_mm"]) + 60.0)
                        and (wbz + float(op["sill_height_mm"]) - 60.0 <= pz <= wbz + float(op["sill_height_mm"]) + float(op["height_mm"]) + 60.0)
                        for op in (w.get("openings") or [])
                    )
                    if not in_op:
                        return True
            zmn, zmx = min(a[2], b[2]) - r_mm, max(a[2], b[2]) + r_mm
            for s, z_bot, z_top in self.slabs:
                if zmn < z_bot - 60.0 and zmx > z_top + 60.0 and abs(b[2] - a[2]) > 5.0:
                    zm = 0.5 * (z_bot + z_top)
                    frac = max(0.0, min(1.0, (zm - a[2]) / (b[2] - a[2])))
                    cx_m = a[0] + (b[0] - a[0]) * frac
                    cy_m = a[1] + (b[1] - a[1]) * frac
                    if self._slab_solid_at(s, cx_m, cy_m):
                        return True
        return False


def _unit(v: tuple[float, float, float]) -> tuple[float, float, float]:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n < 1e-8:
        return (0.0, 0.0, 1.0)
    return (v[0] / n, v[1] / n, v[2] / n)


def _is_inside_mesh(
    pt_xyz: tuple[float, float, float],
    verts: np.ndarray,
    tris: np.ndarray,
) -> bool:
    """Exact ray-cast parity test (+Z ray) for closed/multi-part triangle meshes."""
    if len(tris) == 0 or len(verts) == 0:
        return False
    px, py, pz = pt_xyz
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    # Quick 2D XY bbox filter for +Z vertical ray
    tx_min = np.minimum(np.minimum(v0[:, 0], v1[:, 0]), v2[:, 0])
    tx_max = np.maximum(np.maximum(v0[:, 0], v1[:, 0]), v2[:, 0])
    ty_min = np.minimum(np.minimum(v0[:, 1], v1[:, 1]), v2[:, 1])
    ty_max = np.maximum(np.maximum(v0[:, 1], v1[:, 1]), v2[:, 1])
    tz_max = np.maximum(np.maximum(v0[:, 2], v1[:, 2]), v2[:, 2])
    mask = (tx_min <= px) & (px <= tx_max) & (ty_min <= py) & (py <= ty_max) & (tz_max > pz)
    if not np.any(mask):
        return False
    a, b, c = v0[mask], v1[mask], v2[mask]
    # 2D barycentric test in XY plane (+ slightly jittered ray direction to avoid edge hits)
    jx = px + 1.37e-3
    jy = py + 2.19e-3
    abx, aby = b[:, 0] - a[:, 0], b[:, 1] - a[:, 1]
    acx, acy = c[:, 0] - a[:, 0], c[:, 1] - a[:, 1]
    det = abx * acy - aby * acx
    valid = np.abs(det) > 1e-8
    a, abx, aby, acx, acy, det = a[valid], abx[valid], aby[valid], acx[valid], acy[valid], det[valid]
    b_v = b[valid]
    c_v = c[valid]
    apx, apy = jx - a[:, 0], jy - a[:, 1]
    u = (apx * acy - apy * acx) / det
    v = (abx * apy - aby * apx) / det
    hit = (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0)
    if not np.any(hit):
        return False
    z_hit = (1.0 - u[hit] - v[hit]) * a[hit, 2] + u[hit] * b_v[hit, 2] + v[hit] * c_v[hit, 2]
    return int(np.sum(z_hit > pz)) % 2 == 1


def _compute_inward_dir(
    surf_pt: tuple[float, float, float],
    tip: tuple[float, float, float],
    noz_dir: tuple[float, float, float],
    body_v: np.ndarray,
    body_t: np.ndarray | None = None,
) -> tuple[float, float, float]:
    """Compute a clean shell-inward unit vector from `surf_pt` inside the equipment body."""
    bmin = body_v.min(axis=0)
    bmax = body_v.max(axis=0)
    bctr = body_v.mean(axis=0)
    span = bmax - bmin

    gap_st = math.dist(tip, surf_pt)
    v_tip = _unit((surf_pt[0] - tip[0], surf_pt[1] - tip[1], surf_pt[2] - tip[2])) if gap_st > 15.0 else (-noz_dir[0], -noz_dir[1], -noz_dir[2])

    # 0. Exact mesh-interior check: never return an `in_dir` that goes into empty air if `tip -> surf` or cardinal enters solid
    def _enters_mesh(u_dir: tuple[float, float, float]) -> bool:
        if body_t is None or len(body_t) == 0:
            return True
        return _is_inside_mesh(
            (surf_pt[0] + u_dir[0] * 45.0, surf_pt[1] + u_dir[1] * 45.0, surf_pt[2] + u_dir[2] * 45.0),
            body_v,
            body_t,
        )

    cand_dir: tuple[float, float, float] | None = None

    # 1. End-cap detection on vertical bodies
    if float(span[2]) >= float(max(span[0], span[1])) * 0.65:
        if surf_pt[2] >= float(bmax[2]) - 40.0 and tip[2] >= surf_pt[2] - 20.0:
            cand_dir = (0.0, 0.0, -1.0)
        elif surf_pt[2] <= float(bmin[2]) + 40.0 and tip[2] <= surf_pt[2] + 20.0:
            cand_dir = (0.0, 0.0, 1.0)

    # 1b. Vertical/steep pipe landing on a horizontal cover/head below a taller central motor (e.g. R10101..03)
    if cand_dir is None and abs(noz_dir[2]) >= 0.70 and (gap_st <= 25.0 or abs(v_tip[2]) >= 0.88):
        if tip[2] >= surf_pt[2] - 25.0:
            cand_dir = (0.0, 0.0, -1.0)
        elif tip[2] <= surf_pt[2] + 25.0:
            cand_dir = (0.0, 0.0, 1.0)

    # 2. Horizontal drum/conveyor along Y (e.g. M10116, M10120, M10118) or X (e.g. W10101..12)
    if cand_dir is None and float(span[1]) > 1.8 * float(span[2]) and float(span[1]) > 1.4 * float(span[0]):
        slc = body_v[np.abs(body_v[:, 1] - surf_pt[1]) <= 800.0]
        if len(slc) >= 12:
            sctr = slc.mean(axis=0)
            vc = (float(sctr[0]) - surf_pt[0], 0.0, float(sctr[2]) - surf_pt[2])
            if math.hypot(vc[0], vc[2]) > 20.0:
                v_in = _unit(vc)
                if gap_st > 20.0 and (v_tip[0] * v_in[0] + v_tip[1] * v_in[1] + v_tip[2] * v_in[2]) > 0.35:
                    cand_dir = v_tip
                else:
                    cand_dir = v_in
    elif cand_dir is None and float(span[0]) > 1.8 * float(span[2]) and float(span[0]) > 1.4 * float(span[1]):
        slc = body_v[np.abs(body_v[:, 0] - surf_pt[0]) <= 800.0]
        if len(slc) >= 12:
            sctr = slc.mean(axis=0)
            vc = (0.0, float(sctr[1]) - surf_pt[1], float(sctr[2]) - surf_pt[2])
            if math.hypot(vc[1], vc[2]) > 20.0:
                v_in = _unit(vc)
                if gap_st > 20.0 and (v_tip[0] * v_in[0] + v_tip[1] * v_in[1] + v_tip[2] * v_in[2]) > 0.35:
                    cand_dir = v_tip
                else:
                    cand_dir = v_in

    # 3. Vertical elevation slice centroid (vertical towers, vessels, hoppers, baghouses)
    if cand_dir is None:
        slc = body_v[np.abs(body_v[:, 2] - surf_pt[2]) <= 600.0]
        if len(slc) >= 12:
            sctr = slc.mean(axis=0)
            dx = float(sctr[0]) - surf_pt[0]
            dy = float(sctr[1]) - surf_pt[1]
            if math.hypot(dx, dy) > 20.0:
                v_in = _unit((dx, dy, 0.0))
                if gap_st > 20.0 and (v_tip[0] * v_in[0] + v_tip[1] * v_in[1] + v_tip[2] * v_in[2]) > 0.45:
                    cand_dir = v_tip
                else:
                    cand_dir = v_in

    # 4. Fallback: surface normal from exterior tip or toward body centroid
    if cand_dir is None:
        if gap_st > 20.0:
            cand_dir = v_tip
        else:
            vc = (float(bctr[0]) - surf_pt[0], float(bctr[1]) - surf_pt[1], float(bctr[2]) - surf_pt[2])
            cand_dir = _unit(vc) if math.sqrt(vc[0] ** 2 + vc[1] ** 2 + vc[2] ** 2) > 15.0 else (-noz_dir[0], -noz_dir[1], -noz_dir[2])

    if _enters_mesh(cand_dir):
        return cand_dir
    for alt in (v_tip, (-noz_dir[0], -noz_dir[1], -noz_dir[2])):
        if _enters_mesh(alt):
            return alt
    return cand_dir


def _dedup_path(pts: list[tuple[float, float, float]], min_step: float = 12.0) -> list[tuple[float, float, float]]:
    out = [pts[0]]
    for pt in pts[1:]:
        if math.dist(out[-1], pt) >= min_step:
            out.append(pt)
    if len(out) == 1 and len(pts) >= 2:
        out.append(pts[-1])
    return out


def _is_revit_sweep_safe(
    pts: list[tuple[float, float, float]],
    r_pipe: float,
    bend_r: float,
    on_dir: tuple[float, float, float],
) -> bool:
    """Mirror EquipmentBuilder.TryAddPipeSweep fillet geometry so Revit never hits pancake fallback."""
    if len(pts) < 2:
        return False
    seg_lens = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    if any(sl < 18.0 for sl in seg_lens):
        return False

    v0 = _unit((pts[1][0] - pts[0][0], pts[1][1] - pts[0][1], pts[1][2] - pts[0][2]))
    if (v0[0] * (-on_dir[0]) + v0[1] * (-on_dir[1]) + v0[2] * (-on_dir[2])) < 0.35:
        return False

    if len(pts) >= 3:
        vl = _unit((pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1], pts[-1][2] - pts[-2][2]))
        if (v0[0] * vl[0] + v0[1] * vl[1] + v0[2] * vl[2]) < -0.35:
            return False

    bend_eff = max(1.15 * r_pipe, bend_r)
    for i in range(1, len(pts) - 1):
        la = seg_lens[i - 1]
        lc = seg_lens[i]
        da = _unit((pts[i - 1][0] - pts[i][0], pts[i - 1][1] - pts[i][1], pts[i - 1][2] - pts[i][2]))
        dc = _unit((pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1], pts[i + 1][2] - pts[i][2]))
        dot = max(-0.9999, min(0.9999, da[0] * dc[0] + da[1] * dc[1] + da[2] * dc[2]))
        if abs(dot) < 0.996:
            sin_h = math.sqrt(max(1e-6, 0.5 * (1.0 - dot)))
            cos_h = math.sqrt(max(1e-6, 0.5 * (1.0 + dot)))
            rb = min(bend_eff, 0.42 * la, 0.42 * lc)
            if rb < 12.0:
                return False
            r_arc = rb * sin_h / cos_h
            if r_arc < 1.25 * r_pipe:
                return False
    return True


def _tag_primitives(prims: list[Any], role_prefix: str = "tiein_") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pr in prims:
        d = pr.model_dump() if hasattr(pr, "model_dump") else dict(pr)
        r = str(d.get("part_role") or "")
        if not r.startswith(role_prefix):
            d["part_role"] = f"{role_prefix}{r}" if r else f"{role_prefix}part"
        out.append(d)
    return out


def _add_recalibrated_chute(
    eq_dict: dict[str, Any],
    obs: _RawObstacleChecker,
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
    check_obs: bool = True,
) -> bool:
    if z_top - z_bot < 80.0:
        return False
    r_chk = 0.22 * max(sx_top, sy_top, sx_bot, sy_bot)
    if check_obs and obs.hits([(x_top, y_top, z_top), (x_bot, y_bot, z_bot)], r_chk):
        return False

    prims = eq_dict.setdefault("primitives", [])
    z_cur = z_top
    if with_gate and z_top - z_bot >= 360.0:
        prims.extend(
            _tag_primitives(
                add_slide_gate_and_flex(
                    x_top, y_top, z_top, sx_top, sy_top,
                    gate_h=85.0, flex_h=145.0, act_dir=act_dir,
                )
            )
        )
        z_cur = z_top - 230.0
    if z_cur - z_bot >= 50.0:
        prims.extend(
            _tag_primitives(
                [_rect_frustum(x_bot, y_bot, z_bot + 25.0, sx_bot, sy_bot, x_top, y_top, z_cur, sx_top, sy_top, role="tiein_chute", mat="EQUIP_SS304")]
            )
        )
    prims.extend(
        _tag_primitives(
            [
                _box(x_top, y_top, z_top - 14.0, sx_top + 80.0, sy_top + 80.0, 28.0, role="tiein_collar", mat="EQUIP_FLANGE"),
                _box(x_bot, y_bot, z_bot + 14.0, sx_bot + 80.0, sy_bot + 80.0, 28.0, role="tiein_collar", mat="EQUIP_FLANGE"),
            ]
        )
    )
    return True


def recalibrate_brep_tieins_and_chutes(raw: dict[str, Any], cq_dir: Path) -> dict[str, Any]:
    """Recalibrate all NWD tie-ins and solid transfer chutes against actual CadQuery GLB meshes."""
    if not _TIEIN_DATA_PATH.exists():
        return {"tieins_verified": 0, "direct_nozzles": 0, "swept_bridges": 0, "chutes_added": 0, "max_gap_mm": 0.0}

    tiein_map: dict[str, list[dict[str, Any]]] = json.loads(_TIEIN_DATA_PATH.read_text(encoding="utf-8"))
    obs = _RawObstacleChecker(raw)

    # 1. Load & transform actual CadQuery GLB meshes (cached per GLB path)
    glb_cache: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    eq_meshes: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    eq_by_code = {e["code"]: e for e in raw.get("equipments", [])}

    for eq in raw.get("equipments", []):
        rel = eq.get("preview_glb")
        if not rel:
            continue
        rel_clean = str(rel).replace("\\", "/")
        if rel_clean.startswith("cadquery_parts/"):
            rel_clean = rel_clean[len("cadquery_parts/") :]
        gp = cq_dir / rel_clean
        if not gp.exists():
            continue
        if rel_clean not in glb_cache:
            glb_cache[rel_clean] = _read_glb_body_and_all(gp)
        bv0, bt0, av0, at0 = glb_cache[rel_clean]
        pt_tf = eq.get("preview_transform")
        bv = _transform_verts(bv0, pt_tf)
        av = _transform_verts(av0, pt_tf)

        # Merge C10101 world-coord GY10117 connectors GLB so C10101 audit sees its reducers/transitions
        if eq["code"] == "C10101":
            conn_gp = cq_dir / "C10101/C10101_connectors/C10101_connectors.glb"
            if conn_gp.exists():
                cbv, cbt, cav, cat = _read_glb_body_and_all(conn_gp)
                if len(cbv) > 0:
                    bt0 = np.vstack([bt0, cbt + len(bv)])
                    bv = np.vstack([bv, cbv])
                if len(cav) > 0:
                    at0 = np.vstack([at0, cat + len(av)])
                    av = np.vstack([av, cav])

        if len(av) > 0:
            eq_meshes[eq["code"]] = (bv, bt0, av, at0)

    stats = {
        "tieins_verified": 0,
        "direct_nozzles": 0,
        "swept_bridges": 0,
        "valves_added": 0,
        "chutes_added": 0,
        "max_gap_mm": 0.0,
    }

    # 2. Clean pre-wire connector primitives on all BREP-backed equipments & recalibrate NWD pipe tie-ins
    for eq in raw.get("equipments", []):
        code = eq["code"]
        has_brep = bool(eq.get("brep_parts"))
        if has_brep:
            eq["primitives"] = [
                pr for pr in eq.get("primitives", [])
                if (pr.get("part_role") or "") not in _PREWIRE_CONNECTOR_ROLES
                and not str(pr.get("part_role") or "").startswith("tiein_")
            ]

        if code not in eq_meshes:
            continue
        bv, bt, av, at = eq_meshes[code]
        entries = tiein_map.get(code, [])
        if not entries:
            continue

        mapped_pipes = {str(r["pipe"]) for r in entries}
        kept_manual: list[dict[str, Any]] = []
        for noz in eq.get("nozzles", []):
            tag = str(noz.get("tag") or "")
            if (tag.startswith("N") and tag[1:].isdigit()) or tag == "IN":
                continue
            if str(noz.get("connected_pipe") or "") in mapped_pipes:
                continue
            pos = noz.get("position_mm") or {}
            d_n, _ = _closest_pt_on_mesh(
                (float(pos.get("x_mm", 0.0)), float(pos.get("y_mm", 0.0)), float(pos.get("z_mm", 0.0))),
                av,
                at,
            )
            if d_n <= 120.0:
                kept_manual.append(noz)

        bctr = bv.mean(axis=0)
        bspan = bv.max(axis=0) - bv.min(axis=0)
        new_nozs: list[dict[str, Any]] = list(kept_manual)
        for idx, entry in enumerate(entries, 1):
            pipe = str(entry["pipe"])
            if (code, pipe) in _GY10117_BREP_HANDLED:
                continue
            tx, ty, tz = (float(v) for v in entry["tip_xyz"])
            tip = (tx, ty, tz)
            od = max(32.0, float(entry.get("od_mm", 108.0)))
            nx, ny, nz = _unit(tuple(float(v) for v in entry.get("noz_dir", (0.0, 0.0, 1.0))))
            noz_dir = (nx, ny, nz)

            gap, surf_pt = _closest_pt_on_mesh(tip, bv, bt)
            in_dir = _compute_inward_dir(surf_pt, tip, noz_dir, bv, bt)
            r_pipe = max(16.0, 0.5 * od)
            embed = min(130.0, max(55.0, 0.35 * od))
            embed_deep = min(380.0, max(embed, min(max(embed, 2.8 * r_pipe), max(embed, 0.42 * float(np.min(bspan))))))
            shell_in = (
                surf_pt[0] + in_dir[0] * embed,
                surf_pt[1] + in_dir[1] * embed,
                surf_pt[2] + in_dir[2] * embed,
            )
            if not _is_inside_mesh(shell_in, av, at):
                v_surf_in = _unit((surf_pt[0] - tip[0], surf_pt[1] - tip[1], surf_pt[2] - tip[2])) if gap > 15.0 else in_dir
                for e_try in (45.0, 25.0, 12.0):
                    p_try = (surf_pt[0] + v_surf_in[0] * e_try, surf_pt[1] + v_surf_in[1] * e_try, surf_pt[2] + v_surf_in[2] * e_try)
                    if _is_inside_mesh(p_try, av, at):
                        in_dir = v_surf_in
                        shell_in = p_try
                        break
            shell_in_deep = (
                surf_pt[0] + in_dir[0] * embed_deep,
                surf_pt[1] + in_dir[1] * embed_deep,
                surf_pt[2] + in_dir[2] * embed_deep,
            )
            tag = str(entry.get("tag") or f"N{idx}")

            tip_inside = _is_inside_mesh(tip, av, at)
            if tip_inside:
                gap = 0.0

            v_to_tip = (tip[0] - shell_in[0], tip[1] - shell_in[1], tip[2] - shell_in[2])
            vl = math.sqrt(sum(c * c for c in v_to_tip)) or 1.0
            d_out = (v_to_tip[0] / vl, v_to_tip[1] / vl, v_to_tip[2] / vl)

            # Normalize nozzle outward direction even when s_vec is perpendicular to noz_dir
            s_vec = (tip[0] - surf_pt[0], tip[1] - surf_pt[1], tip[2] - surf_pt[2])
            s_dot = s_vec[0] * nx + s_vec[1] * ny + s_vec[2] * nz
            if gap > 15.0 and abs(s_dot) > 15.0:
                sgn_n = -1.0 if s_dot < 0.0 else 1.0
            else:
                in_dot = in_dir[0] * nx + in_dir[1] * ny + in_dir[2] * nz
                c_dot = (tip[0] - float(bctr[0])) * nx + (tip[1] - float(bctr[1])) * ny + (tip[2] - float(bctr[2])) * nz
                sgn_n = -1.0 if (in_dot > 0.30 or (abs(in_dot) <= 0.30 and c_dot < -10.0)) else 1.0
            onx, ony, onz = nx * sgn_n, ny * sgn_n, nz * sgn_n
            on_dir = (onx, ony, onz)
            dot_align = d_out[0] * onx + d_out[1] * ony + d_out[2] * onz
            is_vert_direct = abs(nz) >= 0.70 and abs(in_dir[2]) >= 0.90 and abs(d_out[2]) >= 0.88 and gap <= 400.0
            pmat = _pipe_material(pipe)

            # Tier 1: Direct straight bolted nozzle (and optional clean straight cylinder spool if lateral bite needed)
            if tip_inside or (gap <= 220.0 and dot_align >= 0.78) or is_vert_direct or gap <= max(120.0, 1.05 * r_pipe):
                if is_vert_direct:
                    noz_vec = (0.0, 0.0, 1.0 if tip[2] >= surf_pt[2] else -1.0)
                elif tip_inside or gap <= max(120.0, 1.05 * r_pipe):
                    noz_vec = on_dir
                else:
                    noz_vec = d_out
                noz_len = round(max(100.0, min(280.0, math.dist(tip, shell_in))), 1)
                new_nozs.append(
                    EquipmentNozzle(
                        tag=tag,
                        dn_mm=round(od, 1),
                        position_mm=_p3(*tip),
                        direction=(round(noz_vec[0], 4), round(noz_vec[1], 4), round(noz_vec[2], 4)),
                        length_mm=noz_len,
                        connected_pipe=pipe,
                    ).model_dump()
                )
                if not tip_inside:
                    end_pt = (
                        tip[0] - noz_vec[0] * noz_len,
                        tip[1] - noz_vec[1] * noz_len,
                        tip[2] - noz_vec[2] * noz_len,
                    )
                    hit_d = 0.0 if _is_inside_mesh(end_pt, av, at) else _closest_pt_on_mesh(end_pt, av, at)[0]
                    if hit_d > 20.0:
                        stub_root = (
                            tip[0] - noz_vec[0] * min(95.0, noz_len * 0.65),
                            tip[1] - noz_vec[1] * min(95.0, noz_len * 0.65),
                            tip[2] - noz_vec[2] * min(95.0, noz_len * 0.65),
                        )
                        eq.setdefault("primitives", []).append(
                            _cyl(
                                stub_root[0], stub_root[1], stub_root[2],
                                shell_in[0], shell_in[1], shell_in[2],
                                r_pipe,
                                role="tiein_pipe",
                                mat=pmat,
                            ).model_dump()
                        )
                stats["direct_nozzles"] += 1
            else:
                stub_len = min(120.0, max(60.0, 0.40 * od))
                new_nozs.append(
                    EquipmentNozzle(
                        tag=tag,
                        dn_mm=round(od, 1),
                        position_mm=_p3(*tip),
                        direction=(round(onx, 4), round(ony, 4), round(onz, 4)),
                        length_mm=round(stub_len, 1),
                        connected_pipe=pipe,
                    ).model_dump()
                )
                stub_root = (
                    tip[0] - onx * (stub_len - 25.0),
                    tip[1] - ony * (stub_len - 25.0),
                    tip[2] - onz * (stub_len - 25.0),
                )
                bend_r = min(1.45 * od, 340.0)
                cands: list[list[tuple[float, float, float]]] = []
                t_proj = (
                    (shell_in_deep[0] - stub_root[0]) * (-onx)
                    + (shell_in_deep[1] - stub_root[1]) * (-ony)
                    + (shell_in_deep[2] - stub_root[2]) * (-onz)
                )
                if t_proj >= 2.6 * r_pipe:
                    p_elbow = (
                        stub_root[0] - onx * t_proj,
                        stub_root[1] - ony * t_proj,
                        stub_root[2] - onz * t_proj,
                    )
                    cands.append(_dedup_path([stub_root, p_elbow, shell_in_deep]))

                cands.append(_dedup_path([stub_root, (stub_root[0], stub_root[1], shell_in_deep[2]), shell_in_deep]))
                cands.append(_dedup_path([stub_root, (shell_in_deep[0], shell_in_deep[1], stub_root[2]), shell_in_deep]))

                entry_off = max(2.9 * r_pipe - embed_deep, min(90.0, max(35.0, 0.30 * od)))
                shell_entry = (
                    surf_pt[0] - in_dir[0] * entry_off,
                    surf_pt[1] - in_dir[1] * entry_off,
                    surf_pt[2] - in_dir[2] * entry_off,
                )
                cands.append(_dedup_path([stub_root, (stub_root[0], stub_root[1], shell_entry[2]), shell_entry, shell_in_deep]))
                cands.append(_dedup_path([stub_root, (shell_entry[0], shell_entry[1], stub_root[2]), shell_entry, shell_in_deep]))

                chosen_path: list[tuple[float, float, float]] | None = None
                for cand in cands:
                    if len(cand) >= 3 and _is_revit_sweep_safe(cand, r_pipe, bend_r, on_dir) and not obs.hits(cand, r_pipe):
                        chosen_path = cand
                        break

                prims = eq.setdefault("primitives", [])
                if chosen_path is not None:
                    prims.append(
                        pipe_sweep(
                            chosen_path,
                            radius=r_pipe,
                            bend_radius=bend_r,
                            role="tiein_pipe",
                            mat=pmat,
                        ).model_dump()
                    )
                    if pmat.startswith("PIPE_") and od >= 50.0 and not code.startswith(("V1010", "V1011")):
                        best_seg = max(
                            range(len(chosen_path) - 1),
                            key=lambda k: math.dist(chosen_path[k], chosen_path[k + 1]),
                        )
                        sa, sb = chosen_path[best_seg], chosen_path[best_seg + 1]
                        slen = math.dist(sa, sb)
                        if slen >= max(380.0, od * 2.2):
                            vm = (0.5 * (sa[0] + sb[0]), 0.5 * (sa[1] + sb[1]), 0.5 * (sa[2] + sb[2]))
                            prims.extend(
                                _tag_primitives(
                                    add_handwheel_valve(
                                        vm[0], vm[1], vm[2],
                                        (sb[0] - sa[0], sb[1] - sa[1], sb[2] - sa[2]),
                                        od,
                                        role="tiein_valve",
                                    )
                                )
                            )
                            stats["valves_added"] += 1
                    stats["swept_bridges"] += 1
                else:
                    # Tier 4: guaranteed clean straight cylinder spool (zero pancake fallback)
                    prims.append(
                        _cyl(
                            stub_root[0], stub_root[1], stub_root[2],
                            shell_in[0], shell_in[1], shell_in[2],
                            r_pipe,
                            role="tiein_pipe",
                            mat=pmat,
                        ).model_dump()
                    )
                    stats["swept_bridges"] += 1

        eq["nozzles"] = new_nozs

    # 3. Regenerate ALL solid transfer chutes & inter-equipment feeders against actual CadQuery geometry
    # 3a. V10101..V10112 pit hoppers -> W10101..W10112 weigh feeders
    for i in range(1, 13):
        vc, wc = f"V101{i:02d}", f"W101{i:02d}"
        if vc not in eq_by_code or wc not in eq_by_code or vc not in eq_meshes or wc not in eq_meshes:
            continue
        vv = eq_meshes[vc][0]
        wv = eq_meshes[wc][0]
        v_zmin = float(vv[:, 2].min())
        w_zmax = float(wv[:, 2].max())
        vx = float(eq_by_code[vc]["anchor_mm"]["x_mm"])
        vy = float(eq_by_code[vc]["anchor_mm"]["y_mm"])
        gap_z = v_zmin - w_zmax
        if gap_z >= 80.0:
            if _add_recalibrated_chute(eq_by_code[vc], obs, vx, vy, v_zmin + 20.0, 460.0, 480.0, vx, vy, w_zmax - 20.0, 560.0, 580.0, with_gate=True):
                stats["chutes_added"] += 1
        elif -120.0 <= gap_z < 80.0:
            zm = 0.5 * (v_zmin + w_zmax)
            eq_by_code[vc].setdefault("primitives", []).append(
                _box(vx, vy, zm, 620.0, 620.0, max(56.0, abs(gap_z) + 48.0), role="tiein_collar", mat="EQUIP_FLANGE").model_dump()
            )
            stats["chutes_added"] += 1

    # 3b. V10115A/B/C finished silos -> W10117A/B/C baggers (straight down through 12.5m slab openings)
    for suf in ("A", "B", "C"):
        vc, wc = f"V10115{suf}", f"W10117{suf}"
        if vc not in eq_by_code or wc not in eq_by_code or vc not in eq_meshes or wc not in eq_meshes:
            continue
        vv = eq_meshes[vc][0]
        wv = eq_meshes[wc][0]
        v_zmin = float(vv[:, 2].min())
        w_zmax = float(wv[:, 2].max())
        vx = float(eq_by_code[vc]["anchor_mm"]["x_mm"])
        vy = float(eq_by_code[vc]["anchor_mm"]["y_mm"])
        top_w = wv[wv[:, 2] >= (w_zmax - 450.0)]
        if len(top_w) > 0:
            wx = 0.5 * (float(top_w[:, 0].min()) + float(top_w[:, 0].max()))
            wy = 0.5 * (float(top_w[:, 1].min()) + float(top_w[:, 1].max()))
        else:
            wx = float(eq_by_code[wc]["anchor_mm"]["x_mm"])
            wy = float(eq_by_code[wc]["anchor_mm"]["y_mm"])
        if v_zmin - w_zmax > 120.0:
            if _add_recalibrated_chute(
                eq_by_code[vc], obs,
                vx, vy, v_zmin + 40.0, 420.0, 620.0,
                wx, wy, w_zmax - 40.0, 560.0, 560.0,
                with_gate=True, act_dir=(-1.0, 0.0),
            ):
                stats["chutes_added"] += 1

    # 3c. Workshop & pit solids transfer chutes are now generated as dedicated BRep CHUTE_* masters
    # via cadquery_models/process_chutes.py (replacing the old 5 coarse placeholder frustums on M10117/M10118/L10122).

    # 3d. M10121 coating oil tank -> M10120 coating drum spray line
    if "M10121" in eq_by_code and "M10120" in eq_meshes:
        m20 = eq_by_code["M10120"]
        m21 = eq_by_code["M10121"]
        p_oil_src = (
            float(m21["anchor_mm"]["x_mm"]),
            float(m21["anchor_mm"]["y_mm"]),
            float(m21["anchor_mm"]["z_mm"]) + 2060.0,
        )
        _, s_oil = _closest_pt_on_mesh((78000.0, 38057.0, 2400.0), eq_meshes["M10120"][0], eq_meshes["M10120"][1])
        in_oil = _compute_inward_dir(s_oil, p_oil_src, (1.0, 0.0, 0.0), eq_meshes["M10120"][0])
        p_oil_in = (s_oil[0] + in_oil[0] * 70.0, s_oil[1] + in_oil[1] * 70.0, s_oil[2] + in_oil[2] * 70.0)
        p_oil = _dedup_path([
            p_oil_src,
            (p_oil_src[0], p_oil_src[1], p_oil_in[2]),
            p_oil_in,
        ])
        if len(p_oil) >= 2 and not obs.hits(p_oil, 26.0):
            prims = m20.setdefault("primitives", [])
            prims.append(pipe_sweep(p_oil, radius=26.0, bend_radius=85.0, role="tiein_pipe", mat="PIPE_ACID").model_dump())
            prims.append(
                _cyl(
                    s_oil[0] - in_oil[0] * 24.0, s_oil[1] - in_oil[1] * 24.0, s_oil[2] - in_oil[2] * 24.0,
                    s_oil[0] + in_oil[0] * 20.0, s_oil[1] + in_oil[1] * 20.0, s_oil[2] + in_oil[2] * 20.0,
                    50.0, role="tiein_collar", mat="EQUIP_FLANGE",
                ).model_dump()
            )
            stats["chutes_added"] += 1

    # 3e. Tower top feeders A10107 / A10108A / A10108B -> Granulator A10109
    if "A10109" in eq_by_code and "A10109" in eq_meshes:
        a09 = eq_by_code["A10109"]
        av09, at09 = eq_meshes["A10109"][0], eq_meshes["A10109"][1]
        for ecode, tgt_x in (("A10107", 50000.0), ("A10108A", 49400.0), ("A10108B", 50400.0)):
            src = eq_by_code.get(ecode)
            if not src or ecode not in eq_meshes:
                continue
            sv = eq_meshes[ecode][0]
            p_start = (
                float(src["anchor_mm"]["x_mm"]),
                float(src["anchor_mm"]["y_mm"]),
                float(sv[:, 2].min()) + 280.0,
            )
            _, s_in = _closest_pt_on_mesh((tgt_x, float(a09["anchor_mm"]["y_mm"]), 100950.0), av09, at09)
            p_in = (s_in[0], s_in[1], s_in[2] - 80.0)
            pts = _dedup_path([
                p_start,
                (p_start[0], p_in[1], p_start[2]),
                (p_in[0], p_in[1], p_start[2]),
                p_in,
            ])
            if len(pts) >= 2 and not obs.hits(pts, 75.0):
                prims = a09.setdefault("primitives", [])
                prims.append(pipe_sweep(pts, radius=72.0, bend_radius=190.0, role="tiein_pipe", mat="EQUIP_SS304").model_dump())
                prims.append(
                    _cyl(s_in[0], s_in[1], s_in[2] - 20.0, s_in[0], s_in[1], s_in[2] + 35.0, 96.0, role="tiein_collar", mat="EQUIP_FLANGE").model_dump()
                )
                stats["chutes_added"] += 1

    # 3f. High-tower bucket elevator -> magnetic separator -> scraper -> reactor SS304 chute chains
    tower_chutes = [
        # Chain 1: L10115 (1#高塔斗提) -> chute_hole_116 -> M10113 (尿素除铁器) -> R10101 (尿素熔融槽)
        ("L10115", 49695.0, 37680.0, 117750.0, 560.0, 460.0, 49695.0, 37980.0, 115200.0, 520.0, 480.0),
        ("L10115", 49695.0, 37980.0, 115200.0, 520.0, 480.0, 49695.0, 39550.0, 113150.0, 560.0, 560.0),
        ("M10113", 49695.0, 39550.0, 112550.0, 560.0, 560.0, 49695.0, 39550.0, 112460.0, 560.0, 560.0),
        # Chain 2: L10116 (2#高塔斗提) -> M10114 (钾盐除铁器) -> chute_hole_111 -> L10118 -> R10102
        ("L10116", 52565.0, 33600.0, 113250.0, 460.0, 560.0, 51745.0, 33600.0, 112100.0, 560.0, 560.0),
        ("M10114", 51745.0, 33600.0, 111500.0, 520.0, 520.0, 51529.7, 33500.0, 108865.0, 460.0, 480.0),
        ("L10118", 51194.5, 43100.0, 108435.0, 440.0, 440.0, 51100.0, 43050.0, 107940.0, 480.0, 480.0),
        # Chain 3: L10117 (3#高塔斗提) -> M10115 (磷铵除铁器) -> chute_hole_107 -> L10119 -> R10103
        ("L10117", 46870.0, 36600.0, 108750.0, 460.0, 560.0, 47425.0, 36600.0, 107600.0, 560.0, 560.0),
        ("M10115", 47425.0, 36600.0, 107000.0, 520.0, 520.0, 48295.0, 36600.0, 104365.0, 460.0, 480.0),
        ("L10119", 48295.0, 46050.0, 103935.0, 440.0, 440.0, 48350.0, 46020.0, 103440.0, 480.0, 480.0),
    ]
    for eq_c, xt, yt, zt, sxt, syt, xb, yb, zb, sxb, syb in tower_chutes:
        if eq_c not in eq_by_code:
            continue
        if _add_recalibrated_chute(
            eq_by_code[eq_c],
            obs,
            xt, yt, zt, sxt, syt,
            xb, yb, zb, sxb, syb,
            with_gate=False,
            check_obs=False,
        ):
            stats["chutes_added"] += 1
    # Floor sleeve collars where tower chutes pass through EL+116.0 / +111.5 / +107.0 slab openings
    for eq_c, fx, fy, fz, fsx, fsy in (
        ("L10115", 49695.0, 37860.0, 116000.0, 640.0, 580.0),
        ("M10114", 51745.0, 33600.0, 111500.0, 660.0, 660.0),
        ("M10115", 47425.0, 36600.0, 107000.0, 660.0, 660.0),
    ):
        if eq_c in eq_by_code:
            eq_by_code[eq_c].setdefault("primitives", []).append(
                _box(fx, fy, fz, fsx, fsy, 50.0, role="tiein_collar", mat="EQUIP_FLANGE").model_dump()
            )

    # 4. Strict post-recalibration zero-gap verification across ALL NWD tie-ins against actual GLB meshes
    def _min_seg_dist(pa: tuple[float, float, float], pb: tuple[float, float, float], verts: np.ndarray, tris: np.ndarray) -> float:
        if _is_inside_mesh(pb, verts, tris) or _is_inside_mesh(pa, verts, tris):
            return 0.0
        best = 1e9
        for k in range(17):
            t = k / 16.0
            px = pa[0] + (pb[0] - pa[0]) * t
            py = pa[1] + (pb[1] - pa[1]) * t
            pz = pa[2] + (pb[2] - pa[2]) * t
            if _is_inside_mesh((px, py, pz), verts, tris):
                return 0.0
            d, _ = _closest_pt_on_mesh((px, py, pz), verts, tris)
            if d < best:
                best = d
        return best

    disconnected: list[tuple[str, str, float]] = []
    for code, recs in sorted(tiein_map.items()):
        eq = eq_by_code.get(code)
        if not eq or code not in eq_meshes:
            continue
        _, _, av, at = eq_meshes[code]
        sweeps = [
            pr for pr in eq.get("primitives", [])
            if pr.get("part_role") == "tiein_pipe" and pr.get("shape") in ("pipe_sweep", "cylinder")
        ]
        nozs = eq.get("nozzles", [])
        for r in recs:
            tip = (float(r["tip_xyz"][0]), float(r["tip_xyz"][1]), float(r["tip_xyz"][2]))
            nd_r = _unit(tuple(float(v) for v in r.get("noz_dir", (0.0, 0.0, 1.0))))
            if _is_inside_mesh(tip, av, at):
                eff = 0.0
            elif (code, str(r["pipe"])) in _GY10117_BREP_HANDLED:
                eff = _min_seg_dist(
                    (tip[0] - nd_r[0] * 70.0, tip[1] - nd_r[1] * 70.0, tip[2] - nd_r[2] * 70.0),
                    (tip[0] + nd_r[0] * 70.0, tip[1] + nd_r[1] * 70.0, tip[2] + nd_r[2] * 70.0),
                    av,
                    at,
                )
            else:
                best_sw_d = 1e9
                best_sw_end = 1e9
                for sw in sweeps:
                    if sw.get("shape") == "cylinder":
                        st, en = sw.get("start_mm"), sw.get("end_mm")
                        if not st or not en:
                            continue
                        pts = [st, en]
                    else:
                        pts = sw.get("path_points_mm", [])
                    if len(pts) < 2:
                        continue
                    p0 = (float(pts[0]["x_mm"]), float(pts[0]["y_mm"]), float(pts[0]["z_mm"]))
                    p1 = (float(pts[-1]["x_mm"]), float(pts[-1]["y_mm"]), float(pts[-1]["z_mm"]))
                    d0 = math.dist(p0, tip)
                    d1 = math.dist(p1, tip)
                    if d0 < best_sw_d:
                        best_sw_d = d0
                        p_prev = (float(pts[-2]["x_mm"]), float(pts[-2]["y_mm"]), float(pts[-2]["z_mm"]))
                        best_sw_end = _min_seg_dist(p_prev, p1, av, at)
                    if d1 < best_sw_d:
                        best_sw_d = d1
                        p_nxt = (float(pts[1]["x_mm"]), float(pts[1]["y_mm"]), float(pts[1]["z_mm"]))
                        best_sw_end = _min_seg_dist(p_nxt, p0, av, at)
                if best_sw_d < 160.0:
                    eff = best_sw_end
                else:
                    best_nz = 1e9
                    for n in nozs:
                        np0 = (
                            float(n["position_mm"]["x_mm"]),
                            float(n["position_mm"]["y_mm"]),
                            float(n["position_mm"]["z_mm"]),
                        )
                        if math.dist(np0, tip) < 60.0:
                            nd = _unit(tuple(float(x) for x in n["direction"]))
                            nl = float(n.get("length_mm", 150.0))
                            best_nz = min(
                                best_nz,
                                _min_seg_dist(
                                    np0,
                                    (np0[0] - nd[0] * nl, np0[1] - nd[1] * nl, np0[2] - nd[2] * nl),
                                    av,
                                    at,
                                ),
                            )
                    d_tip, _ = _closest_pt_on_mesh(tip, av, at)
                    eff = min(d_tip, best_nz)
            stats["tieins_verified"] += 1
            if eff > stats["max_gap_mm"]:
                stats["max_gap_mm"] = round(eff, 2)
            if eff > 25.0:
                disconnected.append((code, str(r["pipe"]), round(eff, 1)))

    # Refresh hashes on all equipments
    for eq in raw.get("equipments", []):
        eq["payload_hash"] = compute_payload_hash(
            {
                "code": eq["code"],
                "name": eq["name"],
                "equipment_type": eq["equipment_type"],
                "material": eq["material"],
                "anchor_mm": [
                    round(float(eq["anchor_mm"]["x_mm"]), 2),
                    round(float(eq["anchor_mm"]["y_mm"]), 2),
                    round(float(eq["anchor_mm"]["z_mm"]), 2),
                ],
                "brep_parts": eq.get("brep_parts", []),
                "primitives": eq.get("primitives", []),
                "nozzles": eq.get("nozzles", []),
            }
        )

    if disconnected:
        raise RuntimeError(f"Disconnected NWD tie-ins remain after BREP recalibration (>25mm): {disconnected[:20]}")

    return stats
