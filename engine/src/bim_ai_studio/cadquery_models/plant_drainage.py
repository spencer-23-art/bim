"""CadQuery BRep builders for interior parapet steel-workshop gutters and 14 interior DN150 downspouts.

Matches `生产车间--建筑` Note 6.3 (`有组织内排水`, `500mm(W) x 500mm(H) >=3mm 镀锌钢板天沟`,
`DN150 镀锌钢管`, `17J925-1 2-26`) and `屋面排水平面图` (14 exact column-side risers):
- `plant_gutter_south`    (L=69800mm, X=-350..69450, Y=0..500, Z_bot=8660)
- `plant_gutter_north_l`  (L=38610mm, X=-350..38260, Y=59500..60000, Z_bot=8660)
- `plant_gutter_north_h`  (L=31070mm, X=38380..69450, Y=59500..60000, Z_bot=12460)
- `plant_downspout_dn150_low`   (interior riser at Axis A/J, penetrating outward through plinth to +200mm splash shoe)
- `plant_downspout_dn150_high`  (interior riser at high span Axis J, Z_top=12460)

Local frame convention (`EquipmentBuilder.cs` Translate(origin) * RotateZ(yaw)):
- Gutter origin sits on the outer face of the trough (`Y_world=0` South yaw=0; `Y_world=60000` North yaw=180).
  Local `+Y` points INWARD into the building (`0..500`); local `-Y` points OUTWARD toward exterior cladding.
- Downspout origin sits at the vertical riser center `(X_pipe, Y_pipe, 0)` inside the workshop (`Y=250` South yaw=0; `Y=59750` North yaw=180), descending vertically through the `342mm` central slot between twin `[25a` `TL1` channels (`Y=40/460` South, `Y=59960/59540` North).
  Local `-Y` points OUTWARD through the brick plinth (`-495mm`) and cladding (`-700mm`) to exterior grade (`-830mm`).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import cadquery as cq

from .common import (
    PartBucket,
    box_at,
    box_z,
    cone_pts,
    cyl_pts,
    export_master_archetype,
    rect_frustum,
    ring_pts,
)

SOUTH_DOWNSPOUT_XS: list[float] = [2580.0, 12500.0, 20500.0, 29500.0, 37750.0, 47700.0, 54900.0, 63100.0]
NORTH_LOW_DOWNSPOUT_XS: list[float] = [2580.0, 12500.0, 20500.0, 29500.0, 37600.0]
NORTH_HIGH_DOWNSPOUT_XS: list[float] = [63100.0]

GUTTER_CLAMP_ZS_LOW: list[float] = [1500.0, 3300.0, 6500.0]
GUTTER_CLAMP_ZS_HIGH: list[float] = [1500.0, 3300.0, 6800.0, 9500.0, 11500.0]

GUTTER_BOT_Z_LOW = 8660.0
GUTTER_BOT_Z_HIGH = 12460.0


def _v(pt: tuple[float, float, float]) -> cq.Vector:
    return cq.Vector(float(pt[0]), float(pt[1]), float(pt[2]))


def _filleted_pipe_sweep(
    path_pts: list[tuple[float, float, float]],
    radius: float,
    bend_radius: float,
) -> cq.Solid:
    """Create a smooth watertight BRep pipe sweep with circular tangent bends."""
    pts = [_v(p) for p in path_pts]
    edges: list[cq.Edge] = []
    cur = pts[0]

    for i in range(1, len(pts) - 1):
        pa, pb, pc = pts[i - 1], pts[i], pts[i + 1]
        va = pa - pb
        vc = pc - pb
        la, lc = va.Length, vc.Length
        da = va.normalized()
        dc = vc.normalized()
        dot = max(-0.9999, min(0.9999, da.dot(dc)))
        cos_half = math.sqrt(max(1e-6, 0.5 * (1.0 + dot)))
        sin_half = math.sqrt(max(1e-6, 0.5 * (1.0 - dot)))
        max_tan = min(0.45 * la, 0.45 * lc)
        tan_len = min(max_tan, bend_radius * cos_half / max(1e-4, sin_half))
        if tan_len < 6.0 or abs(dot) > 0.998:
            if (pb - cur).Length > 1.0:
                edges.append(cq.Edge.makeLine(cur, pb))
            cur = pb
            continue

        p_in = pb + da * tan_len
        p_out = pb + dc * tan_len
        if (p_in - cur).Length > 1.0:
            edges.append(cq.Edge.makeLine(cur, p_in))

        bis = (da + dc).normalized()
        r_actual = tan_len * sin_half / max(1e-4, cos_half)
        arc_center = pb + bis * (r_actual / max(1e-4, sin_half))
        p_mid = arc_center - bis * r_actual
        edges.append(cq.Edge.makeThreePointArc(p_in, p_mid, p_out))
        cur = p_out

    if (pts[-1] - cur).Length > 1.0:
        edges.append(cq.Edge.makeLine(cur, pts[-1]))

    spine = cq.Wire.assembleEdges(edges)
    start_dir = (pts[1] - pts[0]).normalized()
    prof_plane = cq.Plane(origin=pts[0], normal=start_dir)
    prof_wire = cq.Workplane(prof_plane).circle(radius).val()
    swept = cq.Solid.sweep(prof_wire, [], spine, makeSolid=True, isFrenet=False)
    solids = swept.Solids() if hasattr(swept, "Solids") else [swept]
    valid = [s for s in solids if s.isValid() and s.Volume() > 1e3]
    if valid:
        return valid[0]
    raise RuntimeError("Swept pipe did not produce a valid OCCT Solid")


def _pipe_with_fallback(
    path_pts: list[tuple[float, float, float]],
    radius: float,
    bend_radius: float,
) -> list[cq.Solid]:
    try:
        return [_filleted_pipe_sweep(path_pts, radius, bend_radius)]
    except Exception:
        out: list[cq.Solid] = []
        for i in range(len(path_pts) - 1):
            out.append(cyl_pts(path_pts[i], path_pts[i + 1], radius))
            if 0 < i < len(path_pts) - 1:
                out.append(cq.Solid.makeSphere(radius, _v(path_pts[i])))
        return out


def build_interior_gutter(length_mm: float, outlet_local_xs: list[float]) -> PartBucket:
    """Build 500x500 folded galvanized steel interior parapet gutter + parapet coping + spigots."""
    b = PartBucket()

    # 1. 500x500 galvanized U-trough extruded in YZ along +X [0..length_mm]
    trough_profile = [
        (0.0, 500.0),
        (0.0, 0.0),
        (500.0, 0.0),
        (500.0, 243.0),
        (535.0, 243.0),
        (535.0, 255.0),
        (488.0, 255.0),
        (488.0, 24.0),
        (476.0, 12.0),
        (24.0, 12.0),
        (12.0, 24.0),
        (12.0, 500.0),
    ]
    trough_solid = cq.Workplane("YZ").polyline(trough_profile).close().extrude(length_mm).val()
    b.add("PURLIN_GALV", trough_solid)

    # 2. Parapet coping flashing cap (-465..15) + exterior wall fascia apron (-465..-448, Z=325..500)
    coping_profile = [
        (-465.0, 325.0),
        (-450.0, 325.0),
        (-450.0, 500.0),
        (15.0, 500.0),
        (15.0, 515.0),
        (-465.0, 515.0),
    ]
    coping_solid = cq.Workplane("YZ").workplane(offset=-110.0).polyline(coping_profile).close().extrude(length_mm + 220.0).val()
    b.add("PURLIN_GALV", coping_solid)

    # 3. Closed end caps at X=[0..12] and X=[length_mm-12..length_mm]
    cap_profile = [
        (0.0, 0.0),
        (500.0, 0.0),
        (500.0, 255.0),
        (12.0, 255.0),
        (12.0, 500.0),
        (0.0, 500.0),
    ]
    for x_start in (0.0, length_mm - 12.0):
        cap = cq.Workplane("YZ").workplane(offset=x_start).polyline(cap_profile).close().extrude(12.0).val()
        b.add("PURLIN_GALV", cap)

    # 4. Internal anti-spread tie straps every 3000mm
    tx = 1500.0
    while tx <= length_mm - 1000.0:
        b.add("EQUIP_FLANGE", box_at(tx, 250.0, 245.0, 30.0, 476.0, 12.0))
        tx += 3000.0

    # 5. Rainwater drop spigots centered at (ox, +250) aligned with central slot between twin TL1 [25a channels
    for ox in outlet_local_xs:
        if 150.0 < ox < length_mm - 150.0:
            b.add("EQUIP_SS304", ring_pts((ox, 250.0, -45.0), (ox, 250.0, 10.0), 95.0, 78.0))

    return b


def build_interior_downspout(gutter_bot_z: float, clamp_zs: list[float]) -> PartBucket:
    """Build dead-straight DN150 interior riser centered under gutter slot and penetrating brick plinth to exterior splash elbow."""
    b = PartBucket()

    # 1. Straight stainless steel rainwater collector hopper under gutter spigot (0, 0) [260x260, +41mm clear each side in 342mm TL1 slot]
    b.add("EQUIP_SS304", box_z(0.0, 0.0, gutter_bot_z - 16.0, gutter_bot_z, 260.0, 260.0))
    b.add("EQUIP_SS304", rect_frustum(0.0, 0.0, gutter_bot_z - 135.0, 196.0, 196.0, 0.0, 0.0, gutter_bot_z - 14.0, 250.0, 250.0))
    b.add("EQUIP_SS304", cone_pts((0.0, 0.0, gutter_bot_z - 133.0), (0.0, 0.0, gutter_bot_z - 245.0), 106.0, 82.5))

    # 2. Smooth swept DN150 (R=82.5) dead-straight vertical riser -> bottom wall penetration -> 45-deg exterior splash elbow
    pipe_pts = [
        (0.0, 0.0, gutter_bot_z - 235.0),
        (0.0, 0.0, 380.0),
        (0.0, -670.0, 380.0),
        (0.0, -830.0, 200.0),
    ]
    for s in _pipe_with_fallback(pipe_pts, radius=82.5, bend_radius=180.0):
        b.add("PURLIN_GALV", s)

    # Exterior discharge cuff ring at end (-830, 200)
    b.add("EQUIP_FLANGE", cyl_pts((0.0, -812.0, 220.0), (0.0, -832.0, 198.0), 91.0))

    # 3. Plinth waterproof penetration sleeve flange on exterior face (-495 -> Y_world=-245 / 60245)
    b.add("EQUIP_FLANGE", cyl_pts((0.0, -520.0, 380.0), (0.0, -470.0, 380.0), 115.0))

    # 4. Vertical pipe coupling sleeves
    for sz in (2800.0, 5600.0, 8600.0):
        if sz < gutter_bot_z - 900.0:
            b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, sz - 35.0), (0.0, 0.0, sz + 35.0), 92.0))

    # 5. Bolted cleanout inspection port at Z=1050 facing inward (+Y)
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, 1050.0), (0.0, 120.0, 1050.0), 66.0))
    b.add("EQUIP_FLANGE", cyl_pts((0.0, 120.0, 1050.0), (0.0, 142.0, 1050.0), 86.0))
    for bx_off, bz_off in ((56.0, 56.0), (-56.0, 56.0), (-56.0, -56.0), (56.0, -56.0)):
        b.add("EQUIP_BOLT", cyl_pts((bx_off, 140.0, 1050.0 + bz_off), (bx_off, 154.0, 1050.0 + bz_off), 8.0))

    # 6. Interior pipe clamps anchored back to inner backing plane (Y_local=-242 -> Y_world=+8 / 59992, clear of ZC/XG/QXL1)
    for cz in clamp_zs:
        b.add("EQUIP_FLANGE", cyl_pts((0.0, 0.0, cz - 22.0), (0.0, 0.0, cz + 22.0), 94.0))
        b.add("EQUIP_FRAME", box_at(0.0, -125.0, cz, 48.0, 240.0, 44.0))
        b.add("EQUIP_FRAME", box_at(0.0, -242.0, cz, 150.0, 12.0, 76.0))
        for wx in (-52.0, 52.0):
            b.add("EQUIP_BOLT", cyl_pts((wx, -236.0, cz), (wx, -220.0, cz), 9.0))

    return b


def export_plant_drainage_masters(masters_dir: Path | str) -> dict[str, dict[str, Any]]:
    """Export all 5 interior parapet gutter and downspout BRep master archetypes (.step + .glb)."""
    out_dir = Path(masters_dir)
    specs: dict[str, PartBucket] = {
        "plant_gutter_south": build_interior_gutter(69800.0, [x + 350.0 for x in SOUTH_DOWNSPOUT_XS]),
        "plant_gutter_north_l": build_interior_gutter(38610.0, [38260.0 - x for x in NORTH_LOW_DOWNSPOUT_XS]),
        "plant_gutter_north_h": build_interior_gutter(31070.0, [69450.0 - x for x in NORTH_HIGH_DOWNSPOUT_XS]),
        "plant_downspout_dn150_low": build_interior_downspout(GUTTER_BOT_Z_LOW, GUTTER_CLAMP_ZS_LOW),
        "plant_downspout_dn150_high": build_interior_downspout(GUTTER_BOT_Z_HIGH, GUTTER_CLAMP_ZS_HIGH),
    }

    manifests: dict[str, dict[str, Any]] = {}
    for key, bucket in specs.items():
        manifest = export_master_archetype(key, bucket, out_dir)
        for p in manifest["parts"]:
            assert p["all_valid"] and p["solid_count"] > 0, f"Invalid CadQuery part in {key}: {p}"
        manifests[key] = manifest
        print(f"Exported {key}: parts={len(manifest['parts'])}, bbox={manifest['local_bbox_mm']}")
    return manifests


if __name__ == "__main__":
    import os

    default_masters = Path(os.environ.get("BIM_AI_MASTERS_DIR") or (Path.cwd() / "output" / "cadquery_parts" / "_masters"))
    export_plant_drainage_masters(default_masters)
